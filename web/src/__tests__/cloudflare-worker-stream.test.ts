// @vitest-environment node
import { describe, expect, it, vi } from "vitest";
// @ts-expect-error Cloudflare Worker JS module has no ambient TypeScript declaration file
import workerModule, { createWorkersAiToOpenAiSseStream as rawCreateStream } from "../../../cloudflare/worker.js";

interface WorkerEnv {
  EDGE_SECRET?: string;
  DEFAULT_MODEL?: string;
  AI_GATEWAY_ID?: string;
  AI?: {
    run: (
      model: string,
      input: Record<string, unknown>,
      options?: Record<string, unknown>,
    ) => Promise<unknown>;
  };
  CACHE_KV?: {
    get: (key: string) => Promise<string | null>;
    put: (key: string, value: string, opts?: Record<string, unknown>) => Promise<void>;
  };
}

interface WorkerExecutionContext {
  waitUntil: (promise: Promise<unknown>) => void;
}

interface WorkerDefaultExport {
  fetch: (request: Request, env: WorkerEnv, ctx: WorkerExecutionContext) => Promise<Response>;
}

interface OpenAiSseChunk {
  id: string;
  object: string;
  created: number;
  model: string;
  choices: Array<{
    index: number;
    delta: { content?: string };
    finish_reason: string | null;
  }>;
}

const worker = workerModule as WorkerDefaultExport;
const createWorkersAiToOpenAiSseStream = rawCreateStream as (
  upstreamStream: ReadableStream<Uint8Array>,
  model: string,
) => ReadableStream<Uint8Array>;

function makeChunkedByteStream(text: string, chunkByteSize: number): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text);
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (let i = 0; i < bytes.length; i += chunkByteSize) {
        controller.enqueue(bytes.slice(i, i + chunkByteSize));
      }
      controller.close();
    },
  });
}

async function readStreamText(stream: ReadableStream<Uint8Array>): Promise<string> {
  const reader = stream.getReader();
  const decoder = new TextDecoder("utf-8");
  let output = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    output += decoder.decode(value, { stream: true });
  }
  output += decoder.decode();
  return output;
}

function parseSseDataLines(sseText: string): {
  chunks: OpenAiSseChunk[];
  doneCount: number;
  rawDataLines: string[];
} {
  // Verify proper SSE double-newline event framing and trailing [DONE]\n\n
  expect(sseText).toMatch(/\n\ndata: \[DONE\]\n\n$/);
  const frameParts = sseText.split("\n\n");
  expect(frameParts[frameParts.length - 1]).toBe("");
  const rawDataLines = frameParts.slice(0, -1);
  expect(rawDataLines.length).toBeGreaterThan(0);

  const chunks: OpenAiSseChunk[] = [];
  let doneCount = 0;

  for (const frame of rawDataLines) {
    expect(frame).toMatch(/^data: /);
    expect(frame).not.toMatch(/[\r\n]/);
    const payload = frame.slice(5).trim();
    if (payload === "[DONE]") {
      doneCount += 1;
    } else {
      chunks.push(JSON.parse(payload) as OpenAiSseChunk);
    }
  }

  return { chunks, doneCount, rawDataLines };
}

function createMockKv() {
  const store = new Map<string, string>();
  return {
    store,
    kv: {
      get: vi.fn(async (key: string) => store.get(key) ?? null),
      put: vi.fn(async (key: string, value: string) => {
        store.set(key, value);
      }),
    },
  };
}

describe("Cloudflare Worker SSE streaming upgrade", () => {
  const SECRET = "test-edge-secret-123";
  const MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast";

  it("createWorkersAiToOpenAiSseStream handles chunks split mid-line and mid-UTF-8 Vietnamese bytes", async () => {
    const upstreamText = [
      'data: {"response":"Xin "}\n\n',
      'data: {"response":"chào"}\n\n',
      'data: {"response":" tạp hóa"}\n\n',
      "data: [DONE]\n\n",
    ].join("");

    // Slice into 3-byte chunks to split multi-byte UTF-8 characters (à, ạ, ó) and JSON lines
    const upstream = makeChunkedByteStream(upstreamText, 3);
    const transformed = createWorkersAiToOpenAiSseStream(upstream, MODEL);
    const sseText = await readStreamText(transformed);

    const { chunks, doneCount, rawDataLines } = parseSseDataLines(sseText);
    expect(doneCount).toBe(1);
    expect(rawDataLines[rawDataLines.length - 1]).toBe("data: [DONE]");

    const contentChunks = chunks.filter((c) => typeof c.choices[0]?.delta?.content === "string");
    const finishChunks = chunks.filter((c) => c.choices[0]?.finish_reason === "stop");

    expect(contentChunks.map((c) => c.choices[0].delta.content).join("")).toBe("Xin chào tạp hóa");
    expect(finishChunks).toHaveLength(1);
    expect(finishChunks[0].choices[0].delta).toEqual({});

    for (const chunk of chunks) {
      expect(chunk.id).toMatch(/^chatcmpl-cf-/);
      expect(chunk.object).toBe("chat.completion.chunk");
      expect(typeof chunk.created).toBe("number");
      expect(chunk.model).toBe(MODEL);
      expect(chunk.choices[0].index).toBe(0);
    }
    for (const chunk of contentChunks) {
      expect(chunk.choices[0].finish_reason).toBeNull();
    }
  });

  it("createWorkersAiToOpenAiSseStream supports OpenAI-shaped chunks, ignores malformed lines, and emits [DONE] on EOF without [DONE]", async () => {
    const upstreamText = [
      ": keep-alive comment\n",
      "\n",
      "event: delta\n",
      "data: {not-valid-json\n\n",
      'data: {"response":""}\n\n',
      'data: {"choices":[{"index":0,"delta":{"content":"Xin "},"finish_reason":null}]}\n\n',
      'data: {"response":"chào"}\n\n',
      // Final line intentionally without trailing newline and without [DONE]
      'data: {"choices":[{"index":0,"delta":{"content":"!"},"finish_reason":null}]}',
    ].join("");

    const upstream = makeChunkedByteStream(upstreamText, 5);
    const transformed = createWorkersAiToOpenAiSseStream(upstream, MODEL);
    const sseText = await readStreamText(transformed);

    const { chunks, doneCount, rawDataLines } = parseSseDataLines(sseText);
    expect(doneCount).toBe(1);
    expect(rawDataLines[rawDataLines.length - 1]).toBe("data: [DONE]");

    const text = chunks
      .map((c) => c.choices[0]?.delta?.content ?? "")
      .join("");
    expect(text).toBe("Xin chào!");

    const finishChunks = chunks.filter((c) => c.choices[0]?.finish_reason === "stop");
    expect(finishChunks).toHaveLength(1);
  });

  it("createWorkersAiToOpenAiSseStream emits finish chunk and [DONE] only once even if upstream sends duplicate [DONE]", async () => {
    const upstreamText = [
      'data: {"response":"OK"}\n\n',
      "data: [DONE]\n\n",
      "data: [DONE]\n\n",
      'data: {"response":"ignored-after-done"}\n\n',
    ].join("");

    const upstream = makeChunkedByteStream(upstreamText, 7);
    const transformed = createWorkersAiToOpenAiSseStream(upstream, MODEL);
    const sseText = await readStreamText(transformed);

    const { chunks, doneCount } = parseSseDataLines(sseText);
    expect(doneCount).toBe(1);
    expect(chunks.map((c) => c.choices[0]?.delta?.content ?? "").join("")).toBe("OK");
    expect(chunks.filter((c) => c.choices[0]?.finish_reason === "stop")).toHaveLength(1);
  });

  it("streams OpenAI chat.completion.chunk SSE over POST /ai/v1/chat/completions when stream=true", async () => {
    const upstreamText = [
      'data: {"response":"Xin "}\n\n',
      'data: {"response":"chào"}\n\n',
      'data: {"response":" tạp hóa"}\n\n',
      "data: [DONE]\n\n",
    ].join("");

    const runMock = vi.fn(async () => makeChunkedByteStream(upstreamText, 4));
    const { kv, store } = createMockKv();
    const waitUntilPromises: Promise<unknown>[] = [];
    const ctx: WorkerExecutionContext = {
      waitUntil: vi.fn((p: Promise<unknown>) => {
        waitUntilPromises.push(p);
      }),
    };

    const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${SECRET}`,
        "Content-Type": "application/json",
        "X-Store-Id": "store_42",
      },
      body: JSON.stringify({
        model: MODEL,
        messages: [{ role: "user", content: "Chào bạn" }],
        stream: true,
      }),
    });

    const res = await worker.fetch(
      req,
      {
        EDGE_SECRET: SECRET,
        DEFAULT_MODEL: MODEL,
        AI_GATEWAY_ID: "retailpilot-ai",
        AI: { run: runMock },
        CACHE_KV: kv,
      },
      ctx,
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toContain("text/event-stream");
    expect(res.headers.get("Cache-Control")).toBe("no-cache");
    expect(res.headers.get("X-Accel-Buffering")).toBe("no");

    expect(runMock).toHaveBeenCalledTimes(1);
    expect(runMock).toHaveBeenCalledWith(
      MODEL,
      expect.objectContaining({
        messages: [{ role: "user", content: "Chào bạn" }],
        stream: true,
      }),
      {
        gateway: {
          id: "retailpilot-ai",
          skipCache: true,
        },
      },
    );

    expect(ctx.waitUntil).toHaveBeenCalledTimes(1);
    await Promise.all(waitUntilPromises);
    const ym = new Date().toISOString().slice(0, 7);
    expect(store.get(`stats:ai_calls:${ym}`)).toBe("1");

    const sseBody = await res.text();
    const { chunks, doneCount, rawDataLines } = parseSseDataLines(sseBody);
    expect(doneCount).toBe(1);
    expect(rawDataLines[rawDataLines.length - 1]).toBe("data: [DONE]");
    expect(chunks.map((c) => c.choices[0]?.delta?.content ?? "").join("")).toBe("Xin chào tạp hóa");
    expect(chunks.filter((c) => c.choices[0]?.finish_reason === "stop")).toHaveLength(1);
  });

  it("converts plain JSON fallback from Workers AI into a 1-chunk OpenAI SSE stream when stream=true", async () => {
    const runMock = vi.fn(async () => ({ response: "Tồn kho hôm nay ổn định." }));
    const ctx: WorkerExecutionContext = { waitUntil: vi.fn() };

    const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
      method: "POST",
      headers: {
        "X-Edge-Secret": SECRET,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        messages: [{ role: "user", content: "Tồn kho thế nào?" }],
        stream: true,
      }),
    });

    const res = await worker.fetch(
      req,
      {
        EDGE_SECRET: SECRET,
        DEFAULT_MODEL: MODEL,
        AI: { run: runMock },
      },
      ctx,
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toContain("text/event-stream");
    expect(res.headers.get("Cache-Control")).toBe("no-cache");
    expect(res.headers.get("X-Accel-Buffering")).toBe("no");

    const sseBody = await res.text();
    const { chunks, doneCount, rawDataLines } = parseSseDataLines(sseBody);
    expect(doneCount).toBe(1);
    expect(rawDataLines[rawDataLines.length - 1]).toBe("data: [DONE]");
    expect(chunks).toHaveLength(2);
    expect(chunks[0].choices[0].delta.content).toBe("Tồn kho hôm nay ổn định.");
    expect(chunks[0].choices[0].finish_reason).toBeNull();
    expect(chunks[1].choices[0].delta).toEqual({});
    expect(chunks[1].choices[0].finish_reason).toBe("stop");
  });

  it("keeps non-streaming JSON path with normalized tool_calls when tools are provided (even if stream=true)", async () => {
    const runMock = vi.fn<NonNullable<WorkerEnv["AI"]>["run"]>(async () => ({
      response: "",
      tool_calls: [
        {
          name: "lookup_sku",
          arguments: { query: "Mì Hảo Hảo", limit: 3 },
        },
      ],
    }));
    const ctx: WorkerExecutionContext = { waitUntil: vi.fn() };

    const tools = [
      {
        type: "function",
        function: {
          name: "lookup_sku",
          description: "Lookup SKU details",
          parameters: { type: "object", properties: { query: { type: "string" } } },
        },
      },
    ];

    const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${SECRET}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: MODEL,
        messages: [{ role: "user", content: "Kiểm tra Mì Hảo Hảo" }],
        tools,
        stream: true,
      }),
    });

    const res = await worker.fetch(
      req,
      {
        EDGE_SECRET: SECRET,
        DEFAULT_MODEL: MODEL,
        AI_GATEWAY_ID: "retailpilot-ai",
        AI: { run: runMock },
      },
      ctx,
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toContain("application/json");

    // Ensure stream: true was NOT sent to Workers AI when tools are present
    const calledInput = runMock.mock.calls[0]?.[1];
    expect(calledInput?.stream).toBeUndefined();
    expect(calledInput?.tools).toEqual(tools);

    const payload = (await res.json()) as {
      object: string;
      choices: Array<{
        finish_reason: string;
        message: {
          role: string;
          content: string;
          tool_calls?: Array<{
            id: string;
            type: string;
            function: { name: string; arguments: string };
          }>;
        };
      }>;
    };

    expect(payload.object).toBe("chat.completion");
    expect(payload.choices[0].finish_reason).toBe("tool_calls");
    expect(payload.choices[0].message.role).toBe("assistant");
    expect(payload.choices[0].message.tool_calls).toHaveLength(1);
    expect(payload.choices[0].message.tool_calls?.[0].type).toBe("function");
    expect(payload.choices[0].message.tool_calls?.[0].function.name).toBe("lookup_sku");
    expect(JSON.parse(payload.choices[0].message.tool_calls?.[0].function.arguments || "{}")).toEqual({
      query: "Mì Hảo Hảo",
      limit: 3,
    });
  });

  it("preserves non-streaming JSON response and gateway cache options when stream is omitted", async () => {
    const runMock = vi.fn<NonNullable<WorkerEnv["AI"]>["run"]>(async () => ({
      response: "Xin chào chủ tiệm!",
    }));
    const ctx: WorkerExecutionContext = { waitUntil: vi.fn() };

    const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${SECRET}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        messages: [{ role: "user", content: "Chào" }],
      }),
    });

    const res = await worker.fetch(
      req,
      {
        EDGE_SECRET: SECRET,
        DEFAULT_MODEL: MODEL,
        AI_GATEWAY_ID: "retailpilot-ai",
        AI: { run: runMock },
      },
      ctx,
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toContain("application/json");
    expect(runMock).toHaveBeenCalledWith(
      MODEL,
      expect.not.objectContaining({ stream: true }),
      {
        gateway: {
          id: "retailpilot-ai",
          skipCache: true,
        },
      },
    );

    const payload = (await res.json()) as {
      object: string;
      choices: Array<{ message: { content: string }; finish_reason: string }>;
    };
    expect(payload.object).toBe("chat.completion");
    expect(payload.choices[0].message.content).toBe("Xin chào chủ tiệm!");
    expect(payload.choices[0].finish_reason).toBe("stop");
  });

  it("keeps non-streaming JSON path for stream=false and non-boolean stream values like 'false' or 1", async () => {
    for (const streamVal of [false, "false", 1]) {
      const runMock = vi.fn<NonNullable<WorkerEnv["AI"]>["run"]>(async () => ({
        response: `non-stream-${String(streamVal)}`,
      }));
      const ctx: WorkerExecutionContext = { waitUntil: vi.fn() };

      const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${SECRET}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          messages: [{ role: "user", content: "Kiểm tra tồn kho" }],
          stream: streamVal,
        }),
      });

      const res = await worker.fetch(
        req,
        {
          EDGE_SECRET: SECRET,
          DEFAULT_MODEL: MODEL,
          AI_GATEWAY_ID: "retailpilot-ai",
          AI: { run: runMock },
        },
        ctx,
      );

      expect(res.status).toBe(200);
      expect(res.headers.get("Content-Type")).toContain("application/json");
      const calledInput = runMock.mock.calls[0]?.[1];
      expect(calledInput?.stream).toBeUndefined();

      const payload = (await res.json()) as {
        object: string;
        choices: Array<{ message: { content: string } }>;
      };
      expect(payload.object).toBe("chat.completion");
      expect(payload.choices[0].message.content).toBe(`non-stream-${String(streamVal)}`);
    }
  });

  it("uses SSE streaming when tools is an empty array and stream=true without forwarding tools", async () => {
    const upstreamText = 'data: {"response":"Sẵn sàng hỗ trợ!"}\n\ndata: [DONE]\n\n';
    const runMock = vi.fn<NonNullable<WorkerEnv["AI"]>["run"]>(async () =>
      makeChunkedByteStream(upstreamText, 6),
    );
    const ctx: WorkerExecutionContext = { waitUntil: vi.fn() };

    const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${SECRET}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        messages: [{ role: "user", content: "Chào" }],
        tools: [],
        stream: true,
      }),
    });

    const res = await worker.fetch(
      req,
      {
        EDGE_SECRET: SECRET,
        DEFAULT_MODEL: MODEL,
        AI_GATEWAY_ID: "retailpilot-ai",
        AI: { run: runMock },
      },
      ctx,
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toContain("text/event-stream");
    expect(res.headers.get("Cache-Control")).toBe("no-cache");
    expect(res.headers.get("X-Accel-Buffering")).toBe("no");

    const calledInput = runMock.mock.calls[0]?.[1];
    expect(calledInput?.stream).toBe(true);
    expect(calledInput?.tools).toBeUndefined();

    const sseBody = await res.text();
    const { chunks, doneCount } = parseSseDataLines(sseBody);
    expect(doneCount).toBe(1);
    expect(chunks.map((c) => c.choices[0]?.delta?.content ?? "").join("")).toBe("Sẵn sàng hỗ trợ!");
  });

  it("returns 401 unauthorized when secret header is missing or invalid", async () => {
    const runMock = vi.fn();
    const ctx: WorkerExecutionContext = { waitUntil: vi.fn() };

    const req = new Request("https://edge.retailpilot.test/ai/v1/chat/completions", {
      method: "POST",
      headers: {
        Authorization: "Bearer wrong-secret",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        messages: [{ role: "user", content: "Xin chào" }],
        stream: true,
      }),
    });

    const res = await worker.fetch(
      req,
      {
        EDGE_SECRET: SECRET,
        AI: { run: runMock },
      },
      ctx,
    );

    expect(res.status).toBe(401);
    expect(res.headers.get("Content-Type")).toContain("application/json");
    expect(await res.json()).toEqual({ error: "unauthorized" });
    expect(runMock).not.toHaveBeenCalled();
  });
});

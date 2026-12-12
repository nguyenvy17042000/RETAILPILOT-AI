/**
 * RetailPilot AI — Cloudflare Edge Service Worker (`retailpilot-edge`)
 *
 * Exposes authenticated edge endpoints backed by native Cloudflare bindings:
 *   - Workers AI (`env.AI`) routed through Cloudflare AI Gateway (`AI_GATEWAY_ID`)
 *     with OpenAI-compatible `POST /ai/v1/chat/completions` + native tool_calls.
 *   - Cloudflare R2 (`env.UPLOADS_BUCKET`) object upload/download/list/delete at `/r2/*`.
 *   - Cloudflare KV (`env.CACHE_KV`) for distributed edge rate limiting, telemetry, and cache.
 */

const DEFAULT_MODEL = "@cf/mistralai/mistral-small-3.1-24b-instruct";

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

async function constantTimeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) {
    return false;
  }
  const enc = new TextEncoder();
  const [ha, hb] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(a)),
    crypto.subtle.digest("SHA-256", enc.encode(b)),
  ]);
  const ba = new Uint8Array(ha);
  const bb = new Uint8Array(hb);
  if (ba.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < ba.length; i++) {
    diff |= ba[i] ^ bb[i];
  }
  return diff === 0;
}

async function isAuthorized(request, env) {
  const expected = env.EDGE_SECRET || "";
  if (!expected) return false;
  const authHeader = request.headers.get("Authorization") || "";
  let candidate = "";
  if (authHeader.toLowerCase().startsWith("bearer ")) {
    candidate = authHeader.slice(7).trim();
  } else {
    candidate = (request.headers.get("X-Edge-Secret") || "").trim();
  }
  return constantTimeEqual(candidate, expected);
}

function normalizeToolCalls(rawCalls) {
  if (!Array.isArray(rawCalls) || rawCalls.length === 0) return [];
  return rawCalls
    .map((tc, idx) => {
      if (!tc || typeof tc !== "object") return null;
      const fn = tc.function && typeof tc.function === "object" ? tc.function : tc;
      const name = String(fn.name || "").trim();
      if (!name) return null;
      const rawArgs = fn.arguments !== undefined ? fn.arguments : {};
      const argStr =
        typeof rawArgs === "string"
          ? rawArgs
          : JSON.stringify(rawArgs && typeof rawArgs === "object" ? rawArgs : {});
      return {
        id: String(tc.id || `call_cf_${idx}_${Date.now()}`),
        type: "function",
        function: {
          name,
          arguments: argStr,
        },
      };
    })
    .filter(Boolean);
}

function toOpenAIChatCompletion(raw, model) {
  const created = Math.floor(Date.now() / 1000);
  if (raw && typeof raw === "object" && Array.isArray(raw.choices) && raw.choices.length > 0) {
    const choices = raw.choices.map((ch, index) => {
      const msg = (ch && ch.message) || {};
      const toolCalls = normalizeToolCalls(msg.tool_calls);
      const outMsg = {
        role: msg.role || "assistant",
        content: msg.content != null ? String(msg.content) : "",
      };
      if (toolCalls.length > 0) {
        outMsg.tool_calls = toolCalls;
      }
      return {
        index: ch.index ?? index,
        message: outMsg,
        finish_reason: ch.finish_reason || (toolCalls.length > 0 ? "tool_calls" : "stop"),
      };
    });
    return {
      id: raw.id || `chatcmpl-cf-${created}`,
      object: "chat.completion",
      created: raw.created || created,
      model: raw.model || model,
      choices,
      usage: raw.usage || undefined,
    };
  }

  const text =
    raw && typeof raw === "object" && raw.response != null
      ? typeof raw.response === "string"
        ? raw.response
        : JSON.stringify(raw.response)
      : typeof raw === "string"
        ? raw
        : "";
  const toolCalls = normalizeToolCalls(raw && typeof raw === "object" ? raw.tool_calls : []);
  const message = {
    role: "assistant",
    content: text,
  };
  if (toolCalls.length > 0) {
    message.tool_calls = toolCalls;
  }

  return {
    id: `chatcmpl-cf-${created}`,
    object: "chat.completion",
    created,
    model,
    choices: [
      {
        index: 0,
        message,
        finish_reason: toolCalls.length > 0 ? "tool_calls" : "stop",
      },
    ],
    usage: (raw && typeof raw === "object" && raw.usage) || undefined,
  };
}

const SSE_HEADERS = {
  "Content-Type": "text/event-stream; charset=utf-8",
  "Cache-Control": "no-cache",
  "X-Accel-Buffering": "no",
};

function formatOpenAiSseChunk({ id, created, model, delta, finishReason }) {
  return `data: ${JSON.stringify({
    id,
    object: "chat.completion.chunk",
    created,
    model,
    choices: [
      {
        index: 0,
        delta,
        finish_reason: finishReason,
      },
    ],
  })}\n\n`;
}

function extractSseChunkText(parsed) {
  if (!parsed || typeof parsed !== "object") return "";
  if (typeof parsed.response === "string" && parsed.response.length > 0) {
    return parsed.response;
  }
  const deltaContent = parsed.choices?.[0]?.delta?.content;
  if (typeof deltaContent === "string" && deltaContent.length > 0) {
    return deltaContent;
  }
  return "";
}

export function createWorkersAiToOpenAiSseStream(upstreamStream, model) {
  const decoder = new TextDecoder("utf-8");
  const encoder = new TextEncoder();
  const created = Math.floor(Date.now() / 1000);
  const completionId = `chatcmpl-cf-${created}-${Math.random().toString(36).slice(2, 8)}`;
  const resolvedModel = model || DEFAULT_MODEL;
  let buffer = "";
  let finished = false;
  let latestUsage = null;

  const emitFinish = (controller) => {
    if (finished) return;
    finished = true;
    controller.enqueue(
      encoder.encode(
        formatOpenAiSseChunk({
          id: completionId,
          created,
          model: resolvedModel,
          delta: {},
          finishReason: "stop",
        })
      )
    );
    if (latestUsage) {
      controller.enqueue(
        encoder.encode(
          `data: ${JSON.stringify({
            id: completionId,
            object: "chat.completion.chunk",
            created,
            model: resolvedModel,
            choices: [],
            usage: latestUsage,
          })}\n\n`
        )
      );
    }
    controller.enqueue(encoder.encode("data: [DONE]\n\n"));
  };

  const processLine = (rawLine, controller) => {
    if (finished) return;
    const trimmed = rawLine.trim();
    if (!trimmed || trimmed.startsWith(":") || !trimmed.startsWith("data:")) {
      return;
    }
    const payload = trimmed.slice(5).trim();
    if (!payload) return;
    if (payload === "[DONE]") {
      emitFinish(controller);
      return;
    }
    let parsed;
    try {
      parsed = JSON.parse(payload);
    } catch {
      return;
    }
    if (
      parsed &&
      typeof parsed === "object" &&
      parsed.usage &&
      typeof parsed.usage === "object" &&
      !Array.isArray(parsed.usage) &&
      Object.keys(parsed.usage).length > 0
    ) {
      latestUsage = parsed.usage;
    }
    const content = extractSseChunkText(parsed);
    if (content.length > 0) {
      controller.enqueue(
        encoder.encode(
          formatOpenAiSseChunk({
            id: completionId,
            created,
            model: resolvedModel,
            delta: { content },
            finishReason: null,
          })
        )
      );
    }
  };

  const transform = new TransformStream({
    transform(chunk, controller) {
      if (finished || chunk == null) return;
      const text =
        typeof chunk === "string" ? chunk : decoder.decode(chunk, { stream: true });
      if (!text) return;
      buffer += text;
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        processLine(line, controller);
        if (finished) break;
      }
    },
    flush(controller) {
      if (!finished) {
        buffer += decoder.decode();
        if (buffer) {
          const remainingLines = buffer.split(/\r?\n/);
          buffer = "";
          for (const line of remainingLines) {
            processLine(line, controller);
            if (finished) break;
          }
        }
        emitFinish(controller);
      }
    },
  });

  return upstreamStream.pipeThrough(transform);
}

function createSingleChunkOpenAiSseStream(raw, model) {
  const encoder = new TextEncoder();
  const completion = toOpenAIChatCompletion(raw, model);
  const created = completion.created || Math.floor(Date.now() / 1000);
  const completionId = completion.id || `chatcmpl-cf-${created}`;
  const resolvedModel = completion.model || model || DEFAULT_MODEL;
  const content = completion.choices?.[0]?.message?.content || "";

  return new ReadableStream({
    start(controller) {
      if (content.length > 0) {
        controller.enqueue(
          encoder.encode(
            formatOpenAiSseChunk({
              id: completionId,
              created,
              model: resolvedModel,
              delta: { content },
              finishReason: null,
            })
          )
        );
      }
      controller.enqueue(
        encoder.encode(
          formatOpenAiSseChunk({
            id: completionId,
            created,
            model: resolvedModel,
            delta: {},
            finishReason: "stop",
          })
        )
      );
      controller.enqueue(encoder.encode("data: [DONE]\n\n"));
      controller.close();
    },
  });
}

function sanitizeR2Key(rawPath) {
  const decoded = decodeURIComponent(rawPath || "").replace(/^\/+/, "");
  if (!decoded || decoded.includes("..") || decoded.includes("\\")) {
    return null;
  }
  return decoded;
}

async function incrementKvCounter(env, key, ttlSeconds = null) {
  if (!env.CACHE_KV) return 0;
  try {
    const prev = parseInt((await env.CACHE_KV.get(key)) || "0", 10) || 0;
    const next = prev + 1;
    const opts = ttlSeconds ? { expirationTtl: ttlSeconds } : undefined;
    await env.CACHE_KV.put(key, String(next), opts);
    return next;
  } catch {
    return 0;
  }
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const pathname = url.pathname;

    if (request.method === "GET" && pathname === "/") {
      return jsonResponse({
        service: "RetailPilot AI Cloudflare Edge",
        status: "online",
      });
    }

    if (!(await isAuthorized(request, env))) {
      return jsonResponse({ error: "unauthorized" }, 401);
    }

    // 1. Live Cloudflare bindings health & KV telemetry
    if (request.method === "GET" && pathname === "/health") {
      const ym = new Date().toISOString().slice(0, 7);
      let aiCallsMonth = 0;
      let r2ObjectsCount = 0;
      if (env.CACHE_KV) {
        try {
          aiCallsMonth = parseInt((await env.CACHE_KV.get(`stats:ai_calls:${ym}`)) || "0", 10) || 0;
        } catch {
          aiCallsMonth = 0;
        }
      }
      if (env.UPLOADS_BUCKET) {
        try {
          const listed = await env.UPLOADS_BUCKET.list({ limit: 100 });
          r2ObjectsCount = Array.isArray(listed.objects) ? listed.objects.length : 0;
        } catch {
          r2ObjectsCount = -1;
        }
      }
      return jsonResponse({
        ok: true,
        worker: "retailpilot-edge",
        services: {
          r2_connected: Boolean(env.UPLOADS_BUCKET),
          r2_bucket: env.R2_BUCKET_NAME || "retailpilot-uploads",
          r2_objects_sample_count: r2ObjectsCount,
          workers_ai_connected: Boolean(env.AI),
          default_model: env.DEFAULT_MODEL || DEFAULT_MODEL,
          ai_gateway_id: env.AI_GATEWAY_ID || "retailpilot-ai",
          kv_connected: Boolean(env.CACHE_KV),
          kv_ai_calls_this_month: aiCallsMonth,
        },
      });
    }

    // 2. OpenAI-compatible Chat Completions via Cloudflare Workers AI + AI Gateway
    if (request.method === "POST" && pathname === "/ai/v1/chat/completions") {
      if (!env.AI) {
        return jsonResponse({ error: "Workers AI binding not configured" }, 503);
      }

      let body;
      try {
        body = await request.json();
      } catch {
        return jsonResponse({ error: "Invalid JSON request body" }, 400);
      }

      const messages = Array.isArray(body.messages) ? body.messages : [];
      if (messages.length === 0) {
        return jsonResponse({ error: "messages must be a non-empty array" }, 400);
      }

      // Edge per-store rate limiting backed by Cloudflare KV (max 60 req/min/store)
      const storeTag = (request.headers.get("X-Store-Id") || "global").replace(/[^a-zA-Z0-9_-]/g, "");
      if (env.CACHE_KV) {
        const minuteBucket = Math.floor(Date.now() / 60000);
        const rlKey = `rl:ai:${storeTag}:${minuteBucket}`;
        const hits = await incrementKvCounter(env, rlKey, 120);
        if (hits > 60) {
          return jsonResponse({ error: "Cloudflare Edge KV rate limit exceeded" }, 429);
        }
      }

      const requestedModel = String(body.model || "").trim();
      const targetModel = requestedModel.startsWith("@cf/")
        ? requestedModel
        : env.DEFAULT_MODEL || DEFAULT_MODEL;

      const hasTools = Array.isArray(body.tools) && body.tools.length > 0;
      const wantStream = body.stream === true && !hasTools;

      const aiInput = {
        messages,
        temperature: typeof body.temperature === "number" ? body.temperature : 0.2,
        max_tokens: typeof body.max_tokens === "number" ? Math.min(body.max_tokens, 2048) : 1200,
      };
      if (typeof body.frequency_penalty === "number") {
        aiInput.frequency_penalty = body.frequency_penalty;
      }
      if (typeof body.presence_penalty === "number") {
        aiInput.presence_penalty = body.presence_penalty;
      }
      if (hasTools) {
        aiInput.tools = body.tools;
      }

      const gatewayId = String(env.AI_GATEWAY_ID || "").trim();
      const runPayload = wantStream ? { ...aiInput, stream: true } : aiInput;
      const runOptions = gatewayId
        ? {
            gateway: {
              id: gatewayId,
              skipCache: true,
            },
          }
        : undefined;
      let aiRaw;
      try {
        aiRaw = runOptions
          ? await env.AI.run(targetModel, runPayload, runOptions)
          : await env.AI.run(targetModel, runPayload);
      } catch (err) {
        return jsonResponse(
          {
            error: {
              message: `Workers AI inference error: ${String(err)}`,
              type: "workers_ai_error",
            },
          },
          502
        );
      }

      const ym = new Date().toISOString().slice(0, 7);
      ctx.waitUntil(incrementKvCounter(env, `stats:ai_calls:${ym}`));

      if (wantStream) {
        const sseStream =
          aiRaw && typeof aiRaw.pipeThrough === "function"
            ? createWorkersAiToOpenAiSseStream(aiRaw, targetModel)
            : createSingleChunkOpenAiSseStream(aiRaw, targetModel);
        return new Response(sseStream, {
          status: 200,
          headers: SSE_HEADERS,
        });
      }

      return jsonResponse(toOpenAIChatCompletion(aiRaw, targetModel));
    }

    // 3. Cloudflare R2 Object Storage Proxy (`/r2` list, `/r2/<key>` PUT/GET/DELETE)
    if (pathname === "/r2" && request.method === "GET") {
      if (!env.UPLOADS_BUCKET) {
        return jsonResponse({ error: "R2 binding not configured" }, 503);
      }
      const prefix = url.searchParams.get("prefix") || undefined;
      const limit = Math.min(Math.max(parseInt(url.searchParams.get("limit") || "50", 10) || 50, 1), 200);
      const listed = await env.UPLOADS_BUCKET.list({ prefix, limit });
      return jsonResponse({
        ok: true,
        bucket: env.R2_BUCKET_NAME || "retailpilot-uploads",
        truncated: Boolean(listed.truncated),
        objects: (listed.objects || []).map((obj) => ({
          key: obj.key,
          size: obj.size,
          etag: obj.etag,
          uploaded: obj.uploaded,
        })),
      });
    }

    if (pathname.startsWith("/r2/")) {
      if (!env.UPLOADS_BUCKET) {
        return jsonResponse({ error: "R2 binding not configured" }, 503);
      }
      const key = sanitizeR2Key(pathname.slice(4));
      if (!key) {
        return jsonResponse({ error: "Invalid R2 object key" }, 400);
      }

      if (request.method === "PUT") {
        const contentType =
          request.headers.get("Content-Type") || "application/octet-stream";
        const bytes = await request.arrayBuffer();
        const obj = await env.UPLOADS_BUCKET.put(key, bytes, {
          httpMetadata: { contentType },
          customMetadata: {
            source: "retailpilot-api",
            uploadedAt: new Date().toISOString(),
          },
        });
        return jsonResponse({
          ok: true,
          bucket: env.R2_BUCKET_NAME || "retailpilot-uploads",
          key,
          etag: obj?.etag || "",
          size: bytes.byteLength,
        });
      }

      if (request.method === "GET") {
        const obj = await env.UPLOADS_BUCKET.get(key);
        if (!obj) {
          return jsonResponse({ error: "Object not found" }, 404);
        }
        const headers = new Headers();
        obj.writeHttpMetadata(headers);
        headers.set("etag", obj.httpEtag);
        return new Response(obj.body, { status: 200, headers });
      }

      if (request.method === "DELETE") {
        await env.UPLOADS_BUCKET.delete(key);
        return jsonResponse({ ok: true, deleted: key });
      }
    }

    // 4. Cloudflare KV Cache endpoint (`/kv/<key>`)
    if (pathname.startsWith("/kv/")) {
      if (!env.CACHE_KV) {
        return jsonResponse({ error: "KV binding not configured" }, 503);
      }
      const key = sanitizeR2Key(pathname.slice(4));
      if (!key) {
        return jsonResponse({ error: "Invalid KV key" }, 400);
      }
      if (request.method === "GET") {
        const val = await env.CACHE_KV.get(key);
        if (val === null) return jsonResponse({ ok: false, found: false }, 404);
        return jsonResponse({ ok: true, found: true, key, value: val });
      }
      if (request.method === "PUT") {
        const value = await request.text();
        const ttl = parseInt(url.searchParams.get("ttl") || "0", 10);
        const opts = ttl >= 60 ? { expirationTtl: ttl } : undefined;
        await env.CACHE_KV.put(key, value, opts);
        return jsonResponse({ ok: true, key });
      }
      if (request.method === "DELETE") {
        await env.CACHE_KV.delete(key);
        return jsonResponse({ ok: true, deleted: key });
      }
    }

    return jsonResponse({ error: "Not found" }, 404);
  },
};

import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CopilotComposer } from "../components/copilot/CopilotComposer";
import { MessageList } from "../components/copilot/MessageList";
import { ResponseRenderer, TextAnswer } from "../components/copilot/ResponseRenderer";
import type {
  ActionProposalData,
  BudgetSimulationData,
  ClarificationData,
  ComparisonTableData,
  CopilotChatMessage,
  MentionItem,
  PersistedChatMessageOut,
  PersistedChatSessionOut,
  ProductInsightData,
  ZaloDraftData,
} from "../components/copilot/types";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { CopilotProvider, type ConfirmProposalResult } from "../lib/copilot";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";

const BANNED_JARGON = [
  "OR-Tools",
  "MIP",
  "Safe Greedy",
  "walk-forward",
  "WAPE",
  "MAPE",
  "P90",
  "FIFO",
  "PurchaseContext",
  "ở sidebar",
  "LightGBM",
];

const MOCK_OWNER_ME: AuthMeResponse = {
  user: {
    id: 1,
    identifier: "0901234567",
    full_name: "Nguyễn Thị Lan",
    role: "owner",
    created_at: "2026-11-20T08:00:00Z",
  },
  store: {
    id: 10,
    owner_id: 1,
    name: "Tạp hóa Cô Lan",
    business_type: "grocery",
    pos_source: "kiotviet",
    default_budget_vnd: 6_000_000,
    default_horizon_days: 7,
    column_mappings_json: {},
    ai_cloud_enabled: true,
    ai_mask_cost: false,
    active_upload_id: 101,
    is_demo_mode: false,
    created_at: "2026-11-20T08:00:00Z",
  },
  subscription: {
    id: 5,
    store_id: 10,
    plan_code: "trial",
    status: "trialing",
    trial_ends_at: "2026-12-04T08:00:00Z",
    current_period_end: null,
    upgrade_request_note: null,
    upgrade_requested_at: null,
    updated_at: "2026-11-20T08:00:00Z",
    days_remaining: 12,
  },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeControlledSseResponse() {
  const encoder = new TextEncoder();
  let controllerRef!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controllerRef = controller;
    },
  });
  const response = new Response(stream, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache",
    },
  });
  return {
    response,
    pushText(chunk: string) {
      controllerRef.enqueue(encoder.encode(chunk));
    },
    close() {
      controllerRef.close();
    },
  };
}

function assertValidHtml5Buttons(root: HTMLElement): void {
  const buttons = root.querySelectorAll("button");
  for (const btn of Array.from(buttons)) {
    expect(btn.querySelector("h1, h2, h3, h4, div, p, article, section")).toBeNull();
  }
}

function assertNoBannedJargon(text: string): void {
  const lowered = text.toLowerCase();
  for (const term of BANNED_JARGON) {
    expect(lowered).not.toContain(term.toLowerCase());
  }
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  window.sessionStorage.clear();
});

describe("Task 8: Safe GFM Markdown & Rich Generative UI Cards", () => {
  it("TextAnswer renders GFM Markdown tables, ordered lists, italic, inline code, handles uneven pipes, and strictly escapes HTML/script tags", () => {
    const markdown = [
      "### Tổng hợp nhanh",
      "",
      "Xem mã `SP001` có **biên lãi tốt** và *nhu cầu ổn định*.",
      "",
      "1. Ưu tiên nhập mặt hàng sắp hết",
      "2. Kiểm tra lại nhà cung cấp giao nhanh",
      "",
      "| Mặt hàng | Tồn kho | Giá nhập |",
      "| --- | ---: | ---: |",
      "| Mì Hảo Hảo | 12 thùng | 115.000đ |",
      "| Sữa tươi | 4 thùng |",
      "",
      "<script>alert(1)</script> và <img src=x onerror=alert(1)>",
      "",
      "Dòng có dấu | nhưng không phải bảng",
    ].join("\n");

    const { container } = render(<TextAnswer text={markdown} />);

    // Strictly zero raw HTML script or img tags
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<script>alert(1)</script>");

    // GFM table rendered cleanly inside horizontal scroll wrapper
    const table = container.querySelector("table");
    expect(table).not.toBeNull();
    const headers = Array.from(table!.querySelectorAll("th")).map((el) => el.textContent?.trim());
    expect(headers).toEqual(["Mặt hàng", "Tồn kho", "Giá nhập"]);
    const cells = Array.from(table!.querySelectorAll("tbody td")).map((el) => el.textContent?.trim());
    expect(cells).toContain("Mì Hảo Hảo");
    expect(cells).toContain("115.000đ");
    expect(cells).toContain("Sữa tươi");
    // Uneven row padded without crashing (2 rows x 3 columns = 6 cells)
    expect(cells).toHaveLength(6);

    // Ordered list, inline code, bold, italic
    const ol = container.querySelector("ol");
    expect(ol).not.toBeNull();
    expect(ol!.querySelectorAll("li")).toHaveLength(2);
    expect(container.querySelector("code")?.textContent).toBe("SP001");
    expect(container.querySelector("strong")?.textContent).toBe("biên lãi tốt");
    expect(container.querySelector("em")?.textContent).toBe("nhu cầu ổn định");
    expect(screen.getByText(/Dòng có dấu \| nhưng không phải bảng/)).toBeInTheDocument();
  });

  it("ComparisonTableCard renders side-by-side products and formatted metrics", () => {
    const compData: ComparisonTableData = {
      title: "So sánh 2 mặt hàng (7 ngày)",
      horizon_days: 7,
      products: [
        { sku: "MI01", product_name: "Mì Hảo Hảo thùng 30 gói", unit: "thùng", supplier: "NPP Acecook" },
        { sku: "SUA01", product_name: "Sữa tươi Vinamilk", unit: "thùng", supplier: "NPP Vinamilk" },
      ],
      rows: [
        { metric_label: "Tồn kho hiện tại", values: [6, 14], format: "qty" },
        { metric_label: "Số ngày đủ bán", values: [3.5, 12], format: "days" },
        { metric_label: "Giá nhập", values: [115000, 320000], format: "vnd" },
        { metric_label: "Biên lợi nhuận", values: [18.5, 22], format: "pct" },
        { metric_label: "Trạng thái tồn kho", values: ["Sắp hết", "Ổn định"], format: "text" },
      ],
      can_view_financials: true,
    };

    const msg: CopilotChatMessage = {
      id: "m-comp",
      role: "assistant",
      text: "Dưới đây là bảng so sánh chi tiết:",
      cards: [{ card_type: "comparison_table", data: compData as unknown as Record<string, unknown> }],
    };

    const { container } = render(
      <ResponseRenderer message={msg} onTriggerCta={vi.fn()} />
    );

    expect(screen.getByText("So sánh 2 mặt hàng (7 ngày)")).toBeInTheDocument();
    expect(screen.getByText("Mì Hảo Hảo thùng 30 gói")).toBeInTheDocument();
    expect(screen.getByText("Sữa tươi Vinamilk")).toBeInTheDocument();
    expect(screen.getByText("115.000đ")).toBeInTheDocument();
    expect(screen.getByText("320.000đ")).toBeInTheDocument();
    expect(screen.getByText("3,5 ngày")).toBeInTheDocument();
    expect(screen.getByText("18,5%")).toBeInTheDocument();
    expect(screen.getByText("22%")).toBeInTheDocument();
    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("ActionProposalCard confirms pending PO preventing double-click, displays PO-00012 + history CTA, handles expired/409 regenerate, and handles cancelled", async () => {
    const user = userEvent.setup();
    const onTriggerCta = vi.fn();

    let resolveConfirm!: (value: ConfirmProposalResult) => void;
    const onConfirmProposal = vi.fn(
      () =>
        new Promise<ConfirmProposalResult>((resolve) => {
          resolveConfirm = resolve;
        })
    );
    const onCancelProposal = vi.fn(async () => null);
    const onRegenerateProposal = vi.fn();

    const pendingPo: ActionProposalData = {
      proposal_uid: "prop-po-12",
      action_type: "confirm_purchase_order",
      title: "Xác nhận chốt đơn nhập hàng",
      summary: "2 mặt hàng · 3.300.000đ · 7 ngày",
      status: "pending",
      safety_note: "Chỉ chốt lưu đơn trên RetailPilot AI — chưa tự đẩy phiếu nhập sang KiotViet.",
      preview: {
        horizon_days: 7,
        budget_vnd: 3_000_000,
        total_cost_vnd: 3_300_000,
        items: [
          {
            sku: "MI01",
            product_name: "Mì Hảo Hảo thùng 30 gói",
            unit: "thùng",
            supplier: "NPP Acecook",
            qty: 10,
            unit_cost_vnd: 138_000,
            subtotal_vnd: 1_380_000,
          },
          {
            sku: "SUA01",
            product_name: "Sữa tươi Vinamilk",
            unit: "thùng",
            supplier: "NPP Vinamilk",
            qty: 6,
            unit_cost_vnd: 320_000,
            subtotal_vnd: 1_920_000,
          },
        ],
        snapped_notes: [
          "Mì Hảo Hảo (MI01): tự làm tròn từ 8 lên 10 thùng theo quy cách 5 thùng/kiện.",
        ],
        warnings: ["Tổng tiền chốt đơn (3.300.000đ) vượt ngân sách 3.000.000đ khoảng 300.000đ."],
      },
    };

    const msgPending: CopilotChatMessage = {
      id: "m-po-pending",
      role: "assistant",
      text: "Mình đã chuẩn bị bản xem trước đơn nhập:",
      cards: [{ card_type: "action_proposal", data: pendingPo as unknown as Record<string, unknown> }],
    };

    const { container, rerender } = render(
      <ResponseRenderer
        message={msgPending}
        onTriggerCta={onTriggerCta}
        onConfirmProposal={onConfirmProposal}
        onCancelProposal={onCancelProposal}
        onRegenerateProposal={onRegenerateProposal}
      />
    );

    expect(screen.getByText("Chờ xác nhận")).toBeInTheDocument();
    expect(screen.getByText(/Chỉ chốt lưu đơn trên RetailPilot AI/)).toBeInTheDocument();
    expect(screen.getByText(/vượt ngân sách 3\.000\.000đ/)).toBeInTheDocument();
    expect(screen.getByText(/tự làm tròn từ 8 lên 10 thùng/)).toBeInTheDocument();

    const confirmBtn = screen.getByRole("button", { name: /Xác nhận thực hiện/i });
    const cancelBtn = screen.getByRole("button", { name: /^Hủy$/i });

    // Rapid double click: second click must be ignored and buttons disabled immediately
    fireEvent.click(confirmBtn);
    fireEvent.click(confirmBtn);
    expect(onConfirmProposal).toHaveBeenCalledTimes(1);
    expect(onConfirmProposal).toHaveBeenCalledWith("prop-po-12");
    expect(confirmBtn).toBeDisabled();
    expect(cancelBtn).toBeDisabled();

    // Resolve confirmation with PO-00012
    await act(async () => {
      resolveConfirm({
        ok: true,
        status: "confirmed",
        message: "Đã chốt đơn PO-00012",
        proposal: {
          ...pendingPo,
          status: "confirmed",
          result: { order_id: 12, order_code: "PO-00012", total_cost_vnd: 3_300_000, item_count: 2 },
        },
      });
    });

    await waitFor(() => {
      expect(screen.getByText(/Đã xác nhận · PO-00012/)).toBeInTheDocument();
    });

    const historyBtn = screen.getByRole("button", { name: /Xem lịch sử đơn nhập/i });
    await user.click(historyBtn);
    expect(onTriggerCta).toHaveBeenCalledWith(
      expect.objectContaining({ path: "/app/orders?tab=history" })
    );

    // Expired / 409 conflict state shows amber drift banner + "Tạo lại bản xem trước"
    const expiredProposal: ActionProposalData = {
      ...pendingPo,
      proposal_uid: "prop-po-expired",
      status: "expired",
    };
    rerender(
      <ResponseRenderer
        message={{
          id: "m-po-expired",
          role: "assistant",
          text: "",
          cards: [
            { card_type: "action_proposal", data: expiredProposal as unknown as Record<string, unknown> },
          ],
        }}
        onTriggerCta={onTriggerCta}
        onRegenerateProposal={onRegenerateProposal}
      />
    );

    expect(screen.getByText(/Đã hết hạn/)).toBeInTheDocument();
    expect(screen.getByText(/tồn kho\/giá vốn vừa thay đổi/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Tính lại phương án mới/i }));
    expect(onRegenerateProposal).toHaveBeenCalledWith(expiredProposal);

    // Cancelled state shows muted text
    const cancelledProposal: ActionProposalData = {
      ...pendingPo,
      proposal_uid: "prop-po-cancel",
      status: "cancelled",
    };
    rerender(
      <ResponseRenderer
        message={{
          id: "m-po-cancel",
          role: "assistant",
          text: "",
          cards: [
            { card_type: "action_proposal", data: cancelledProposal as unknown as Record<string, unknown> },
          ],
        }}
        onTriggerCta={onTriggerCta}
      />
    );
    expect(screen.getByText("Đã hủy yêu cầu")).toBeInTheDocument();

    // update_sku_overrides before -> after diff preview
    const overrideProposal: ActionProposalData = {
      proposal_uid: "prop-ov-1",
      action_type: "update_sku_overrides",
      title: "Cập nhật thông số mặt hàng",
      summary: "Cập nhật giá nhập cho 1 mặt hàng",
      status: "pending",
      preview: {
        changes: [
          {
            sku: "OMO01",
            product_name: "Bột giặt Omo 3kg",
            fields: [
              { field: "purchase_unit_cost", label: "Giá nhập", before: 110000, after: 120000 },
            ],
          },
        ],
      },
    };
    rerender(
      <ResponseRenderer
        message={{
          id: "m-ov",
          role: "assistant",
          text: "",
          cards: [
            { card_type: "action_proposal", data: overrideProposal as unknown as Record<string, unknown> },
          ],
        }}
        onTriggerCta={onTriggerCta}
      />
    );
    expect(screen.getByText("Bột giặt Omo 3kg")).toBeInTheDocument();
    expect(screen.getByText("110.000đ")).toBeInTheDocument();
    expect(screen.getByText("120.000đ")).toBeInTheDocument();

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("ClarificationCard fires onSelectClarification and ZaloDraftCard copies message to clipboard", async () => {
    const user = userEvent.setup();
    const onSelectClarification = vi.fn();
    const writeTextMock = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
    });

    const clarification: ClarificationData = {
      question: "Bạn muốn kiểm tra loại sữa nào?",
      options: [
        { label: "Sữa tươi Vinamilk", value: "Kiểm tra tồn kho Sữa tươi Vinamilk" },
        { label: "Sữa đặc Ông Thọ", value: "Kiểm tra tồn kho Sữa đặc Ông Thọ" },
      ],
    };
    const zalo: ZaloDraftData = {
      supplier: "NPP Acecook",
      order_code: "PO-00012",
      message_text: "Chào NPP Acecook, cửa hàng xin đặt 10 thùng Mì Hảo Hảo.",
      item_count: 1,
    };

    const msg: CopilotChatMessage = {
      id: "m-multi",
      role: "assistant",
      text: "Mình cần làm rõ một chút và đã soạn sẵn mẫu Zalo:",
      cards: [
        { card_type: "clarification", data: clarification as unknown as Record<string, unknown> },
        { card_type: "zalo_draft", data: zalo as unknown as Record<string, unknown> },
      ],
    };

    const { container } = render(
      <ResponseRenderer
        message={msg}
        onTriggerCta={vi.fn()}
        onSelectClarification={onSelectClarification}
      />
    );

    // Both cards rendered in a single multi-card message
    expect(screen.getByText("Bạn muốn kiểm tra loại sữa nào?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sữa tươi Vinamilk" }));
    expect(onSelectClarification).toHaveBeenCalledWith("Kiểm tra tồn kho Sữa tươi Vinamilk");

    expect(screen.getByText("Mẫu tin nhắn Zalo · NPP Acecook")).toBeInTheDocument();
    expect(screen.getByText("PO-00012")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Sao chép gửi Zalo/i }));
    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(zalo.message_text);
      expect(screen.getByText(/Đã sao chép/i)).toBeInTheDocument();
    });

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("preserves v2 backward compatibility when message.cards is empty and avoids duplicate rendering when message.cards is present", () => {
    const insight: ProductInsightData = {
      sku: "MI01",
      product_name: "Mì Hảo Hảo tôm chua cay",
      unit: "thùng",
      supplier: "NPP Acecook",
      status: "low",
      status_label: "Có nguy cơ sắp hết hàng",
      horizon_days: 7,
      current_stock: 3,
      incoming_stock: 0,
      days_of_cover: 2,
      forecast_demand: 10,
      recommended_qty: 7,
      estimated_cost_vnd: 966_000,
      unit_cost_vnd: 138_000,
      ref_price_vnd: 165_000,
      unit_profit_vnd: 27_000,
      margin_pct: 16.4,
      total_gross_profit_vnd: 270_000,
      new_purchase_gross_profit_vnd: 189_000,
      sold_from_stock: 3,
      sold_from_buy: 7,
      reasons: [],
    };

    // Legacy v2 shape (only responseType + data, no v3 callbacks)
    const legacyMsg: CopilotChatMessage = {
      id: "v2-msg",
      role: "assistant",
      text: "Chi tiết sản phẩm:",
      responseType: "product_insight",
      data: insight as unknown as Record<string, unknown>,
    };
    const { rerender } = render(<ResponseRenderer message={legacyMsg} onTriggerCta={vi.fn()} />);
    expect(screen.getAllByText("Mì Hảo Hảo tôm chua cay")).toHaveLength(1);

    // Dual-populated v3 message (both cards[] and legacy responseType + data) must render card ONCE
    const dualMsg: CopilotChatMessage = {
      ...legacyMsg,
      id: "v3-dual-msg",
      cards: [{ card_type: "product_insight", data: insight as unknown as Record<string, unknown> }],
    };
    rerender(<ResponseRenderer message={dualMsg} onTriggerCta={vi.fn()} />);
    expect(screen.getAllByText("Mì Hảo Hảo tôm chua cay")).toHaveLength(1);
  });

  it("ActionProposalCard renders trigger_pos_sync, save_store_memory previews and handles cancel button", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn(async () => ({
      proposal_uid: "prop-sync-1",
      action_type: "trigger_pos_sync",
      title: "Đồng bộ dữ liệu KiotViet",
      summary: "Đồng bộ dữ liệu mới nhất",
      status: "cancelled" as const,
      preview: {},
    }));

    const syncProp: ActionProposalData = {
      proposal_uid: "prop-sync-1",
      action_type: "trigger_pos_sync",
      title: "Đồng bộ dữ liệu KiotViet",
      summary: "Đồng bộ dữ liệu mới nhất · Tạp hóa Cô Lan",
      status: "pending",
      preview: {
        provider_label: "KiotViet",
        retailer_name: "taphoacolan",
        branch_name: "Chi nhánh trung tâm",
        sync_scope_label: "Đồng bộ dữ liệu bán hàng & tồn kho mới nhất",
      },
    };
    const memProp: ActionProposalData = {
      proposal_uid: "prop-mem-1",
      action_type: "save_store_memory",
      title: "Lưu quy tắc cửa hàng",
      summary: "Không nhập quá 3 thùng mì/tuần",
      status: "pending",
      preview: {
        category_label: "Quy tắc nhập hàng",
        content: "Không nhập quá 3 thùng mì/tuần",
      },
    };

    const { container } = render(
      <ResponseRenderer
        message={{
          id: "m-sync-mem",
          role: "assistant",
          text: "",
          cards: [
            { card_type: "action_proposal", data: syncProp as unknown as Record<string, unknown> },
            { card_type: "action_proposal", data: memProp as unknown as Record<string, unknown> },
          ],
        }}
        onTriggerCta={vi.fn()}
        onCancelProposal={onCancel}
      />
    );

    expect(screen.getByText("Chi nhánh trung tâm")).toBeInTheDocument();
    expect(screen.getByText("Quy tắc nhập hàng")).toBeInTheDocument();

    const cancelButtons = screen.getAllByRole("button", { name: /^Hủy$/i });
    await user.click(cancelButtons[0]);
    expect(onCancel).toHaveBeenCalledWith("prop-sync-1");
    await waitFor(() => {
      expect(screen.getByText("Đã hủy yêu cầu")).toBeInTheDocument();
    });

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("BudgetSimulationCard with is_hypothetical_shock shows amber shock banner and invokes onApplyDraftHandoff with itemOverrides + disclaimer sourceNote", async () => {
    const user = userEvent.setup();
    const onTriggerCta = vi.fn();
    const onApplyDraftHandoff = vi.fn();

    const shockedSim: BudgetSimulationData = {
      horizon_days: 14,
      budget_vnd: 5_000_000,
      total_cost_vnd: 4_820_000,
      remaining_budget_vnd: 180_000,
      budget_utilization_pct: 96.4,
      item_count: 2,
      fill_rate_pct: 88,
      projected_gross_profit_vnd: 1_150_000,
      new_purchase_gross_profit_vnd: 680_000,
      full_need_vnd: 6_200_000,
      unselected_low_count: 0,
      presets_vnd: [4_000_000, 5_000_000, 7_000_000],
      items: [
        {
          sku: "MI01",
          product_name: "Mì Hảo Hảo",
          unit: "thùng",
          supplier: "NPP Acecook",
          buy_qty: 12,
          purchase_cost_vnd: 1_656_000,
          days_of_cover: 3,
          urgent: true,
        },
      ],
      is_hypothetical_shock: true,
      shock_summary: "Giả định: Giá nhập +5% · Sức mua +20%",
      item_quantities: { MI01: 12, SUA01: 8 },
    };

    const msg: CopilotChatMessage = {
      id: "m-shock",
      role: "assistant",
      text: "Kết quả mô phỏng kịch bản giả định:",
      cards: [
        {
          card_type: "budget_simulation",
          data: shockedSim as unknown as Record<string, unknown>,
        },
      ],
    };

    const { container } = render(
      <ResponseRenderer
        message={msg}
        onTriggerCta={onTriggerCta}
        onApplyDraftHandoff={onApplyDraftHandoff}
      />
    );

    expect(screen.getByText(/Giả định: Giá nhập \+5% · Sức mua \+20%/)).toBeInTheDocument();
    expect(screen.getByText(/giá KiotViet hiện tại/i)).toBeInTheDocument();

    const applyBtn = screen.getByRole("button", { name: /Áp dụng/i });
    await user.click(applyBtn);

    expect(onApplyDraftHandoff).toHaveBeenCalledTimes(1);
    expect(onApplyDraftHandoff).toHaveBeenCalledWith(
      expect.objectContaining({
        budgetVnd: 5_000_000,
        horizonDays: 14,
        itemOverrides: { MI01: 12, SUA01: 8 },
        sourceNote: expect.stringContaining("Giả định: Giá nhập +5% · Sức mua +20%"),
      }),
      "/app/orders"
    );
    expect(onTriggerCta).not.toHaveBeenCalled();
    assertValidHtml5Buttons(container);
  });
});

describe("Task 8: CopilotComposer (@mention autocomplete & streaming stop)", () => {
  it("fetches /api/v1/copilot/mentions?q=mi on @mi, supports keyboard & click selection, and toggles Stop button while streaming", async () => {
    const mentionUrls: string[] = [];
    const mockMentions: MentionItem[] = [
      { kind: "sku", id: "MI01", label: "Mì Hảo Hảo thùng 30 gói", sublabel: "MI01 · NPP Acecook" },
      { kind: "supplier", id: "sup-1", label: "NPP Miền Nam", sublabel: "5 mặt hàng" },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/copilot/mentions") {
        mentionUrls.push(`${parsed.pathname}${parsed.search}`);
        return jsonResponse(mockMentions, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const onSend = vi.fn();
    const onStop = vi.fn();
    const user = userEvent.setup();

    const { container, rerender } = render(
      <CopilotComposer isStreaming={false} onSend={onSend} onStop={onStop} />
    );

    const textarea = screen.getByRole("textbox", { name: /Câu hỏi cho trợ lý RetailPilot AI/i });
    await user.type(textarea, "So sánh @mi");

    await waitFor(
      () => {
        expect(mentionUrls).toContain("/api/v1/copilot/mentions?q=mi");
      },
      { timeout: 1000 }
    );

    const listbox = await screen.findByRole("listbox");
    expect(within(listbox).getByText("Mì Hảo Hảo thùng 30 gói")).toBeInTheDocument();
    expect(within(listbox).getByText("NPP Miền Nam")).toBeInTheDocument();

    // Keyboard ArrowDown -> selects second option (NPP Miền Nam), Enter inserts without submitting
    await user.keyboard("{ArrowDown}{Enter}");
    expect(onSend).not.toHaveBeenCalled();
    expect(textarea).toHaveValue("So sánh @NPP Miền Nam ");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    // Trigger another mention and select via click
    await user.type(textarea, "và @mi");
    const listbox2 = await screen.findByRole("listbox");
    const skuOption = await within(listbox2).findByText("Mì Hảo Hảo thùng 30 gói");
    await user.click(skuOption);
    expect(textarea).toHaveValue("So sánh @NPP Miền Nam và @Mì Hảo Hảo thùng 30 gói ");

    // Escape dismisses mention popup cleanly
    await user.type(textarea, "@mi");
    await screen.findByRole("listbox");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    // Shift+Enter inserts newline without sending
    await user.keyboard("{Shift>}{Enter}{/Shift}");
    expect(onSend).not.toHaveBeenCalled();

    // Clear trailing @mi\n, keep clean prompt, then Enter submits
    await user.clear(textarea);
    await user.type(textarea, "So sánh @NPP Miền Nam và @Mì Hảo Hảo thùng 30 gói");
    await user.keyboard("{Escape}");
    await user.keyboard("{Enter}");
    expect(onSend).toHaveBeenCalledWith("So sánh @NPP Miền Nam và @Mì Hảo Hảo thùng 30 gói");
    expect(textarea).toHaveValue("");

    // Streaming toggles to Stop button calling onStop
    rerender(<CopilotComposer isStreaming={true} onSend={onSend} onStop={onStop} />);
    const stopBtn = screen.getByRole("button", { name: /Dừng/i });
    await user.click(stopBtn);
    expect(onStop).toHaveBeenCalledTimes(1);

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });
});

describe("Task 8: MessageList (Real SSE live tool steps, persisted feedback, edit/resend & regenerate)", () => {
  it("renders real SSE liveToolSteps + streamingText without setTimeout, persists feedback + down note, and triggers editAndResend & regenerateLast", async () => {
    const sse = makeControlledSseResponse();
    const feedbackPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];
    const streamPayloads: Array<Record<string, unknown>> = [];

    const initialSessions: PersistedChatSessionOut[] = [
      {
        id: 50,
        store_id: 10,
        title: "Phiên kiểm kho",
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    const initialMessages: PersistedChatMessageOut[] = [
      {
        id: 401,
        session_id: 50,
        role: "user",
        content: "Món nào sắp hết hàng?",
        created_at: "2026-11-24T08:00:00Z",
      },
      {
        id: 402,
        session_id: 50,
        role: "assistant",
        content: "Hiện có **Mì Hảo Hảo** chỉ còn đủ bán 2 ngày.",
        follow_ups: ["Đề xuất nhập thêm Mì Hảo Hảo?"],
        tool_steps: [{ label: "Đã kiểm tra tồn kho cửa hàng", status: "done" }],
        created_at: "2026-11-24T08:00:04Z",
      },
    ];

    let streamTurn = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse(initialSessions, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/50/messages") {
        return jsonResponse(initialMessages, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/messages/402/feedback" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        feedbackPayloads.push({ url: parsed.pathname, body });
        return jsonResponse(
          { ...initialMessages[1], feedback: body.feedback, feedback_note: body.note ?? null },
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        streamTurn += 1;
        streamPayloads.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        if (streamTurn === 1) {
          return sse.response;
        }
        // Quick completed SSE stream for second regenerate/edit turn
        const quick = makeControlledSseResponse();
        quick.pushText('event: text_delta\ndata: {"delta":"Đã tạo lại câu trả lời mới."}\n\n');
        quick.pushText('event: meta\ndata: {"message_id":410,"mode":"cloud_full"}\n\n');
        quick.pushText('event: done\ndata: {"ok":true}\n\n');
        quick.close();
        return quick.response;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/copilot"]}>
          <NotificationProvider>
            <AuthProvider>
              <WorkspaceProvider>
                <CopilotProvider>
                  <MessageList
                    currentPage="copilot"
                    wideLayout={true}
                    lastSyncFooter="24/11/2026 · 09:00"
                    onTriggerCta={vi.fn()}
                  />
                </CopilotProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </NotificationProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Wait for hydrated persisted messages
    await waitFor(() => {
      expect(screen.getByText("Món nào sắp hết hàng?")).toBeInTheDocument();
      expect(screen.getByText(/chỉ còn đủ bán 2 ngày/)).toBeInTheDocument();
    });

    // 1. Thumbs Up persists immediately
    await user.click(screen.getByRole("button", { name: /Câu trả lời hữu ích/i }));
    await waitFor(() => {
      expect(feedbackPayloads).toContainEqual({
        url: "/api/v1/copilot/messages/402/feedback",
        body: { feedback: "up", note: null },
      });
    });

    // 2. Thumbs Down opens compact note box + persists note
    await user.click(screen.getByRole("button", { name: /Câu trả lời chưa rõ/i }));
    const noteInput = await screen.findByLabelText(/Ghi chú góp ý/i);
    await user.click(screen.getByRole("button", { name: "Thiếu số liệu" }));
    await user.type(noteInput, " về tồn kho");
    await user.click(screen.getByRole("button", { name: /Gửi góp ý/i }));
    await waitFor(() => {
      expect(
        feedbackPayloads.some(
          (p) =>
            p.url === "/api/v1/copilot/messages/402/feedback" &&
            p.body.feedback === "down" &&
            String(p.body.note).includes("Thiếu số liệu")
        )
      ).toBe(true);
    });

    // 3. Edit & Resend on latest user message triggers real SSE stream showing liveToolSteps & streamingText
    await user.click(screen.getByRole("button", { name: /Chỉnh sửa/i }));
    const editArea = screen.getByLabelText(/Chỉnh sửa câu hỏi/i);
    await user.clear(editArea);
    await user.type(editArea, "Kiểm tra tồn kho Mì Hảo Hảo và Sữa tươi");
    await user.click(screen.getByRole("button", { name: /Gửi lại/i }));

    await waitFor(() => {
      expect(streamPayloads).toHaveLength(1);
    });
    expect(streamPayloads[0]).toMatchObject({
      question: "Kiểm tra tồn kho Mì Hảo Hảo và Sữa tươi",
      regenerate_from_message_id: 401,
    });

    // Push real SSE tool_start, tool_done, text_delta (NO setTimeout fake progress!)
    await act(async () => {
      sse.pushText(
        'event: tool_start\ndata: {"tool_id":"t1","tool_name":"compare_skus","label":"Đang đối chiếu tồn kho 2 mặt hàng..."}\n\n'
      );
    });
    await waitFor(() => {
      expect(screen.getByText("Đang đối chiếu tồn kho 2 mặt hàng...")).toBeInTheDocument();
    });

    await act(async () => {
      sse.pushText(
        'event: tool_done\ndata: {"tool_id":"t1","tool_name":"compare_skus","label":"Đã đối chiếu xong 2 mặt hàng","status":"done"}\n\n'
      );
      sse.pushText(
        'event: text_delta\ndata: {"delta":"Đang tổng hợp so sánh trực tiếp..."}\n\n'
      );
    });
    await waitFor(() => {
      expect(screen.getByText("Đã đối chiếu xong 2 mặt hàng")).toBeInTheDocument();
      expect(screen.getByText("Đang tổng hợp so sánh trực tiếp...")).toBeInTheDocument();
    });

    await act(async () => {
      sse.pushText(
        'event: meta\ndata: {"message_id":405,"mode":"cloud_full","follow_ups":["Lập đơn nhập ngay"]}\n\n'
      );
      sse.pushText('event: done\ndata: {"ok":true}\n\n');
      sse.close();
    });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Lập đơn nhập ngay" })).toBeInTheDocument();
    });

    // 4. Regenerate Last on latest assistant message
    await user.click(screen.getByRole("button", { name: /Tạo lại câu trả lời/i }));
    await waitFor(() => {
      expect(streamPayloads).toHaveLength(2);
      expect(screen.getByText("Đã tạo lại câu trả lời mới.")).toBeInTheDocument();
    });
    expect(streamPayloads[1]).toMatchObject({
      question: "Kiểm tra tồn kho Mì Hảo Hảo và Sữa tươi",
      regenerate_from_message_id: 405,
    });

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("renders WelcomeState when conversation is empty and displays live SSE cards & failed tool step during streaming", async () => {
    const sse = makeControlledSseResponse();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        return sse.response;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <NotificationProvider>
            <AuthProvider>
              <WorkspaceProvider>
                <CopilotProvider>
                  <MessageList currentPage="home" onTriggerCta={vi.fn()} />
                </CopilotProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </NotificationProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const starterBtn = await screen.findByRole("button", {
      name: /Tối ưu vốn nhập hàng/i,
    });
    await user.click(starterBtn);

    await act(async () => {
      sse.pushText(
        'event: tool_start\ndata: {"tool_id":"t-fail","tool_name":"lookup_sku","label":"Đang tìm mã hàng..."}\n\n'
      );
      sse.pushText(
        'event: tool_done\ndata: {"tool_id":"t-fail","tool_name":"lookup_sku","label":"Không tìm thấy mã hàng khớp chính xác","status":"failed"}\n\n'
      );
      sse.pushText(
        'event: card\ndata: {"card_type":"clarification","data":{"question":"Bạn muốn chọn nhóm hàng nào?","options":[{"label":"Mì gói","value":"Mì gói"},{"label":"Sữa tươi","value":"Sữa tươi"}]}}\n\n'
      );
    });

    await waitFor(() => {
      expect(screen.getByText("Không tìm thấy mã hàng khớp chính xác")).toBeInTheDocument();
      expect(screen.getByText("Bạn muốn chọn nhóm hàng nào?")).toBeInTheDocument();
    });

    await act(async () => {
      sse.pushText('event: meta\ndata: {"message_id":999,"mode":"cloud_full"}\n\n');
      sse.pushText('event: done\ndata: {"ok":true}\n\n');
      sse.close();
    });

    await waitFor(() => {
      expect(screen.queryByText("RetailPilot AI đang xử lý...")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Bạn muốn chọn nhóm hàng nào?")).toBeInTheDocument();
    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("CopilotComposer closes @mention popover on blur and never flashes or selects stale results on a new @ query", async () => {
    let resolveSuaFetch!: (resp: Response) => void;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/copilot/mentions") {
        const q = parsed.searchParams.get("q") ?? "";
        if (q === "mi") {
          return jsonResponse(
            [{ kind: "sku", id: "MI01", label: "Mì Hảo Hảo thùng 30 gói", sublabel: "MI01 · NPP Acecook" }],
            200
          );
        }
        if (q === "sua") {
          return new Promise<Response>((resolve) => {
            resolveSuaFetch = resolve;
          });
        }
        return jsonResponse([], 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const onSend = vi.fn();
    const user = userEvent.setup();
    render(<CopilotComposer isStreaming={false} onSend={onSend} onStop={vi.fn()} />);

    const textarea = screen.getByRole("textbox", { name: /Câu hỏi cho trợ lý RetailPilot AI/i });
    await user.type(textarea, "@mi");

    const listbox = await screen.findByRole("listbox");
    expect(await within(listbox).findByText("Mì Hảo Hảo thùng 30 gói")).toBeInTheDocument();

    // Blur closes the popover cleanly
    fireEvent.blur(textarea);
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    // Re-focus, open @mi again, wait for results, then switch to @sua (deferred fetch)
    await user.clear(textarea);
    await user.type(textarea, "@mi");
    const listboxAgain = await screen.findByRole("listbox");
    expect(await within(listboxAgain).findByText("Mì Hảo Hảo thùng 30 gói")).toBeInTheDocument();

    await user.clear(textarea);
    await user.type(textarea, "@sua");

    const loadingListbox = await screen.findByRole("listbox");
    // Stale item from prior @mi query MUST NOT flash while @sua is loading
    expect(within(loadingListbox).queryByText("Mì Hảo Hảo thùng 30 gói")).not.toBeInTheDocument();
    expect(within(loadingListbox).getByText("Đang tìm kiếm...")).toBeInTheDocument();

    // Pressing Enter while loading MUST NOT select stale item or submit the form
    await user.keyboard("{Enter}");
    expect(onSend).not.toHaveBeenCalled();
    expect(textarea).toHaveValue("@sua");

    // Wait for debounce to dispatch /mentions?q=sua, then resolve with Sữa tươi Vinamilk
    await waitFor(() => {
      expect(typeof resolveSuaFetch).toBe("function");
    });
    await act(async () => {
      resolveSuaFetch(
        jsonResponse(
          [{ kind: "sku", id: "SUA01", label: "Sữa tươi Vinamilk", sublabel: "SUA01 · NPP Vinamilk" }],
          200
        )
      );
    });

    expect(await within(loadingListbox).findByText("Sữa tươi Vinamilk")).toBeInTheDocument();
    await user.keyboard("{Enter}");
    expect(textarea).toHaveValue("@Sữa tươi Vinamilk ");
    expect(onSend).not.toHaveBeenCalled();
  });

  it("MessageList + CopilotProvider preserves server 409 conflict detail on ActionProposalCard, transitions 422 to failed, displays expires_at & fallback PO safety note, and shows cancel spinner cleanly", async () => {
    const conflictDetail =
      "Giá nhập của Mì Hảo Hảo vừa thay đổi từ 115.000đ lên 122.000đ trên KiotViet.";
    const failureDetail = "Kết nối KiotViet chưa hoàn tất xác thực nên không thể đồng bộ.";

    let resolveCancel!: (resp: Response) => void;
    const futureExpiry = new Date(Date.now() + 25 * 60 * 1000).toISOString();

    const driftPoProposal: ActionProposalData = {
      proposal_uid: "prop-drift-409",
      action_type: "confirm_purchase_order",
      title: "Xác nhận chốt đơn nhập hàng",
      summary: "1 mặt hàng · 1.150.000đ · 7 ngày",
      status: "pending",
      expires_at: futureExpiry,
      // Explicitly omit safety_note to verify default fallback notice for confirm_purchase_order
      preview: {
        total_cost_vnd: 1_150_000,
        items: [
          {
            sku: "MI01",
            product_name: "Mì Hảo Hảo",
            unit: "thùng",
            supplier: "NPP Acecook",
            qty: 10,
            subtotal_vnd: 1_150_000,
          },
        ],
      },
    };
    const failSyncProposal: ActionProposalData = {
      proposal_uid: "prop-sync-422",
      action_type: "trigger_pos_sync",
      title: "Đồng bộ dữ liệu KiotViet",
      summary: "Đồng bộ nhanh",
      status: "pending",
      preview: { provider_label: "KiotViet" },
    };
    const slowCancelProposal: ActionProposalData = {
      proposal_uid: "prop-cancel-slow",
      action_type: "save_store_memory",
      title: "Lưu quy tắc cửa hàng",
      summary: "Không nhập quá 5 thùng",
      status: "pending",
      preview: { category_label: "Quy tắc nhập hàng", content: "Không nhập quá 5 thùng" },
    };

    const sessions: PersistedChatSessionOut[] = [
      {
        id: 60,
        store_id: 10,
        title: "Phiên HITL 409 & 422",
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    const persistedMsgs: PersistedChatMessageOut[] = [
      {
        id: 601,
        session_id: 60,
        role: "assistant",
        content: "Vui lòng xác nhận các đề xuất sau:",
        cards: [
          {
            card_type: "action_proposal",
            data: driftPoProposal as unknown as Record<string, unknown>,
          },
          {
            card_type: "action_proposal",
            data: failSyncProposal as unknown as Record<string, unknown>,
          },
          {
            card_type: "action_proposal",
            data: slowCancelProposal as unknown as Record<string, unknown>,
          },
        ],
        created_at: "2026-11-24T08:01:00Z",
      },
    ];

    const feedbackCalls: Array<Record<string, unknown>> = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse(sessions, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/60/messages") {
        return jsonResponse(persistedMsgs, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (
        parsed.pathname === "/api/v1/copilot/actions/prop-drift-409/confirm" &&
        init?.method === "POST"
      ) {
        return jsonResponse({ detail: conflictDetail, status: "expired" }, 409);
      }
      if (
        parsed.pathname === "/api/v1/copilot/actions/prop-sync-422/confirm" &&
        init?.method === "POST"
      ) {
        return jsonResponse({ detail: failureDetail }, 422);
      }
      if (
        parsed.pathname === "/api/v1/copilot/actions/prop-cancel-slow/cancel" &&
        init?.method === "POST"
      ) {
        return new Promise<Response>((resolve) => {
          resolveCancel = resolve;
        });
      }
      if (parsed.pathname === "/api/v1/copilot/messages/601/feedback" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        feedbackCalls.push(body);
        return jsonResponse(
          { ...persistedMsgs[0], feedback: body.feedback, feedback_note: body.note ?? null },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/copilot"]}>
          <NotificationProvider>
            <AuthProvider>
              <WorkspaceProvider>
                <CopilotProvider>
                  <MessageList currentPage="copilot" onTriggerCta={vi.fn()} />
                </CopilotProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </NotificationProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Wait for hydrated cards
    await waitFor(() => {
      expect(screen.getByText("Xác nhận chốt đơn nhập hàng")).toBeInTheDocument();
    });

    // Verify expires_at label AND default confirm_purchase_order safety note fallback
    expect(screen.getByText(/Hiệu lực đến \d{2}:\d{2}/)).toBeInTheDocument();
    expect(
      screen.getByText("Chỉ chốt lưu đơn trên RetailPilot AI — chưa tự đẩy phiếu nhập sang KiotViet.")
    ).toBeInTheDocument();

    // 1. Confirm proposal 1 -> 409 Conflict -> exact server detail stays rendered inside card + regenerate CTA
    const confirmBtns = screen.getAllByRole("button", { name: /Xác nhận thực hiện/i });
    await user.click(confirmBtns[0]);

    await waitFor(() => {
      // Exact server conflict detail persists inside the ActionProposalCard (even alongside notification toast)
      const matches = screen.getAllByText(conflictDetail);
      expect(matches.length).toBeGreaterThanOrEqual(1);
      expect(screen.getByRole("button", { name: /Tính lại phương án mới/i })).toBeInTheDocument();
    });
    // Also verify the exact conflict detail is inside the card's expired banner specifically
    const regenBtn = screen.getByRole("button", { name: /Tính lại phương án mới/i });
    expect(regenBtn.parentElement?.textContent).toContain(conflictDetail);

    // 2. Confirm proposal 2 -> 422 -> transitions to "Thất bại" with exact failure detail
    const remainingConfirmBtns = screen.getAllByRole("button", { name: /Xác nhận thực hiện/i });
    await user.click(remainingConfirmBtns[0]);

    await waitFor(() => {
      expect(screen.getByText("Thất bại")).toBeInTheDocument();
      expect(screen.getByText(failureDetail)).toBeInTheDocument();
    });

    // 3. Cancel proposal 3 -> Hủy shows spinner while Confirm is disabled WITHOUT showing "Đang xử lý..."
    const finalConfirmBtn = screen.getByRole("button", { name: /Xác nhận thực hiện/i });
    const finalCancelBtn = screen.getByRole("button", { name: /^Hủy$/i });
    fireEvent.click(finalCancelBtn);

    expect(finalConfirmBtn).toBeDisabled();
    expect(finalCancelBtn).toBeDisabled();
    expect(finalConfirmBtn).toHaveTextContent("Xác nhận thực hiện");
    expect(finalConfirmBtn).not.toHaveTextContent("Đang xử lý...");
    expect(finalCancelBtn.querySelector("svg.animate-spin")).not.toBeNull();

    // Resolve cancel with 409 -> transitions cleanly to expired with server detail
    await act(async () => {
      resolveCancel(jsonResponse({ detail: "Đề xuất đã hết hiệu lực trước khi hủy." }, 409));
    });
    await waitFor(() => {
      expect(screen.getByText("Đề xuất đã hết hiệu lực trước khi hủy.")).toBeInTheDocument();
    });

    // 4. Downvote note Enter submits + second click on 👎 toggles back to null
    const downBtn = screen.getByRole("button", { name: /Câu trả lời chưa rõ/i });
    await user.click(downBtn);
    const noteInput = await screen.findByLabelText(/Ghi chú góp ý/i);
    await user.type(noteInput, "Cần rõ hơn{Enter}");

    await waitFor(() => {
      expect(feedbackCalls).toContainEqual({ feedback: "down", note: "Cần rõ hơn" });
    });
    expect(screen.queryByLabelText(/Ghi chú góp ý/i)).not.toBeInTheDocument();

    // Clicking 👎 again while already "down" toggles back to null
    await user.click(downBtn);
    await waitFor(() => {
      expect(feedbackCalls).toContainEqual({ feedback: null, note: null });
    });

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("deduplicates identical ClarificationCard question text and hides KiotViet footer on casual chat while showing it on store-data replies", async () => {
    // 1. ClarificationCard dedupe: when message.text equals card.data.question, only render once
    const duplicateQuestion = "Bạn muốn kiểm tra chi nhánh nào?";
    const { unmount } = render(
      <ResponseRenderer
        message={{
          id: "m-clarify-dedupe",
          role: "assistant",
          text: duplicateQuestion,
          cards: [
            {
              card_type: "clarification",
              data: {
                question: duplicateQuestion,
                options: [{ label: "Chi nhánh Trung tâm", value: "Chi nhánh Trung tâm" }],
              },
            },
          ],
        }}
        onTriggerCta={vi.fn()}
      />
    );
    expect(screen.getAllByText(duplicateQuestion)).toHaveLength(1);
    unmount();

    // 2. MessageList footer: casual chat hides KiotViet source; data-backed turn shows it
    const sessions: PersistedChatSessionOut[] = [
      {
        id: 70,
        store_id: 10,
        title: "Chào hỏi & tồn kho",
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:02:00Z",
      },
    ];
    const persistedMsgs: PersistedChatMessageOut[] = [
      {
        id: 701,
        session_id: 70,
        role: "assistant",
        content: "Bạn tên là Nguyễn Nguyên, chủ cửa hàng Tạp Hóa cô Ba.",
        intent: "user_profile",
        context: { source_kind: "user_profile" },
        cards: [],
        tools_used: [],
        tool_steps: [],
        mode: "cloud_full",
        used_cloud_llm: true,
        created_at: "2026-11-24T08:01:00Z",
      },
      {
        id: 702,
        session_id: 70,
        role: "assistant",
        content: "Cửa hàng hiện có 2 mặt hàng sắp hết.",
        cards: [],
        tools_used: ["query_products"],
        tool_steps: [{ label: "Lọc & xếp hạng mặt hàng", status: "done" }],
        mode: "cloud_full",
        used_cloud_llm: true,
        created_at: "2026-11-24T08:02:00Z",
      },
    ];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const rawUrl = typeof input === "string" ? input : input.toString();
        const parsed = new URL(rawUrl, "http://localhost");
        if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_OWNER_ME, 200);
        if (parsed.pathname === "/api/v1/copilot/sessions") return jsonResponse(sessions, 200);
        if (parsed.pathname === "/api/v1/copilot/sessions/70/messages") return jsonResponse(persistedMsgs, 200);
        if (parsed.pathname === "/api/v1/copilot/memories") return jsonResponse([], 200);
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/copilot"]}>
          <NotificationProvider>
            <AuthProvider>
              <WorkspaceProvider>
                <CopilotProvider>
                  <MessageList currentPage="copilot" onTriggerCta={vi.fn()} />
                </CopilotProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </NotificationProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const profileText = await screen.findByText(/Bạn tên là Nguyễn Nguyên/);
    const dataText = await screen.findByText(/Cửa hàng hiện có 2 mặt hàng sắp hết/);

    const profileArticle = profileText.closest("article");
    const dataArticle = dataText.closest("article");
    expect(profileArticle).not.toBeNull();
    expect(dataArticle).not.toBeNull();

    expect(within(profileArticle!).queryByText(/Nguồn: Dữ liệu KiotViet/)).not.toBeInTheDocument();
    expect(
      within(profileArticle!).getByText(/Nguồn: Thông tin tài khoản của bạn\./)
    ).toBeInTheDocument();
    expect(within(dataArticle!).getByText(/Nguồn: Dữ liệu KiotViet\./)).toBeInTheDocument();
  });
});

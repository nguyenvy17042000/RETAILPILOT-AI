import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import { NoDatasetCard } from "../components/NoDatasetCard";
import type {
  AuthMeResponse,
  DatasetUploadActionOut,
  HeaderInspectOut,
  ImportPreviewOut,
} from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { ConnectKiotVietPage } from "../pages/ConnectKiotVietPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeMe(overrides?: {
  role?: string;
  pos_source?: string;
  active_upload_id?: number | null;
  is_demo_mode?: boolean;
  pos_connected?: boolean;
}): AuthMeResponse {
  return {
    user: {
      id: 1,
      identifier: "chutiem@example.com",
      full_name: "Nguyễn Thị Lan",
      role: overrides?.role ?? "owner",
      created_at: "2026-11-20T08:00:00Z",
    },
    store: {
      id: 10,
      owner_id: 1,
      name: "Tạp hóa Cô Lan",
      business_type: "grocery",
      pos_source: overrides?.pos_source ?? "kiotviet",
      default_budget_vnd: 6000000,
      default_horizon_days: 7,
      column_mappings_json: {},
      ai_cloud_enabled: false,
      ai_mask_cost: true,
      active_upload_id:
        overrides?.active_upload_id !== undefined ? overrides.active_upload_id : null,
      is_demo_mode: overrides?.is_demo_mode ?? false,
      created_at: "2026-11-20T08:00:00Z",
      pos_sync_summary: {
        connected: overrides?.pos_connected ?? false,
        retailer_name: overrides?.pos_connected ? "taphoacolan" : "",
        branch_name: overrides?.pos_connected ? "Chi nhánh trung tâm" : "",
        last_synced_at: null,
        last_sync_status: null,
      },
    },
    subscription: {
      id: 5,
      store_id: 10,
      plan_code: "trial",
      status: "pending_activation",
      trial_ends_at: "2026-12-04T08:00:00Z",
      current_period_end: null,
      upgrade_request_note: null,
      upgrade_requested_at: null,
      updated_at: "2026-11-20T08:00:00Z",
      days_remaining: 14,
    },
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Mức 1: Non-KiotViet Excel/CSV Upload, Sample Templates & Preview", () => {
  it("ConnectKiotVietPage?tab=upload renders 3-step wizard, 3 sample templates, ZIP bundle, column mapping, preview & commit", async () => {
    let meState = makeMe({ active_upload_id: null, is_demo_mode: false });
    const downloadedUrls: string[] = [];
    let previewFormData: FormData | null = null;
    const commitPayloads: Array<{ body: Record<string, unknown>; idempotencyKey: string | null }> = [];

    const salesInspectUnknown: HeaderInspectOut = {
      filename: "custom_sales.xlsx",
      kind: "sales",
      pos_source: "excel",
      columns: ["col_ngay", "Số hóa đơn", "Mã sản phẩm", "Tên sản phẩm", "ĐVT", "Số lượng", "Thành tiền"],
      detected_mapping: {
        "Ngày bán": null,
        "Mã hóa đơn": "Số hóa đơn",
        "Mã hàng": "Mã sản phẩm",
        "Tên hàng": "Tên sản phẩm",
        "ĐVT": "ĐVT",
        "Số lượng": "Số lượng",
        "Thành tiền": "Thành tiền",
      },
      missing_fields: ["Ngày bán"],
      required_field_labels: {
        "Ngày bán": "Ngày bán",
        "Mã hóa đơn": "Mã hóa đơn",
        "Mã hàng": "Mã hàng",
        "Tên hàng": "Tên hàng",
        "ĐVT": "Đơn vị tính",
        "Số lượng": "Số lượng bán",
        "Thành tiền": "Thành tiền",
      },
      needs_mapping: true,
    };

    const stockInspectOk: HeaderInspectOut = {
      filename: "stock.xlsx",
      kind: "stock",
      pos_source: "excel",
      columns: ["Mã hàng", "Tên hàng", "Tồn kho hiện tại", "ĐVT"],
      detected_mapping: {
        "Mã hàng": "Mã hàng",
        "ĐVT": "ĐVT",
        "Có thể bán": "Tồn kho hiện tại",
      },
      missing_fields: [],
      required_field_labels: {
        "Mã hàng": "Mã hàng",
        "ĐVT": "Đơn vị tính",
        "Có thể bán": "Tồn kho có thể bán",
      },
      needs_mapping: false,
    };

    const previewResp: ImportPreviewOut = {
      preview_id: "preview-901",
      status: "staged",
      base_upload_id: null,
      base_dataset_version: 1,
      bundle_sha256: "sha256-bundle-901",
      pos_source: "excel",
      import_mode: "merge_history",
      update_scope: "all",
      branch: "Cửa hàng chính",
      stock_date: "2026-11-26",
      sales_coverage_start: null,
      sales_coverage_end: null,
      coverage_status: "observed_span_complete",
      readiness_status: "short_history",
      readiness_label: "Ước tính ngắn ngày",
      observed_sales_days: 18,
      complete_months_count: 0,
      ready_skus_count: 6,
      bundle_status: "ready",
      can_commit: true,
      has_terms_file: false,
      inventory_confirmed: true,
      purchase_terms_confirmed: false,
      short_history_fallback: true,
      filenames_json: { sales: "custom_sales.xlsx", stock: "stock.xlsx" },
      import_summary_json: {
        new_invoice_count: 24,
        new_row_count: 42,
        duplicate_unchanged_rows: 0,
      },
      blocking_conflicts: [],
      warnings: [],
      reconciliation_issues_count: 0,
      reconciliation_issues_sample: [],
      will_pause_kiotviet_auto_sync: false,
      will_cleanup_demo_data: false,
      created_at: "2026-11-26T10:00:00Z",
      expires_at: "2026-11-27T10:00:00Z",
    };

    const uploadActionResp: DatasetUploadActionOut = {
      id: 301,
      store_id: 10,
      pos_source: "excel",
      is_demo: false,
      status: "ready",
      data_sha256: "abc123",
      filenames_json: { sales: "custom_sales.xlsx", stock: "stock.xlsx" },
      has_terms_file: false,
      inventory_confirmed: true,
      purchase_terms_confirmed: false,
      reconciliation_issues_json: [],
      warnings_json: [],
      branch: "Cửa hàng chính",
      stock_date: "2026-11-26",
      created_at: "2026-11-26T10:00:00Z",
      active_upload_id: 301,
      is_demo_mode: false,
      ready_skus_count: 6,
      short_history_fallback: true,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");

      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(meState, 200);
      }
      if (parsed.pathname.startsWith("/api/v1/datasets/templates")) {
        downloadedUrls.push(parsed.pathname);
        return new Response(new Uint8Array([80, 75, 3, 4]), {
          status: 200,
          headers: {
            "Content-Type": "application/octet-stream",
            "Content-Disposition": 'attachment; filename="sample.xlsx"',
          },
        });
      }
      if (parsed.pathname === "/api/v1/datasets/inspect-headers" && init?.method === "POST") {
        const fd = init.body as FormData;
        const kind = String(fd.get("kind"));
        return jsonResponse(kind === "stock" ? stockInspectOk : salesInspectUnknown, 200);
      }
      if (parsed.pathname === "/api/v1/datasets/preview" && init?.method === "POST") {
        previewFormData = init.body as FormData;
        return jsonResponse(previewResp, 200);
      }
      if (parsed.pathname === "/api/v1/datasets/preview/preview-901/commit" && init?.method === "POST") {
        const headers = new Headers(init.headers);
        commitPayloads.push({
          body: JSON.parse(String(init.body || "{}")) as Record<string, unknown>,
          idempotencyKey: headers.get("Idempotency-Key"),
        });
        meState = makeMe({ active_upload_id: 301, pos_source: "excel", is_demo_mode: false });
        meState.subscription = { ...meState.subscription!, status: "trialing" };
        return jsonResponse(uploadActionResp, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/connect?tab=upload"]}>
          <AuthProvider>
            <NotificationProvider>
              <Routes>
                <Route path="/app/connect" element={<ConnectKiotVietPage />} />
                <Route path="/app" element={<div>Trang chủ</div>} />
              </Routes>
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /Thêm dữ liệu cửa hàng/i })
      ).toBeInTheDocument();
    });

    const user = userEvent.setup();
    expect(screen.getByRole("heading", { name: /Bạn lấy dữ liệu từ đâu\?/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Tiếp tục/i }));

    // Template download buttons & bundle ZIP button rendered in Step 2
    expect(screen.getByRole("button", { name: /Tải trọn bộ 3 file mẫu/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tải mẫu Lịch sử bán hàng/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tải mẫu Tồn kho hiện tại/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tải mẫu Giá nhập & Nhà cung cấp/i })).toBeInTheDocument();

    // Sales preview table visible by default, switchable to Stock & Terms
    expect(screen.getByRole("columnheader", { name: /Ngày giao dịch/i })).toBeInTheDocument();
    expect(screen.getByText("HH001")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Xem cột mẫu Tồn kho hiện tại/i }));
    expect(screen.getByRole("columnheader", { name: /Tồn kho hiện tại/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Xem cột mẫu Giá nhập & Nhà cung cấp/i }));
    expect(screen.getByRole("columnheader", { name: /SL đặt tối thiểu/i })).toBeInTheDocument();

    // Test bundle download triggers fetch
    await user.click(screen.getByRole("button", { name: /Tải trọn bộ 3 file mẫu/i }));
    await waitFor(() => {
      expect(downloadedUrls).toContain("/api/v1/datasets/templates-bundle");
    });

    // Upload files & trigger inspect + column mapping + preview + commit
    const salesInput = document.querySelector('input[id$="-file-sales"]') as HTMLInputElement;
    const stockInput = document.querySelector('input[id$="-file-stock"]') as HTMLInputElement;
    expect(salesInput).not.toBeNull();
    expect(stockInput).not.toBeNull();

    const salesFile = new File(["dummy sales"], "custom_sales.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    const stockFile = new File(["dummy stock"], "stock.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });

    await user.upload(salesInput, salesFile);
    await user.upload(stockInput, stockFile);

    await waitFor(() => {
      expect(screen.getByText(/Cần ghép thêm 1 cột bắt buộc/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Đã khớp đủ cột chuẩn/i)).toBeInTheDocument();

    const previewBtn = screen.getByRole("button", { name: /Kiểm tra dữ liệu/i });
    expect(previewBtn).toBeDisabled();

    // Map missing "Ngày bán" to "col_ngay"
    const ngayBanSelect = document.querySelector(
      'select[id$="-map-sales-Ngày bán"]'
    ) as HTMLSelectElement;
    expect(ngayBanSelect).not.toBeNull();
    await user.selectOptions(ngayBanSelect, "col_ngay");

    await waitFor(() => {
      expect(previewBtn).toBeEnabled();
    });

    await user.click(previewBtn);

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /Kiểm tra dữ liệu trước khi cập nhật/i })
      ).toBeInTheDocument();
    });
    expect(previewFormData).not.toBeNull();

    await user.click(screen.getByRole("button", { name: /Xác nhận cập nhật/i }));

    await waitFor(() => {
      expect(screen.getByText(/mặt hàng sẵn sàng/i)).toBeInTheDocument();
    });
    expect(commitPayloads).toHaveLength(1);
    expect(commitPayloads[0].idempotencyKey).toBeTruthy();
    expect(screen.getByRole("link", { name: /Xem kết quả phân tích/i })).toHaveAttribute("href", "/app");
  });

  it("NoDatasetCard shows Excel/CSV upload CTA alongside KiotViet connect and demo CTA", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse(makeMe({ active_upload_id: null, is_demo_mode: false }), 200))
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AuthProvider>
            <NotificationProvider>
              <NoDatasetCard
                title="Kết nối KiotViet để bắt đầu nhận gợi ý nhập hàng"
                description="Mô tả test"
              />
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("link", { name: /^Kết nối KiotViet$/i })).toBeInTheDocument();
    });
    const excelLink = screen.getByRole("link", { name: /Tải dữ liệu bán hàng/i });
    expect(excelLink).toHaveAttribute("href", "/app/connect?tab=upload");
  });

  it("AppShell displays Excel/CSV update pill when manual upload is active without live KiotViet API", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/v1/auth/me")) {
          return jsonResponse(
            makeMe({
              active_upload_id: 405,
              pos_source: "sapo",
              is_demo_mode: false,
              pos_connected: false,
            }),
            200
          );
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route index element={<div>Nội dung Sapo Excel</div>} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Nội dung Sapo Excel")).toBeInTheDocument();
    });
    const updateLink = screen.getByRole("link", { name: /Sapo \(Excel\/CSV\) · Cập nhật/i });
    expect(updateLink).toHaveAttribute("href", "/app/connect?tab=upload");
    expect(screen.queryByRole("link", { name: /Thêm dữ liệu →/i })).not.toBeInTheDocument();
  });
});

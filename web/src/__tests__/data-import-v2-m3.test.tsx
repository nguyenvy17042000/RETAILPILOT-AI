import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import { DataSourceCard } from "../components/DataSourceCard";
import { DatasetVersionHistoryCard } from "../components/DatasetVersionHistoryCard";
import { ImportReviewStep } from "../components/ImportReviewStep";
import { NoDatasetCard } from "../components/NoDatasetCard";
import type {
  AuthMeResponse,
  DatasetHistoryItemOut,
  DatasetRollbackOut,
  DatasetUploadActionOut,
  ForecastOut,
  HeaderInspectOut,
  ImportPreviewOut,
} from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { ConnectKiotVietPage } from "../pages/ConnectKiotVietPage";
import { HomePage, type DashboardSummaryOut } from "../pages/HomePage";

const BANNED_TECHNICAL_JARGON = [
  "OR-Tools",
  "MIP",
  "Safe Greedy",
  "walk-forward",
  "WAPE",
  "MAPE",
  "P90",
  "FIFO",
  "PurchaseContext",
  "LightGBM",
];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function binaryResponse(filename = "report.xlsx"): Response {
  return new Response(new Uint8Array([80, 75, 3, 4]), {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Disposition": `attachment; filename="${filename}"`,
    },
  });
}

function isoDateDaysAgoVn(daysAgo: number): string {
  const vnNow = new Date(Date.now() + 7 * 60 * 60 * 1000 - daysAgo * 86_400_000);
  const yyyy = vnNow.getUTCFullYear();
  const mm = String(vnNow.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(vnNow.getUTCDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}`;
}

function makeMe(overrides?: {
  role?: string;
  pos_source?: string;
  active_upload_id?: number | null;
  dataset_version?: number;
  is_demo_mode?: boolean;
  pos_connected?: boolean;
  active_dataset_summary?: NonNullable<AuthMeResponse["store"]>["active_dataset_summary"];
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
      dataset_version: overrides?.dataset_version ?? 1,
      is_demo_mode: overrides?.is_demo_mode ?? false,
      created_at: "2026-11-20T08:00:00Z",
      pos_sync_summary: {
        connected: overrides?.pos_connected ?? false,
        retailer_name: overrides?.pos_connected ? "taphoacolan" : "",
        branch_name: overrides?.pos_connected ? "Chi nhánh trung tâm" : "",
        last_synced_at: overrides?.pos_connected ? new Date().toISOString() : null,
        last_sync_status: overrides?.pos_connected ? "success" : null,
      },
      active_dataset_summary:
        overrides?.active_dataset_summary !== undefined ? overrides.active_dataset_summary : null,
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
      days_remaining: 14,
    },
  };
}

function makePreview(overrides?: Partial<ImportPreviewOut>): ImportPreviewOut {
  return {
    preview_id: "prev-555",
    status: "staged",
    base_upload_id: 200,
    base_dataset_version: 2,
    bundle_sha256: "sha-prev-555",
    pos_source: "sapo",
    import_mode: "merge_history",
    update_scope: "all",
    branch: "Chi nhánh Q1",
    stock_date: isoDateDaysAgoVn(0),
    sales_coverage_start: null,
    sales_coverage_end: null,
    coverage_status: "verified_complete",
    readiness_status: "statistical_baseline",
    readiness_label: "Dự báo theo trung bình các tháng gần đây",
    observed_sales_days: 45,
    complete_months_count: 2,
    ready_skus_count: 45,
    bundle_status: "ready",
    can_commit: true,
    has_terms_file: false,
    inventory_confirmed: true,
    purchase_terms_confirmed: false,
    short_history_fallback: false,
    filenames_json: { sales: "sapo_sales.xlsx", stock: "sapo_stock.xlsx" },
    import_summary_json: {
      new_invoice_count: 128,
      new_row_count: 260,
      duplicate_unchanged_rows: 12,
    },
    blocking_conflicts: [],
    warnings: [],
    reconciliation_issues_count: 2,
    reconciliation_issues_sample: [
      { "Mã hàng": "SP009", "Cần xử lý": "Thiếu giá nhập gần nhất" },
    ],
    will_pause_kiotviet_auto_sync: true,
    will_cleanup_demo_data: false,
    created_at: "2026-11-27T08:00:00Z",
    expires_at: "2026-11-28T08:00:00Z",
    ...overrides,
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Milestone 3: Data Import V2 UX, Wizard, Freshness & Version Rollback", () => {
  it("renders neutral NoDatasetCard with equal KiotViet & Excel paths, triggers demo mode, and renders neutral AppShell pill states", async () => {
    let demoCalled = false;
    let meState = makeMe({ active_upload_id: null, is_demo_mode: false });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const pathname = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost"
        ).pathname;
        if (pathname === "/api/v1/auth/me") {
          return jsonResponse(meState, 200);
        }
        if (pathname === "/api/v1/datasets/demo" && init?.method === "POST") {
          demoCalled = true;
          meState = makeMe({ active_upload_id: 1, is_demo_mode: true });
          return jsonResponse({ ok: true }, 200);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    const qc1 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = render(
      <QueryClientProvider client={qc1}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <NotificationProvider>
              <WorkspaceProvider>
                <Routes>
                  <Route path="/app" element={<AppShell />}>
                    <Route index element={<NoDatasetCard />} />
                  </Route>
                </Routes>
              </WorkspaceProvider>
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "Chào mừng bạn đến với RetailPilot AI" })
      ).toBeInTheDocument();
    });
    expect(
      screen.getByText("Bạn đang quản lý bán hàng bằng cách nào?")
    ).toBeInTheDocument();
    expect(screen.getByText("Tôi sử dụng KiotViet")).toBeInTheDocument();
    expect(screen.getByText("Tôi dùng phần mềm khác hoặc Excel")).toBeInTheDocument();

    const kiotvietLink = screen.getByRole("link", { name: /^Kết nối KiotViet$/i });
    const excelLink = screen.getByRole("link", { name: /Tải dữ liệu bán hàng/i });
    expect(kiotvietLink).toHaveAttribute("href", "/app/connect");
    expect(excelLink).toHaveAttribute("href", "/app/connect?tab=upload");

    // Empty store top-bar pill uses neutral copy
    const shellAddDataLink = screen.getByRole("link", { name: /Thêm dữ liệu →/i });
    expect(shellAddDataLink).toHaveAttribute("href", "/app/connect");

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Dùng thử →/i }));
    await waitFor(() => {
      expect(demoCalled).toBe(true);
    });
    unmount();

    // Render AppShell with stale Sapo upload
    const staleDate = isoDateDaysAgoVn(6);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const pathname = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost"
        ).pathname;
        if (pathname === "/api/v1/auth/me") {
          return jsonResponse(
            makeMe({
              active_upload_id: 405,
              pos_source: "sapo",
              is_demo_mode: false,
              pos_connected: false,
              active_dataset_summary: {
                upload_id: 405,
                pos_source: "sapo",
                import_mode: "merge_history",
                update_scope: "all",
                branch: "Chi nhánh Q1",
                stock_date: staleDate,
                sales_coverage_start: null,
                sales_coverage_end: null,
                coverage_status: "observed_span_complete",
                readiness_status: "short_history",
                created_at: new Date(Date.now() - 6 * 86_400_000).toISOString(),
              },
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
                  <Route index element={<div>Trang Sapo</div>} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Trang Sapo")).toBeInTheDocument();
    });
    const stalePill = screen.getByRole("link", { name: /Sapo \(Excel\/CSV\) · Cập nhật/i });
    expect(stalePill).toHaveAttribute("href", "/app/connect?tab=upload");
    expect(stalePill.querySelector(".bg-\\[\\#B45309\\]")).not.toBeNull();
  });

  it("completes 3-step Import Wizard with source switch guard, partial scope options, preview, report download & idempotent commit", async () => {
    const meWithKiotViet = makeMe({
      active_upload_id: 200,
      dataset_version: 2,
      pos_source: "kiotviet",
      pos_connected: true,
      is_demo_mode: false,
      active_dataset_summary: {
        upload_id: 200,
        pos_source: "kiotviet",
        import_mode: "merge_history",
        update_scope: "all",
        branch: "Chi nhánh trung tâm",
        stock_date: isoDateDaysAgoVn(1),
        sales_coverage_start: null,
        sales_coverage_end: null,
        coverage_status: "verified_complete",
        readiness_status: "full_model",
        created_at: new Date().toISOString(),
      },
    });
    let currentMe = meWithKiotViet;
    let legacyUploadCalled = false;
    const previewForms: FormData[] = [];
    const downloadedReports: string[] = [];
    const commitCalls: Array<{
      body: Record<string, unknown>;
      idempotencyKey: string | null;
    }> = [];

    if (!URL.createObjectURL) {
      Object.defineProperty(URL, "createObjectURL", {
        writable: true,
        value: vi.fn(() => "blob:mock-report"),
      });
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-report");
    }
    if (!URL.revokeObjectURL) {
      Object.defineProperty(URL, "revokeObjectURL", {
        writable: true,
        value: vi.fn(),
      });
    } else {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    }

    const salesInspect: HeaderInspectOut = {
      filename: "sapo_sales.xlsx",
      kind: "sales",
      pos_source: "sapo",
      columns: ["Ngày bán", "Mã hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền"],
      detected_mapping: {
        "Ngày bán": "Ngày bán",
        "Mã hóa đơn": "Mã hóa đơn",
        "Mã hàng": "Mã hàng",
        "Tên hàng": "Tên hàng",
        ĐVT: "ĐVT",
        "Số lượng": "Số lượng",
        "Thành tiền": "Thành tiền",
      },
      missing_fields: [],
      required_field_labels: {
        "Ngày bán": "Ngày bán",
        "Mã hóa đơn": "Mã hóa đơn",
        "Mã hàng": "Mã hàng",
        "Tên hàng": "Tên hàng",
        ĐVT: "Đơn vị tính",
        "Số lượng": "Số lượng bán",
        "Thành tiền": "Thành tiền",
      },
      needs_mapping: false,
    };

    const stockInspect: HeaderInspectOut = {
      filename: "sapo_stock.xlsx",
      kind: "stock",
      pos_source: "sapo",
      columns: ["Mã hàng", "Tên hàng", "Có thể bán", "ĐVT"],
      detected_mapping: {
        "Mã hàng": "Mã hàng",
        ĐVT: "ĐVT",
        "Có thể bán": "Có thể bán",
      },
      missing_fields: [],
      required_field_labels: {
        "Mã hàng": "Mã hàng",
        ĐVT: "Đơn vị tính",
        "Có thể bán": "Tồn kho có thể bán",
      },
      needs_mapping: false,
    };

    const commitActionResp: DatasetUploadActionOut = {
      id: 405,
      store_id: 10,
      pos_source: "sapo",
      is_demo: false,
      status: "ready",
      data_sha256: "sha-405",
      filenames_json: { sales: "sapo_sales.xlsx", stock: "sapo_stock.xlsx" },
      has_terms_file: false,
      inventory_confirmed: true,
      purchase_terms_confirmed: false,
      reconciliation_issues_json: [],
      warnings_json: [],
      branch: "Chi nhánh Q1",
      stock_date: isoDateDaysAgoVn(0),
      created_at: new Date().toISOString(),
      active_upload_id: 405,
      dataset_version: 3,
      pos_auto_sync_paused: true,
      is_demo_mode: false,
      ready_skus_count: 45,
      short_history_fallback: false,
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const pathname = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost"
        ).pathname;

        if (pathname === "/api/v1/auth/me") {
          return jsonResponse(currentMe, 200);
        }
        if (pathname === "/api/v1/pos-sync/config") {
          return jsonResponse(
            {
              connected: true,
              retailer_name: "taphoacolan",
              branch_name: "Chi nhánh trung tâm",
              auto_sync_enabled: true,
            },
            200
          );
        }
        if (pathname === "/api/v1/datasets/inspect-headers" && init?.method === "POST") {
          const fd = init.body as FormData;
          return jsonResponse(
            String(fd.get("kind")) === "stock" ? stockInspect : salesInspect,
            200
          );
        }
        if (pathname === "/api/v1/datasets/upload") {
          legacyUploadCalled = true;
          return jsonResponse({ detail: "Legacy upload should not be called" }, 500);
        }
        if (pathname === "/api/v1/datasets/preview" && init?.method === "POST") {
          previewForms.push(init.body as FormData);
          return jsonResponse(makePreview(), 200);
        }
        if (pathname === "/api/v1/datasets/preview/prev-555/report") {
          downloadedReports.push(pathname);
          return binaryResponse("bao_cao_kiem_tra.xlsx");
        }
        if (pathname === "/api/v1/datasets/preview/prev-555/commit" && init?.method === "POST") {
          const headers = new Headers(init.headers);
          commitCalls.push({
            body: JSON.parse(String(init.body || "{}")) as Record<string, unknown>,
            idempotencyKey: headers.get("Idempotency-Key"),
          });
          currentMe = makeMe({
            active_upload_id: 405,
            dataset_version: 3,
            pos_source: "sapo",
            pos_connected: false,
          });
          return jsonResponse(commitActionResp, 200);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/connect?tab=upload"]}>
          <AuthProvider>
            <NotificationProvider>
              <Routes>
                <Route path="/app/connect" element={<ConnectKiotVietPage />} />
                <Route path="/app" element={<div>Tổng quan</div>} />
                <Route path="/app/orders" element={<div>Nhập hàng</div>} />
              </Routes>
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Bạn lấy dữ liệu từ đâu?" })).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: "Sapo" }));

    // Switching from active KiotViet to Sapo requires explicit confirmation
    const nextBtn = screen.getByRole("button", { name: /Tiếp tục/i });
    expect(nextBtn).toBeDisabled();

    // Verify partial update scope options toggle importMode visibility
    expect(screen.getByRole("button", { name: /Chỉ thêm hóa đơn mới/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Chỉ cập nhật điều kiện nhập/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Chỉ cập nhật tồn kho hôm nay/i }));
    expect(screen.queryByText("Xử lý lịch sử hóa đơn cũ")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Trọn bộ \(Hóa đơn \+ Tồn kho\)/i }));
    expect(screen.getByText("Xử lý lịch sử hóa đơn cũ")).toBeInTheDocument();

    const confirmSwitchCheckbox = screen.getByRole("checkbox", {
      name: /Tôi xác nhận chuyển nguồn dữ liệu cửa hàng sang/i,
    });
    await user.click(confirmSwitchCheckbox);
    expect(nextBtn).toBeEnabled();
    await user.click(nextBtn);

    // Step 2: Upload files -> inspect -> preview
    const salesInput = document.querySelector('input[id$="-file-sales"]') as HTMLInputElement;
    const stockInput = document.querySelector('input[id$="-file-stock"]') as HTMLInputElement;
    await user.upload(salesInput, new File(["s"], "sapo_sales.xlsx"));
    await user.upload(stockInput, new File(["k"], "sapo_stock.xlsx"));

    const previewBtn = await screen.findByRole("button", { name: /Kiểm tra dữ liệu/i });
    await waitFor(() => {
      expect(previewBtn).toBeEnabled();
    });
    await user.click(previewBtn);

    // Step 3: ImportReviewStep assertions
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "Kiểm tra dữ liệu trước khi cập nhật" })
      ).toBeInTheDocument();
    });
    expect(legacyUploadCalled).toBe(false);
    expect(previewForms).toHaveLength(1);
    expect(previewForms[0].get("pos_source")).toBe("sapo");
    expect(previewForms[0].get("confirm_source_switch")).toBe("true");
    expect(previewForms[0].get("update_scope")).toBe("all");
    expect(previewForms[0].get("import_mode")).toBe("merge_history");

    expect(screen.getByText("128")).toBeInTheDocument();
    expect(screen.getByText("45 ngày")).toBeInTheDocument();
    expect(
      screen.getAllByText("Dự báo theo trung bình các tháng gần đây").length
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("12 dòng dữ liệu đã được nhập trước đó")).toBeInTheDocument();
    expect(screen.getByText("Sẽ tạm dừng đồng bộ tự động KiotViet")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Tải báo cáo kiểm tra/i }));
    await waitFor(() => {
      expect(downloadedReports).toEqual(["/api/v1/datasets/preview/prev-555/report"]);
    });

    await user.click(screen.getByRole("button", { name: /Xác nhận cập nhật/i }));
    await waitFor(() => {
      expect(
        screen.getByRole("region", { name: "Cập nhật dữ liệu thành công" })
      ).toBeInTheDocument();
    });
    const completedRegion = screen.getByRole("region", { name: "Cập nhật dữ liệu thành công" });
    expect(within(completedRegion).getByText("45")).toBeInTheDocument();
    expect(within(completedRegion).getByText(/mặt hàng sẵn sàng/i)).toBeInTheDocument();

    expect(commitCalls).toHaveLength(1);
    expect(commitCalls[0].idempotencyKey).toBeTruthy();
    expect(commitCalls[0].body.expected_dataset_version).toBe(2);
    expect(commitCalls[0].body.expected_bundle_sha256).toBe("sha-prev-555");
    expect(
      screen.getByText(/Đồng bộ tự động KiotViet đã được tạm dừng/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Xem kết quả phân tích/i })).toHaveAttribute(
      "href",
      "/app"
    );
    expect(screen.getByRole("link", { name: /Lập đơn nhập hàng/i })).toHaveAttribute(
      "href",
      "/app/orders"
    );
  });

  it("handles 409 Conflict and 410 Gone recovery cleanly in ImportReviewStep", async () => {
    const inspectOk: HeaderInspectOut = {
      filename: "stock.xlsx",
      kind: "stock",
      pos_source: "excel",
      columns: ["Mã hàng", "Có thể bán", "ĐVT"],
      detected_mapping: { "Mã hàng": "Mã hàng", "Có thể bán": "Có thể bán", ĐVT: "ĐVT" },
      missing_fields: [],
      required_field_labels: { "Mã hàng": "Mã hàng", "Có thể bán": "Tồn", ĐVT: "ĐVT" },
      needs_mapping: false,
    };

    const meExcel = makeMe({
      active_upload_id: 200,
      dataset_version: 2,
      pos_source: "excel",
      pos_connected: false,
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const pathname = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost"
        ).pathname;
        if (pathname === "/api/v1/auth/me") {
          return jsonResponse(meExcel, 200);
        }
        if (pathname === "/api/v1/datasets/inspect-headers") {
          return jsonResponse(inspectOk, 200);
        }
        if (pathname === "/api/v1/datasets/preview") {
          return jsonResponse(makePreview({ pos_source: "excel", will_pause_kiotviet_auto_sync: false }), 200);
        }
        if (pathname === "/api/v1/datasets/preview/prev-555/commit" && init?.method === "POST") {
          return jsonResponse(
            { detail: "Dữ liệu cửa hàng vừa được cập nhật ở phiên khác (409)." },
            409
          );
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    const { unmount } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/connect?tab=upload"]}>
          <AuthProvider>
            <NotificationProvider>
              <ConnectKiotVietPage />
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Bạn lấy dữ liệu từ đâu?" })).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /Chỉ cập nhật tồn kho hôm nay/i }));
    await user.click(screen.getByRole("button", { name: /Tiếp tục/i }));

    const stockInput = document.querySelector('input[id$="-file-stock"]') as HTMLInputElement;
    await user.upload(stockInput, new File(["k"], "stock.xlsx"));

    const previewBtn = await screen.findByRole("button", { name: /Kiểm tra dữ liệu/i });
    await waitFor(() => expect(previewBtn).toBeEnabled());
    await user.click(previewBtn);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Xác nhận cập nhật/i })).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /Xác nhận cập nhật/i }));

    await waitFor(() => {
      expect(
        screen.getAllByText(/Dữ liệu cửa hàng vừa được cập nhật ở phiên khác \(409\)/i).length
      ).toBeGreaterThanOrEqual(1);
    });
    const retryPreviewBtn = screen.getByRole("button", { name: /Kiểm tra lại dữ liệu/i });
    await user.click(retryPreviewBtn);

    // Returns cleanly to Step 2 upload/preview view
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Kiểm tra dữ liệu/i })).toBeInTheDocument();
    });
    unmount();

    // Direct check for 410 Gone recovery trigger
    const onRePreviewSpy = vi.fn();
    render(
      <ImportReviewStep
        preview={makePreview({ pos_source: "excel", will_pause_kiotviet_auto_sync: false })}
        committing={false}
        commitError={{ message: "Phiên kiểm tra đã hết hạn (410).", status: 410 }}
        downloadingReport={false}
        onBack={vi.fn()}
        onDownloadReport={vi.fn()}
        onCommit={vi.fn()}
        onRePreview={onRePreviewSpy}
      />
    );
    expect(screen.getByText("Phiên kiểm tra đã hết hạn (410).")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Kiểm tra lại dữ liệu/i }));
    expect(onRePreviewSpy).toHaveBeenCalledTimes(1);
  });

  it("displays stale alerts on DataSourceCard & HomePage for 6-day-old Sapo dataset and opens clean forecast modal", async () => {
    const staleDateIso = isoDateDaysAgoVn(6);
    const staleSapoMe = makeMe({
      active_upload_id: 405,
      pos_source: "sapo",
      pos_connected: false,
      is_demo_mode: false,
      active_dataset_summary: {
        upload_id: 405,
        pos_source: "sapo",
        import_mode: "merge_history",
        update_scope: "all",
        branch: "Chi nhánh Q1",
        stock_date: staleDateIso,
        sales_coverage_start: null,
        sales_coverage_end: null,
        coverage_status: "observed_span_complete",
        readiness_status: "short_history",
        created_at: new Date(Date.now() - 6 * 86_400_000).toISOString(),
      },
    });

    const summaryResp: DashboardSummaryOut = {
      store_name: "Tạp hóa Cô Lan",
      owner_name: "Nguyễn Thị Lan",
      is_demo_mode: false,
      horizon_days: 7,
      budget_vnd: 6000000,
      spend_needed_vnd: 4200000,
      recommended_full_spend_vnd: 4900000,
      low_stock_count: 2,
      overstock_count: 1,
      overstock_capital_vnd: 1200000,
      projected_revenue_vnd: 14500000,
      top_reorder_items: [
        {
          sku: "SP001",
          product_name: "Sữa tươi Vinamilk 180ml",
          unit: "thùng",
          supplier: "NPP Sữa Việt",
          reason: "Còn đủ bán khoảng 2 ngày",
          order_qty: 5,
          subtotal_vnd: 1600000,
          urgent: true,
          days_of_cover: 2,
          pack_size: 1,
        },
      ],
      overstock_items: [],
      warnings: [],
      short_history_fallback: true,
    };

    const forecastResp: ForecastOut = {
      horizon_days: 7,
      projected_revenue_vnd: 14500000,
      projected_units: 120,
      chart_points: [],
      fast_movers: [],
      slowing_items: [],
      reliability: {
        complete_months: 0,
        method_label: "Ước tính ngắn ngày",
        note: "Dự báo dựa trên tốc độ bán bình quân gần đây khi chưa đủ 1 tháng hóa đơn đầy đủ.",
        short_history_fallback: true,
        data_source_label: "Sapo (Excel / CSV)",
        readiness_status: "short_history",
        readiness_label: "Ước tính ngắn ngày",
        coverage_status: "observed_span_complete",
        observed_sales_days: 18,
      },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const pathname = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost"
        ).pathname;
        if (pathname === "/api/v1/auth/me") {
          return jsonResponse(staleSapoMe, 200);
        }
        if (pathname === "/api/v1/dashboard/summary") {
          return jsonResponse(summaryResp, 200);
        }
        if (pathname === "/api/v1/forecast") {
          return jsonResponse(forecastResp, 200);
        }
        if (pathname === "/api/v1/store/onboarding") {
          return jsonResponse(
            {
              dismissed: true,
              all_completed: true,
              completed_count: 3,
              total_steps: 3,
              is_demo_mode: false,
              steps: [],
            },
            200
          );
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    const { container, unmount } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/settings"]}>
          <AuthProvider>
            <DataSourceCard />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Sapo (Excel / CSV)")).toBeInTheDocument();
    });
    expect(screen.getByText("Dữ liệu đã cũ")).toBeInTheDocument();
    expect(screen.getByText(/Dữ liệu đã 6 ngày chưa được cập nhật/i)).toBeInTheDocument();
    expect(screen.getByText("Mức độ dự báo: Ước tính ngắn ngày")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cập nhật tồn kho hôm nay" })).toHaveAttribute(
      "href",
      "/app/connect?tab=upload&scope=stock_only"
    );
    expect(container.textContent).not.toMatch(/KiotViet/i);
    unmount();

    const homeRender = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <NotificationProvider>
              <WorkspaceProvider>
                <HomePage />
              </WorkspaceProvider>
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Dữ liệu đã 6 ngày chưa được cập nhật/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: "Cập nhật tồn kho" })).toHaveAttribute(
      "href",
      "/app/connect?tab=upload&scope=stock_only"
    );
    expect(screen.getByText(/Dữ liệu từ Sapo \(Excel \/ CSV\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/Dữ liệu từ KiotViet/i)).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Phương pháp dự báo" }));
    const dialog = await screen.findByRole("dialog", { name: "Phương pháp dự báo" });
    expect(within(dialog).getAllByText(/Ước tính ngắn ngày/i).length).toBeGreaterThanOrEqual(1);
    expect(within(dialog).getByText(/18 ngày bán hàng/i)).toBeInTheDocument();

    const allText = homeRender.container.textContent || "";
    for (const term of BANNED_TECHNICAL_JARGON) {
      expect(allText).not.toContain(term);
    }
  });

  it("renders DatasetVersionHistoryCard, downloads error report, and confirms safe rollback", async () => {
    const downloadedErrors: string[] = [];
    const rollbackCalledIds: number[] = [];

    if (!URL.createObjectURL) {
      Object.defineProperty(URL, "createObjectURL", {
        writable: true,
        value: vi.fn(() => "blob:mock-error-report"),
      });
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-error-report");
    }
    if (!URL.revokeObjectURL) {
      Object.defineProperty(URL, "revokeObjectURL", {
        writable: true,
        value: vi.fn(),
      });
    } else {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    }

    let meState = makeMe({ active_upload_id: 405, dataset_version: 2, pos_source: "sapo" });
    let historyItems: DatasetHistoryItemOut[] = [
      {
        id: 405,
        store_id: 10,
        pos_source: "sapo",
        is_demo: false,
        status: "ready",
        import_mode: "merge_history",
        update_scope: "all",
        branch: "Chi nhánh Q1",
        stock_date: isoDateDaysAgoVn(1),
        sales_coverage_start: null,
        sales_coverage_end: null,
        coverage_status: "verified_complete",
        readiness_status: "statistical_baseline",
        is_active: true,
        can_activate: false,
        filenames_json: { sales: "sapo_sales.xlsx" },
        import_summary_json: {},
        warnings_json: [],
        reconciliation_issues_count: 3,
        created_at: "2026-11-26T09:00:00Z",
      },
      {
        id: 390,
        store_id: 10,
        pos_source: "excel",
        is_demo: false,
        status: "ready",
        import_mode: "merge_history",
        update_scope: "stock_only",
        branch: "Chi nhánh Q1",
        stock_date: isoDateDaysAgoVn(7),
        sales_coverage_start: null,
        sales_coverage_end: null,
        coverage_status: "observed_span_complete",
        readiness_status: "short_history",
        is_active: false,
        can_activate: true,
        filenames_json: { stock: "ton_kho.xlsx" },
        import_summary_json: {},
        warnings_json: [],
        reconciliation_issues_count: 0,
        created_at: "2026-11-20T09:00:00Z",
      },
    ];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const pathname = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost"
        ).pathname;

        if (pathname === "/api/v1/auth/me") {
          return jsonResponse(meState, 200);
        }
        if (pathname === "/api/v1/datasets/history") {
          return jsonResponse(historyItems, 200);
        }
        if (pathname === "/api/v1/datasets/405/error-report") {
          downloadedErrors.push(pathname);
          return binaryResponse("bao_cao_loi_405.xlsx");
        }
        if (pathname === "/api/v1/datasets/390/activate" && init?.method === "POST") {
          rollbackCalledIds.push(390);
          meState = makeMe({ active_upload_id: 390, dataset_version: 3, pos_source: "excel" });
          historyItems = historyItems.map((it) => ({
            ...it,
            is_active: it.id === 390,
            can_activate: it.id !== 390,
          }));
          const rollbackResp: DatasetRollbackOut = {
            ok: true,
            active_upload_id: 390,
            previous_upload_id: 405,
            dataset_version: 3,
            pos_source: "excel",
            already_active: false,
            pos_auto_sync_paused: false,
            open_po_review_count: 1,
            open_po_ids: [88],
            warnings: ["Có 1 đơn đặt hàng nháp đang mở cần kiểm tra lại số lượng theo tồn kho cũ."],
            message: "Đã khôi phục về phiên bản #390.",
          };
          return jsonResponse(rollbackResp, 200);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/settings"]}>
          <AuthProvider>
            <NotificationProvider>
              <DatasetVersionHistoryCard />
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Lịch sử phiên bản dữ liệu (2)")).toBeInTheDocument();
    });
    expect(screen.getByText("Đang sử dụng")).toBeInTheDocument();
    expect(screen.getByText("3 dòng cần kiểm tra")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Tải báo cáo lỗi/i }));
    await waitFor(() => {
      expect(downloadedErrors).toEqual(["/api/v1/datasets/405/error-report"]);
    });

    await user.click(screen.getByRole("button", { name: /Khôi phục/i }));
    expect(screen.getByText("Khôi phục phiên bản dữ liệu #390?")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Xác nhận khôi phục/i }));
    await waitFor(() => {
      expect(rollbackCalledIds).toEqual([390]);
      const historyCard = screen.getByRole("region", { name: "Lịch sử phiên bản dữ liệu" });
      expect(
        within(historyCard).getByText("Đã khôi phục về phiên bản #390.")
      ).toBeInTheDocument();
    });
    expect(
      screen.getByText(/Có 1 đơn đặt hàng nháp đang mở cần kiểm tra lại/i)
    ).toBeInTheDocument();
  });
});

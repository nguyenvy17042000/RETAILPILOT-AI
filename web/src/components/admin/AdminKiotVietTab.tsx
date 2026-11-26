import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Link2,
  RefreshCw,
  Search,
  Unplug,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";

import { ApiError } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { ListRowsSkeleton } from "../PageSkeleton";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatKiotVietHealthLabel,
  type AdminKiotVietConnectionRowOut,
  type AdminKiotVietConnectionsResponse,
  type AdminStoreSyncResponse,
  type KiotVietSyncHealth,
} from "./types";

export interface AdminKiotVietTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

type HealthFilter = "all" | "failed" | "stale" | "never_synced" | "healthy" | "disconnected";

const HEALTH_FILTER_PILLS: Array<{ id: HealthFilter; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "failed", label: "Lỗi đồng bộ" },
  { id: "stale", label: "Quá hạn (>36h)" },
  { id: "never_synced", label: "Chưa đồng bộ" },
  { id: "healthy", label: "Ổn định" },
  { id: "disconnected", label: "Chưa kết nối" },
];

function getHealthBadgeStyle(health: KiotVietSyncHealth): string {
  const norm = (health || "").toLowerCase();
  if (norm === "healthy") {
    return "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]";
  }
  if (norm === "failed") {
    return "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]";
  }
  if (norm === "stale") {
    return "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]";
  }
  if (norm === "never_synced") {
    return "bg-[#EFF6FF] text-[#1D4ED8] border border-[#BFDBFE]";
  }
  return "bg-[#F1F3F1] text-[#6E7B73] border border-[#E3E7E4]";
}

function getSubscriptionBadgeStyle(status: string): string {
  const norm = (status || "").toLowerCase();
  if (norm === "active") return "bg-[#EBF4EF] text-[#0F7B4F]";
  if (norm === "trialing") return "bg-[#EFF6FF] text-[#1D4ED8]";
  if (norm === "pending_activation") return "bg-[#FFFBF2] text-[#B45309]";
  return "bg-[#FEF2F2] text-[#C0362C]";
}

function formatSubscriptionStatusShort(status: string): string {
  const norm = (status || "").toLowerCase();
  if (norm === "active") return "Đang hoạt động";
  if (norm === "trialing") return "Dùng thử";
  if (norm === "pending_activation") return "Chờ kích hoạt";
  if (norm === "expired") return "Hết hạn";
  return status || "—";
}

function renderDiagnosticsMeta(row: AdminKiotVietConnectionRowOut): string | null {
  const diag = row.sync_diagnostics_summary;
  if (!diag || typeof diag !== "object") return null;
  const parts: string[] = [];
  if (typeof diag.synced_skus === "number" && typeof diag.total_catalog_skus === "number") {
    parts.push(
      `${diag.synced_skus.toLocaleString("vi-VN")}/${diag.total_catalog_skus.toLocaleString("vi-VN")} SKU`
    );
  } else if (typeof diag.synced_skus === "number") {
    parts.push(`${diag.synced_skus.toLocaleString("vi-VN")} SKU`);
  }
  if (typeof diag.complete_months_count === "number" && diag.complete_months_count > 0) {
    parts.push(`${diag.complete_months_count} tháng dữ liệu`);
  }
  if (Array.isArray(diag.sync_warnings) && diag.sync_warnings.length > 0) {
    parts.push(`${diag.sync_warnings.length} cảnh báo`);
  }
  return parts.length > 0 ? parts.join(" · ") : null;
}

export function AdminKiotVietTab({ adminKey, onActionError }: AdminKiotVietTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<HealthFilter>("all");
  const [search, setSearch] = useState("");
  const [forceFullBackfill, setForceFullBackfill] = useState(false);

  const trimmedSearch = search.trim();

  const connectionsQuery = useQuery<AdminKiotVietConnectionsResponse, ApiError>({
    queryKey: ["admin-kiotviet", adminKey, statusFilter, trimmedSearch],
    queryFn: () => {
      const params = new URLSearchParams();
      params.set("status", statusFilter);
      if (trimmedSearch) {
        params.set("q", trimmedSearch);
      }
      return adminFetch<AdminKiotVietConnectionsResponse>(
        `/api/v1/admin/kiotviet/connections?${params.toString()}`,
        adminKey
      );
    },
  });

  // Fetch global counts when filter/search is active so filter chip badges always show accurate system counts
  const summaryQuery = useQuery<AdminKiotVietConnectionsResponse, ApiError>({
    queryKey: ["admin-kiotviet", adminKey, "all-summary"],
    queryFn: () =>
      adminFetch<AdminKiotVietConnectionsResponse>(
        "/api/v1/admin/kiotviet/connections?status=all&q=",
        adminKey
      ),
    enabled: statusFilter !== "all" || Boolean(trimmedSearch),
    staleTime: 30_000,
  });

  const syncMutation = useMutation<
    AdminStoreSyncResponse,
    ApiError,
    { storeId: number; fullBackfill: boolean }
  >({
    mutationFn: ({ storeId, fullBackfill }) =>
      adminFetch<AdminStoreSyncResponse>(
        `/api/v1/admin/kiotviet/${storeId}/sync`,
        adminKey,
        "POST",
        { force_full_backfill: fullBackfill }
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(
        `Đã đồng bộ ${res.store_name}: ${res.ready_skus_count.toLocaleString("vi-VN")} mặt hàng sẵn sàng (${res.mode === "test" ? "Dữ liệu mẫu" : "Dữ liệu thật"}).`
      );
      void queryClient.invalidateQueries({ queryKey: ["admin-kiotviet"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
    onError: (err) => {
      const msg = err.detail || "Không thể đồng bộ KiotViet cho cửa hàng này.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const healthCounts = useMemo(() => {
    const source = summaryQuery.data ?? connectionsQuery.data;
    const raw = source?.counts_by_health ?? {};
    const failed = raw.failed ?? 0;
    const stale = raw.stale ?? 0;
    const never_synced = raw.never_synced ?? 0;
    const healthy = raw.healthy ?? 0;
    const disconnected = raw.disconnected ?? 0;
    const all =
      typeof raw.all === "number"
        ? raw.all
        : statusFilter === "all" && !trimmedSearch && typeof source?.total === "number"
          ? source.total
          : failed + stale + never_synced + healthy + disconnected;

    return {
      all,
      failed,
      stale,
      never_synced,
      healthy,
      disconnected,
    };
  }, [summaryQuery.data, connectionsQuery.data, statusFilter, trimmedSearch]);

  const connections = connectionsQuery.data?.connections ?? [];
  const syncingStoreId = syncMutation.isPending ? syncMutation.variables?.storeId : null;

  return (
    <div className="space-y-5">
      {/* Header & Summary Strip */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Link2 className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[#111C16]">
                Giám sát kết nối & đồng bộ KiotViet
              </h2>
              <p className="text-xs text-[#526058]">
                Theo dõi tình trạng đồng bộ của từng cửa hàng, xem thông điệp lỗi gần nhất và kích hoạt đồng bộ thủ công khi cần hỗ trợ khách hàng.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => {
              void connectionsQuery.refetch();
              if (statusFilter !== "all" || Boolean(trimmedSearch)) {
                void summaryQuery.refetch();
              }
            }}
            disabled={connectionsQuery.isFetching}
            className="min-h-[36px] px-3.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-60 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${connectionsQuery.isFetching ? "animate-spin" : ""}`}
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <span>Làm mới</span>
          </button>
        </div>

        {/* Mini KPI Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] px-3.5 py-2.5 flex items-center justify-between gap-2">
            <div>
              <span className="block text-[11px] text-[#526058]">Ổn định</span>
              <span className="block text-lg font-bold text-[#0F7B4F] tnum">{healthCounts.healthy}</span>
            </div>
            <CheckCircle2 className="w-4 h-4 text-[#0F7B4F]" aria-hidden="true" />
          </div>
          <div className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 flex items-center justify-between gap-2">
            <div>
              <span className="block text-[11px] text-[#B42318]">Lỗi đồng bộ</span>
              <span className="block text-lg font-bold text-[#C0362C] tnum">{healthCounts.failed}</span>
            </div>
            <AlertTriangle className="w-4 h-4 text-[#C0362C]" aria-hidden="true" />
          </div>
          <div className="rounded-[10px] border border-[#EFE0C4] bg-[#FFFBF2] px-3.5 py-2.5 flex items-center justify-between gap-2">
            <div>
              <span className="block text-[11px] text-[#9A4A0B]">Quá hạn (&gt;36h)</span>
              <span className="block text-lg font-bold text-[#B45309] tnum">{healthCounts.stale}</span>
            </div>
            <Clock className="w-4 h-4 text-[#B45309]" aria-hidden="true" />
          </div>
          <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] px-3.5 py-2.5 flex items-center justify-between gap-2">
            <div>
              <span className="block text-[11px] text-[#526058]">Chưa kết nối / Chưa chạy</span>
              <span className="block text-lg font-bold text-[#111C16] tnum">
                {healthCounts.disconnected + healthCounts.never_synced}
              </span>
            </div>
            <Unplug className="w-4 h-4 text-[#6E7B73]" aria-hidden="true" />
          </div>
        </div>
      </section>

      {/* Filter Chips + Search + Sync Table */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
        <div className="px-5 py-4 border-b border-[#E3E7E4] space-y-3">
          {/* Health filter chips */}
          <div className="flex flex-wrap items-center gap-2">
            {HEALTH_FILTER_PILLS.map((pill) => {
              const active = statusFilter === pill.id;
              const count = healthCounts[pill.id];
              return (
                <button
                  key={pill.id}
                  type="button"
                  onClick={() => setStatusFilter(pill.id)}
                  className={`min-h-[32px] px-3 rounded-[8px] text-xs font-medium inline-flex items-center gap-1.5 border transition-colors cursor-pointer ${
                    active
                      ? "bg-[#EBF4EF] border-[#0F7B4F] text-[#0F7B4F] font-semibold"
                      : "bg-[#FFFFFF] border-[#E3E7E4] text-[#526058] hover:bg-[#F6F7F6]"
                  }`}
                >
                  <span>{pill.label}</span>
                  <span
                    className={`px-1.5 py-0.2 rounded-[5px] text-[11px] tnum ${
                      active ? "bg-[#0F7B4F] text-[#FFFFFF]" : "bg-[#F1F3F1] text-[#526058]"
                    }`}
                  >
                    {count}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Search & Backfill option */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative flex-1 min-w-[240px] max-w-[420px]">
              <Search
                className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                strokeWidth={1.6}
                aria-hidden="true"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Tìm theo tên cửa hàng, email chủ shop, mã gian hàng..."
                aria-label="Tìm kết nối KiotViet"
                className="w-full min-h-[36px] pl-9 pr-8 rounded-[9px] border border-[#E3E7E4] text-xs sm:text-sm text-[#111C16] focus:outline-none focus:border-[#0F7B4F]"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  aria-label="Xóa từ khóa tìm kiếm"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#6E7B73] hover:text-[#111C16] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <label className="inline-flex items-center gap-2 text-xs text-[#526058] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={forceFullBackfill}
                onChange={(e) => setForceFullBackfill(e.target.checked)}
                className="w-4 h-4 accent-[#0F7B4F]"
              />
              <span>Tải lại toàn bộ lịch sử 12 tháng khi bấm Đồng bộ ngay</span>
            </label>
          </div>
        </div>

        {connectionsQuery.isLoading ? (
          <div className="p-5">
            <ListRowsSkeleton rows={5} />
          </div>
        ) : connectionsQuery.isError ? (
          <div className="p-6 text-sm text-[#B42318]">
            {connectionsQuery.error?.detail || "Không tải được danh sách kết nối KiotViet."}
          </div>
        ) : connections.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#526058]">
            Không có cửa hàng nào khớp bộ lọc hiện tại.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-sm border-collapse">
              <thead>
                <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Cửa hàng & Chủ shop</th>
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Gian hàng / Chi nhánh</th>
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Lịch tự động</th>
                  <th className="py-3 px-4 font-semibold">Lần đồng bộ cuối</th>
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">CN / NCC</th>
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Trạng thái</th>
                  <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                {connections.map((row) => {
                  const isRowSyncing = syncingStoreId === row.store_id;
                  const canSync = row.sync_health !== "disconnected" && (row.connected || row.use_test_mode);
                  const diagSummary = renderDiagnosticsMeta(row);

                  return (
                    <tr key={row.store_id} className="hover:bg-[#F6F7F6]/60 align-top">
                      <td className="py-3 px-4 min-w-[200px]">
                        <div className="font-semibold text-[#111C16]">
                          {row.store_name}
                          <span className="ml-1.5 text-[11px] font-normal text-[#6E7B73] tnum">
                            #{row.store_id}
                          </span>
                        </div>
                        <div className="text-xs text-[#526058] mt-0.5 break-all">
                          {row.owner_identifier}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
                          <span className="px-1.5 py-0.5 rounded-[5px] bg-[#F1F3F1] text-[10px] font-semibold text-[#111C16]">
                            {formatAdminPlanLabel(row.plan_code)}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded-[5px] text-[10px] font-medium ${getSubscriptionBadgeStyle(
                              row.subscription_status
                            )}`}
                          >
                            {formatSubscriptionStatusShort(row.subscription_status)}
                          </span>
                        </div>
                      </td>

                      <td className="py-3 px-4 min-w-[175px]">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-medium text-[#111C16]">
                            {row.retailer_name || "—"}
                          </span>
                          {row.connected && (
                            <span
                              className={`px-1.5 py-0.5 rounded-[5px] text-[10px] font-semibold ${
                                row.use_test_mode
                                  ? "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]"
                                  : "bg-[#EBF4EF] text-[#0F7B4F]"
                              }`}
                            >
                              {row.use_test_mode ? "Test Mode" : "Live"}
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-[#526058] mt-0.5">
                          {row.branch_name || (row.branch_id ? `Chi nhánh #${row.branch_id}` : "Chưa chọn chi nhánh")}
                        </div>
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap">
                        {row.auto_sync_enabled ? (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-xs font-medium tnum">
                            Bật · {String(row.sync_hour_vn).padStart(2, "0")}:00 VN
                          </span>
                        ) : (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-[6px] bg-[#F1F3F1] text-[#6E7B73] text-xs font-medium">
                            Tắt
                          </span>
                        )}
                      </td>

                      <td className="py-3 px-4 min-w-[230px] max-w-[320px]">
                        <div className="text-xs font-medium text-[#111C16] tnum">
                          {formatDateTimeVn(row.last_synced_at)}
                        </div>
                        {row.last_sync_message && (
                          <p
                            title={row.last_sync_message}
                            className={`text-xs mt-1 line-clamp-2 leading-relaxed ${
                              row.sync_health === "failed" ? "text-[#B42318]" : "text-[#526058]"
                            }`}
                          >
                            {row.last_sync_message}
                          </p>
                        )}
                        {diagSummary && (
                          <p className="text-[11px] text-[#6E7B73] mt-1 tnum">{diagSummary}</p>
                        )}
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap text-xs text-[#526058] tnum">
                        {row.branches_count} CN · {row.suppliers_count} NCC
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center px-2.5 py-1 rounded-[6px] text-xs font-semibold ${getHealthBadgeStyle(
                            row.sync_health
                          )}`}
                        >
                          {formatKiotVietHealthLabel(row.sync_health)}
                        </span>
                      </td>

                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <button
                          type="button"
                          disabled={!canSync || syncMutation.isPending}
                          title={
                            canSync
                              ? forceFullBackfill
                                ? "Đồng bộ đầy đủ lịch sử ngay"
                                : "Đồng bộ tăng trưởng ngay"
                              : "Cửa hàng chưa cấu hình kết nối KiotViet"
                          }
                          onClick={() =>
                            syncMutation.mutate({
                              storeId: row.store_id,
                              fullBackfill: forceFullBackfill,
                            })
                          }
                          className="min-h-[32px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:bg-[#F1F3F1] disabled:text-[#6E7B73] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:cursor-not-allowed"
                        >
                          <RefreshCw
                            className={`w-3.5 h-3.5 ${isRowSyncing ? "animate-spin" : ""}`}
                            strokeWidth={1.7}
                            aria-hidden="true"
                          />
                          <span>{isRowSyncing ? "Đang đồng bộ..." : "Đồng bộ ngay"}</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

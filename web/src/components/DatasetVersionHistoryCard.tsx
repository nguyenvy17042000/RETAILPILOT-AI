import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  History,
  Loader2,
  RotateCcw,
} from "lucide-react";
import { useState } from "react";

import {
  activateDatasetVersion,
  ApiError,
  downloadUploadErrorReport,
  formatPosSourceLabel,
  listDatasetHistory,
  type DatasetHistoryItemOut,
  type DatasetRollbackOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  formatDateViShort,
  formatReadinessBadge,
  formatUpdateScopeLabel,
} from "../lib/dataFreshness";
import { useNotify } from "../lib/notifications";
import { ConfirmModal } from "./ConfirmModal";

const INVALIDATE_ON_ROLLBACK: readonly string[][] = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["uploads-list"],
  ["dataset-history"],
  ["pos-sync-config"],
  ["store-onboarding"],
];

function formatDateTimeVn(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return "—";
  }
  const tz = "Asia/Ho_Chi_Minh";
  try {
    const t = new Intl.DateTimeFormat("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: tz,
    }).format(dt);
    const d = new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: tz,
    }).format(dt);
    return `${t} · ${d}`;
  } catch {
    return dt.toLocaleString("vi-VN");
  }
}

export function DatasetVersionHistoryCard() {
  const { user, store, refreshMe } = useAuth();
  const isStaff = (user?.role || "owner").toLowerCase() === "staff";
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [pendingTarget, setPendingTarget] = useState<DatasetHistoryItemOut | null>(null);
  const [downloadingReportId, setDownloadingReportId] = useState<number | null>(null);
  const [rollbackBanner, setRollbackBanner] = useState<DatasetRollbackOut | null>(null);

  const historyQuery = useQuery<DatasetHistoryItemOut[]>({
    queryKey: ["dataset-history"],
    queryFn: listDatasetHistory,
    enabled: Boolean(store),
  });

  const rollbackMutation = useMutation<DatasetRollbackOut, ApiError, number>({
    mutationFn: (uploadId) => activateDatasetVersion(uploadId),
    onSuccess: async (res) => {
      setPendingTarget(null);
      setRollbackBanner(res);
      await refreshMe();
      await Promise.all(
        INVALIDATE_ON_ROLLBACK.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );
      notify.success(
        "Đã khôi phục phiên bản dữ liệu",
        res.message || `Cửa hàng đang sử dụng lại phiên bản #${res.active_upload_id}.`,
        { dedupeKey: "dataset-rollback-success" }
      );
    },
    onError: (err) => {
      notify.error(
        "Không thể khôi phục phiên bản",
        err.detail || "Chưa thể chuyển về phiên bản này lúc này. Vui lòng thử lại.",
        { dedupeKey: "dataset-rollback-error" }
      );
    },
  });

  const handleDownloadReport = async (uploadId: number) => {
    setDownloadingReportId(uploadId);
    try {
      await downloadUploadErrorReport(uploadId);
      notify.success(
        "Đã tải báo cáo kiểm tra",
        `Đã tải xuống báo cáo cho phiên bản #${uploadId} (.xlsx).`,
        { dedupeKey: `up-report-${uploadId}` }
      );
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể tải báo cáo lúc này.";
      notify.error("Lỗi tải báo cáo", msg, { dedupeKey: `up-report-err-${uploadId}` });
    } finally {
      setDownloadingReportId(null);
    }
  };

  const items = historyQuery.data ?? [];

  if (historyQuery.isLoading) {
    return (
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3 animate-pulse">
        <div className="h-5 w-48 bg-[#ECEFED] rounded" />
        <div className="h-14 bg-[#F6F7F6] rounded-[10px]" />
      </section>
    );
  }

  if (items.length === 0) {
    return null;
  }

  return (
    <section
      aria-label="Lịch sử phiên bản dữ liệu"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
    >
      <div className="p-5 sm:px-6 border-b border-[#E3E7E4] flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <History className="w-4 h-4 text-[#0F7B4F] mt-1 shrink-0" aria-hidden="true" />
          <div className="space-y-0.5">
            <h2 className="text-base font-semibold text-[#111C16]">
              Lịch sử phiên bản dữ liệu ({items.length})
            </h2>
            <p className="text-xs text-[#526058]">
              Theo dõi các lần nhập tệp hoặc đồng bộ và khôi phục an toàn về phiên bản trước đó.
            </p>
          </div>
        </div>
      </div>

      {rollbackBanner && (
        <div
          role="status"
          className="mx-5 sm:mx-6 mt-4 rounded-[10px] border border-[#C6DFD2] bg-[#EBF4EF] p-3.5 space-y-1.5 text-xs text-[#111C16]"
        >
          <div className="flex items-center gap-2 font-semibold text-[#0F7B4F]">
            <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{rollbackBanner.message}</span>
          </div>
          {rollbackBanner.warnings.length > 0 && (
            <ul className="list-disc pl-6 space-y-0.5 text-[#7C3F0E]">
              {rollbackBanner.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="divide-y divide-[#E3E7E4]">
        {items.map((item) => {
          const readiness = formatReadinessBadge(item.readiness_status, item.coverage_status);
          const hasReportItems =
            !item.is_demo &&
            (item.reconciliation_issues_count > 0 || (item.warnings_json?.length ?? 0) > 0);
          const sourceText = item.is_demo
            ? "Dữ liệu mẫu (7,5 tháng)"
            : formatPosSourceLabel(item.pos_source, false);

          return (
            <div
              key={item.id}
              className="p-4 sm:px-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
            >
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-[#111C16] tnum">
                    #{item.id} · {sourceText}
                  </span>
                  {item.is_active && (
                    <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-[11px] font-semibold">
                      Đang sử dụng
                    </span>
                  )}
                  {item.is_demo && (
                    <span className="px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] text-[11px] font-semibold">
                      Dữ liệu mẫu
                    </span>
                  )}
                  {!item.is_demo && (
                    <span className="px-2 py-0.5 rounded-[6px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058] text-[11px] font-medium">
                      {formatUpdateScopeLabel(item.update_scope)}
                    </span>
                  )}
                </div>

                <p className="text-xs text-[#526058] tnum">
                  {formatDateTimeVn(item.created_at)}
                  {item.branch ? ` · ${item.branch}` : ""}
                  {item.stock_date ? ` · Chốt tồn ${formatDateViShort(item.stock_date)}` : ""}
                  {" · "}
                  <span>{readiness.label}</span>
                </p>

                {item.reconciliation_issues_count > 0 && (
                  <p className="text-[11px] text-[#9A4A0B] inline-flex items-center gap-1 tnum">
                    <AlertTriangle className="w-3 h-3 shrink-0" aria-hidden="true" />
                    <span>{item.reconciliation_issues_count} dòng cần kiểm tra</span>
                  </p>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {hasReportItems && (
                  <button
                    type="button"
                    disabled={downloadingReportId === item.id}
                    onClick={() => void handleDownloadReport(item.id)}
                    className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-55 text-xs font-medium text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                  >
                    {downloadingReportId === item.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-[#0F7B4F]" aria-hidden="true" />
                    ) : (
                      <Download className="w-3.5 h-3.5 text-[#0F7B4F]" aria-hidden="true" />
                    )}
                    <span>Tải báo cáo lỗi</span>
                  </button>
                )}

                {!isStaff && item.can_activate && !item.is_active && (
                  <button
                    type="button"
                    disabled={rollbackMutation.isPending}
                    onClick={() => setPendingTarget(item)}
                    className="min-h-[34px] px-3 rounded-[8px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] disabled:opacity-55 text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 cursor-pointer"
                  >
                    <RotateCcw className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                    <span>Khôi phục</span>
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      <ConfirmModal
        open={Boolean(pendingTarget)}
        tone="warning"
        title={
          pendingTarget
            ? `Khôi phục phiên bản dữ liệu #${pendingTarget.id}?`
            : "Khôi phục phiên bản dữ liệu?"
        }
        description="Cửa hàng sẽ quay lại sử dụng toàn bộ tồn kho, lịch sử bán và dự báo của phiên bản này."
        details={
          pendingTarget
            ? [
                {
                  label: "Nguồn dữ liệu",
                  value: formatPosSourceLabel(pendingTarget.pos_source, false),
                },
                {
                  label: "Thời điểm tạo",
                  value: formatDateTimeVn(pendingTarget.created_at),
                },
                {
                  label: "Ngày chốt tồn",
                  value: pendingTarget.stock_date
                    ? formatDateViShort(pendingTarget.stock_date)
                    : "Chưa khai báo",
                },
              ]
            : undefined
        }
        note="Các đơn đặt hàng đang mở vẫn được giữ nguyên và gắn cờ cần rà soát lại. Nếu quay về nguồn Excel/CSV, đồng bộ tự động KiotViet sẽ tạm dừng."
        confirmLabel="Xác nhận khôi phục"
        cancelLabel="Hủy"
        loading={rollbackMutation.isPending}
        loadingLabel="Đang khôi phục..."
        onConfirm={() => {
          if (pendingTarget) {
            rollbackMutation.mutate(pendingTarget.id);
          }
        }}
        onCancel={() => {
          if (!rollbackMutation.isPending) {
            setPendingTarget(null);
          }
        }}
      />
    </section>
  );
}

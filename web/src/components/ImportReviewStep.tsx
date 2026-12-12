import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Download,
  Info,
  Loader2,
  RefreshCw,
} from "lucide-react";

import { formatPosSourceLabel, type ImportPreviewOut } from "../lib/api";
import {
  formatDateViShort,
  formatReadinessBadge,
  formatUpdateScopeLabel,
} from "../lib/dataFreshness";

function formatIssueEntry(issue: unknown): string {
  if (typeof issue === "string") {
    return issue;
  }
  if (issue && typeof issue === "object") {
    const rec = issue as Record<string, unknown>;
    const preferred = [
      rec["Cần xử lý"],
      rec["Lỗi"],
      rec["Vấn đề"],
      rec["detail"],
      rec["message"],
      rec["reason"],
    ].find((v) => typeof v === "string" && v.trim());
    const sku = rec["Mã hàng"] || rec["sku"];
    const rowNum = rec["Dòng"] || rec["row"];
    const prefixParts = [
      sku ? `Mã ${String(sku)}` : null,
      rowNum ? `Dòng ${String(rowNum)}` : null,
    ].filter(Boolean);
    if (typeof preferred === "string") {
      return prefixParts.length > 0 ? `${prefixParts.join(" · ")}: ${preferred}` : preferred;
    }
    return Object.entries(rec)
      .filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== "")
      .map(([k, v]) => `${k}: ${String(v)}`)
      .join(" · ");
  }
  return String(issue);
}

export interface ImportReviewStepProps {
  preview: ImportPreviewOut;
  committing: boolean;
  commitError: { message: string; status?: number } | null;
  downloadingReport: boolean;
  onBack: () => void;
  onDownloadReport: () => void;
  onCommit: () => void;
  onRePreview: () => void;
}

export function ImportReviewStep({
  preview,
  committing,
  commitError,
  downloadingReport,
  onBack,
  onDownloadReport,
  onCommit,
  onRePreview,
}: ImportReviewStepProps) {
  const impSum = preview.import_summary_json || {};
  const newInvoicesCount = Number(impSum["new_invoice_count"] ?? 0);
  const newRowsCount = Number(impSum["new_row_count"] ?? 0);
  const duplicateRowsCount = Number(impSum["duplicate_unchanged_rows"] ?? 0);
  const confirmedZeroStockCount = Number(impSum["confirmed_zero_stock_count"] ?? 0);
  const blankStockCount = Number(impSum["blank_stock_count"] ?? 0);
  const isPartialNonSales =
    preview.update_scope === "stock_only" || preview.update_scope === "terms_only";

  const readiness = formatReadinessBadge(
    preview.readiness_status,
    preview.coverage_status,
    preview.observed_sales_days,
    preview.complete_months_count
  );

  const readinessBadgeTone =
    readiness.tone === "success"
      ? "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]"
      : readiness.tone === "info"
        ? "bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]"
        : readiness.tone === "warning"
          ? "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]"
          : "bg-[#F6F7F6] text-[#526058] border-[#E3E7E4]";

  const canRefreshPreview = commitError?.status === 409 || commitError?.status === 410;

  return (
    <section
      aria-label="Kiểm tra dữ liệu trước khi cập nhật"
      className="rounded-[14px] border border-[#E3E7E4] bg-[#FFFFFF] p-5 sm:p-6 space-y-5"
    >
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
            <ClipboardCheck className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
          </span>
          <div className="space-y-0.5">
            <h3 className="text-base sm:text-lg font-bold text-[#111C16]">
              Kiểm tra dữ liệu trước khi cập nhật
            </h3>
            <p className="text-xs sm:text-[13px] text-[#526058]">
              Hệ thống đã đọc xong các file của bạn ({formatPosSourceLabel(preview.pos_source, false)} ·{" "}
              {formatUpdateScopeLabel(preview.update_scope)}).
            </p>
          </div>
        </div>

        <span
          className={`px-2.5 py-1 rounded-[7px] border text-xs font-semibold ${readinessBadgeTone}`}
        >
          {readiness.label}
        </span>
      </div>

      {/* 4 Key Summary Tiles matching Import Review mockup */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-3.5 space-y-1">
          <p className="text-xs text-[#526058]">Mặt hàng</p>
          <p className="text-xl sm:text-2xl font-bold text-[#111C16] tnum">
            {preview.ready_skus_count}
          </p>
        </div>

        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-3.5 space-y-1">
          <p className="text-xs text-[#526058]">Hóa đơn mới</p>
          <p className="text-xl sm:text-2xl font-bold text-[#111C16] tnum">
            {isPartialNonSales ? "Giữ nguyên" : newInvoicesCount > 0 ? newInvoicesCount : newRowsCount}
          </p>
        </div>

        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-3.5 space-y-1">
          <p className="text-xs text-[#526058]">Dòng dữ liệu đã có</p>
          <p className="text-xl sm:text-2xl font-bold text-[#111C16] tnum">
            {duplicateRowsCount}
          </p>
        </div>

        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-3.5 space-y-1">
          <p className="text-xs text-[#526058]">Lịch sử bán hàng</p>
          <p className="text-xl sm:text-2xl font-bold text-[#111C16] tnum">
            {preview.observed_sales_days} ngày
          </p>
          <p className="text-[11px] text-[#6E7B73] tnum">
            {preview.complete_months_count > 0
              ? `${preview.complete_months_count} tháng đầy đủ`
              : "Chưa đủ 1 tháng tròn"}
          </p>
        </div>
      </div>

      {/* Metadata & Forecast Readiness Transparency Strip */}
      <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/50 px-4 py-3 space-y-1.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-[#111C16]">
            {preview.readiness_label || readiness.label}
          </span>
          <span className="text-[#526058] tnum">
            {preview.stock_date
              ? `Ngày chốt tồn: ${formatDateViShort(preview.stock_date)}`
              : "Chưa khai báo ngày chốt tồn"}
            {preview.branch ? ` · Chi nhánh: ${preview.branch}` : ""}
          </span>
        </div>
        <p className="text-[#526058] leading-relaxed">
          {readiness.coverageLabel} — {readiness.explanation}
        </p>
      </div>

      {/* Attention Items */}
      <div className="space-y-2.5 pt-1 border-t border-[#E3E7E4]">
        <h4 className="text-xs sm:text-[13px] font-semibold text-[#111C16]">
          Những thông tin cần kiểm tra
        </h4>

        {preview.blocking_conflicts.length > 0 && (
          <div
            role="alert"
            className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] p-3.5 space-y-1.5 text-xs text-[#991B1B]"
          >
            <div className="flex items-start gap-2 font-semibold">
              <AlertCircle className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5" aria-hidden="true" />
              <span>Có xung đột cần xử lý trước khi xác nhận</span>
            </div>
            <ul className="list-disc pl-6 space-y-1">
              {preview.blocking_conflicts.map((c, idx) => (
                <li key={idx}>{c.message}</li>
              ))}
            </ul>
          </div>
        )}

        {preview.will_pause_kiotviet_auto_sync && (
          <div className="rounded-[10px] border border-[#EFE0C4] bg-[#FFFBF2] px-3.5 py-2.5 flex items-start gap-2.5 text-xs text-[#7C3F0E]">
            <AlertTriangle className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <p className="font-semibold text-[#111C16]">
                Sẽ tạm dừng đồng bộ tự động KiotViet
              </p>
              <p className="mt-0.5 leading-relaxed">
                Cửa hàng đang bật tự động kéo dữ liệu KiotViet mỗi đêm. Khi xác nhận chuyển sang tệp{" "}
                <strong>{formatPosSourceLabel(preview.pos_source, false)}</strong>, hệ thống sẽ tạm
                dừng đồng bộ tự động để không ghi đè dữ liệu bạn vừa tải lên.
              </p>
            </div>
          </div>
        )}

        {preview.will_cleanup_demo_data && (
          <div className="rounded-[10px] border border-[#D4E6DC] bg-[#F5FAF7] px-3.5 py-2.5 flex items-start gap-2.5 text-xs text-[#334139]">
            <Info className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <p className="font-semibold text-[#111C16]">
                Sẽ chuyển từ cửa hàng mẫu sang dữ liệu thật
              </p>
              <p className="mt-0.5">
                Đơn nháp và cấu hình minh họa của cửa hàng mẫu sẽ được dọn sạch tự động khi bạn bấm
                Xác nhận cập nhật.
              </p>
            </div>
          </div>
        )}

        {duplicateRowsCount > 0 && (
          <div className="rounded-[10px] border border-[#D4E6DC] bg-[#F5FAF7] px-3.5 py-2.5 flex items-start gap-2.5 text-xs">
            <CheckCircle2 className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <p className="font-semibold text-[#111C16] tnum">
                {duplicateRowsCount} dòng dữ liệu đã được nhập trước đó
              </p>
              <p className="text-[#526058]">
                Hệ thống đã tự động lọc trùng và giữ nguyên lịch sử chính xác.
              </p>
            </div>
          </div>
        )}

        {(blankStockCount > 0 || confirmedZeroStockCount > 0) && (
          <div className="rounded-[10px] border border-[#D4E2DC] bg-[#F8FBF9] px-3.5 py-2.5 space-y-1 text-xs text-[#2B3B32]">
            <p className="font-semibold text-[#111C16]">
              Phân loại Tồn kho: Số 0 (hết hàng) và Ô trống (chưa rõ tồn)
            </p>
            {confirmedZeroStockCount > 0 && (
              <p className="tnum">
                • <strong className="text-[#C0362C]">Đã hết hàng (Tồn = 0):</strong>{" "}
                {confirmedZeroStockCount} mặt hàng — sẽ được ưu tiên gợi ý nhập.
              </p>
            )}
            {blankStockCount > 0 && (
              <p className="tnum">
                • <strong className="text-[#B45309]">Ô Tồn kho để trống:</strong> {blankStockCount}{" "}
                mặt hàng — hệ thống <strong>không</strong> tự điền 0 để tránh gợi ý nhập thừa; hãy
                điền số 0 nếu mặt hàng thực sự đã hết.
              </p>
            )}
          </div>
        )}

        {preview.warnings.length > 0 && (
          <div className="rounded-[10px] border border-[#EFE0C4] bg-[#FFFBF2] px-3.5 py-2.5 space-y-1.5 text-xs text-[#7C3F0E]">
            <div className="flex items-start gap-2 font-semibold text-[#111C16]">
              <AlertTriangle
                className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5"
                aria-hidden="true"
              />
              <span>Lưu ý từ quá trình đọc tệp</span>
            </div>
            <ul className="list-disc pl-6 space-y-1">
              {preview.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {preview.reconciliation_issues_count > 0 && (
          <div className="rounded-[10px] border border-[#EFE0C4] bg-[#FFFBF2] px-3.5 py-2.5 space-y-1.5 text-xs text-[#7C3F0E]">
            <p className="font-semibold text-[#111C16] tnum">
              {preview.reconciliation_issues_count} dòng cần kiểm tra thêm khi đối chiếu
            </p>
            <ul className="list-disc pl-5 space-y-0.5">
              {preview.reconciliation_issues_sample.slice(0, 5).map((iss, idx) => (
                <li key={idx}>{formatIssueEntry(iss)}</li>
              ))}
            </ul>
            {preview.reconciliation_issues_count > 5 && (
              <p className="text-[11px] text-[#526058]">
                Còn {preview.reconciliation_issues_count - 5} dòng khác — bấm &quot;Tải báo cáo kiểm
                tra&quot; để xem toàn bộ.
              </p>
            )}
          </div>
        )}

        {preview.blocking_conflicts.length === 0 &&
          preview.warnings.length === 0 &&
          preview.reconciliation_issues_count === 0 &&
          duplicateRowsCount === 0 && (
            <div className="rounded-[10px] border border-[#D4E6DC] bg-[#F5FAF7] px-3.5 py-2.5 flex items-center gap-2 text-xs text-[#0F7B4F] font-medium">
              <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>Dữ liệu sạch và khớp chuẩn — sẵn sàng đưa vào phân tích.</span>
            </div>
          )}
      </div>

      {/* Commit Error (including 409 Race / 410 Expiry) */}
      {commitError && (
        <div
          role="alert"
          className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] p-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs text-[#991B1B]"
        >
          <div className="flex items-start gap-2">
            <AlertCircle className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5" aria-hidden="true" />
            <span className="leading-relaxed">{commitError.message}</span>
          </div>
          {canRefreshPreview && (
            <button
              type="button"
              onClick={onRePreview}
              className="min-h-[34px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-[#C0362C] font-semibold inline-flex items-center gap-1.5 cursor-pointer shrink-0"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Kiểm tra lại dữ liệu</span>
            </button>
          )}
        </div>
      )}

      {/* Footer Actions */}
      <div className="pt-3 border-t border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={committing}
            onClick={onBack}
            className="min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-55 text-xs sm:text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>Quay lại</span>
          </button>

          <button
            type="button"
            disabled={downloadingReport}
            onClick={onDownloadReport}
            className="min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-55 text-xs sm:text-sm font-medium text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
          >
            {downloadingReport ? (
              <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F] shrink-0" aria-hidden="true" />
            ) : (
              <Download className="w-4 h-4 text-[#0F7B4F] shrink-0" aria-hidden="true" />
            )}
            <span>Tải báo cáo kiểm tra</span>
          </button>
        </div>

        <button
          type="button"
          disabled={!preview.can_commit || committing}
          aria-busy={committing}
          onClick={onCommit}
          className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-55 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer disabled:cursor-not-allowed"
        >
          {committing ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
              <span>Đang xác nhận cập nhật...</span>
            </>
          ) : (
            <>
              <Check className="w-4 h-4 shrink-0" strokeWidth={2.2} aria-hidden="true" />
              <span>Xác nhận cập nhật</span>
            </>
          )}
        </button>
      </div>
    </section>
  );
}

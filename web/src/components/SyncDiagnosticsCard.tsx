import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  Download,
  History,
  Search,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type { SyncDiagnosticsOut, SyncDiagnosticSkuOut } from "../lib/api";

export interface SyncDiagnosticsCardProps {
  diagnostics: SyncDiagnosticsOut | null | undefined;
  /** "compact" = concise progress strip inside KiotViet section; "full" = dedicated Data Quality Center */
  variant?: "compact" | "full";
  onViewDetails?: () => void;
  onResync12Months?: () => void;
  isSyncing?: boolean;
  canTriggerSync?: boolean;
}

type SkippedTab = "missing_cost" | "unsold";

function formatPctVi(ratio: number): string {
  const pct = Math.max(0, Math.min(100, ratio * 100));
  if (Math.abs(pct - Math.round(pct)) < 0.05) {
    return `${Math.round(pct)}%`;
  }
  return `${pct.toFixed(1).replace(".", ",")}%`;
}

function escapeCsvCell(value: string): string {
  const safe = String(value ?? "").replace(/\r?\n/g, " ");
  if (/[",]/.test(safe)) {
    return `"${safe.replace(/"/g, '""')}"`;
  }
  return safe;
}

function downloadSkippedCsv(
  rows: SyncDiagnosticSkuOut[],
  issueLabel: string,
  actionLabel: string,
  filename: string
): void {
  const header = ["Mã hàng", "Tên mặt hàng", "Vấn đề", "Hướng xử lý"];
  const lines = [
    header.map(escapeCsvCell).join(","),
    ...rows.map((r) =>
      [r.sku, r.product_name, issueLabel, actionLabel].map(escapeCsvCell).join(",")
    ),
  ];
  const blob = new Blob(["\uFEFF" + lines.join("\r\n")], {
    type: "text/csv;charset=utf-8;",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function SyncDiagnosticsCard({
  diagnostics,
  variant = "full",
  onViewDetails,
  onResync12Months,
  isSyncing = false,
  canTriggerSync = true,
}: SyncDiagnosticsCardProps) {
  const [activeTab, setActiveTab] = useState<SkippedTab>("missing_cost");
  const [searchQuery, setSearchQuery] = useState("");

  useEffect(() => {
    if (!diagnostics) {
      return;
    }
    if (
      activeTab === "missing_cost" &&
      diagnostics.skipped_missing_cost_count === 0 &&
      diagnostics.skipped_unsold_count > 0
    ) {
      setActiveTab("unsold");
    } else if (
      activeTab === "unsold" &&
      diagnostics.skipped_unsold_count === 0 &&
      diagnostics.skipped_missing_cost_count > 0
    ) {
      setActiveTab("missing_cost");
    }
  }, [
    diagnostics,
    diagnostics?.skipped_missing_cost_count,
    diagnostics?.skipped_unsold_count,
    activeTab,
  ]);

  const activeRows = useMemo(() => {
    if (!diagnostics) {
      return [];
    }
    const source =
      activeTab === "missing_cost"
        ? diagnostics.skipped_missing_cost_skus
        : diagnostics.skipped_unsold_skus;
    const q = searchQuery.trim().toLowerCase();
    if (!q) {
      return source;
    }
    return source.filter(
      (item) =>
        item.sku.toLowerCase().includes(q) || item.product_name.toLowerCase().includes(q)
    );
  }, [diagnostics, activeTab, searchQuery]);

  if (!diagnostics) {
    if (variant === "compact") {
      return null;
    }
    return (
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 text-center space-y-2">
        <p className="text-base font-semibold text-[#111C16]">
          Chưa có báo cáo chất lượng dữ liệu KiotViet
        </p>
        <p className="text-sm text-[#526058]">
          Hãy đồng bộ dữ liệu từ KiotViet để hệ thống kiểm tra độ đầy đủ giá vốn và lịch sử bán
          hàng của cửa hàng.
        </p>
      </section>
    );
  }

  const totalCatalog = Math.max(
    diagnostics.total_catalog_skus,
    diagnostics.synced_skus +
      diagnostics.skipped_missing_cost_count +
      diagnostics.skipped_unsold_count
  );
  const coverageRatio = totalCatalog > 0 ? diagnostics.synced_skus / totalCatalog : 1;
  const missingCostRatio =
    totalCatalog > 0 ? diagnostics.skipped_missing_cost_count / totalCatalog : 0;
  const coveragePctLabel = formatPctVi(coverageRatio);
  const hasMissingCost = diagnostics.skipped_missing_cost_count > 0;
  const hasSkippedSkus = hasMissingCost || diagnostics.skipped_unsold_count > 0;
  const showMlBadge = diagnostics.complete_months_count >= 6 || Boolean(diagnostics.ml_available);
  const syncWarnings: string[] = Array.isArray(diagnostics.sync_warnings)
    ? diagnostics.sync_warnings.filter((w) => typeof w === "string" && w.trim().length > 0)
    : [];
  if (
    syncWarnings.length === 0 &&
    diagnostics.incoming_po_sync_status &&
    diagnostics.incoming_po_sync_status !== "ok"
  ) {
    syncWarnings.push(
      "Nguồn phiếu nhập tạm từ KiotViet chưa đọc đầy đủ — số lượng Hàng đang về có thể còn thiếu."
    );
  }
  if (syncWarnings.length === 0 && diagnostics.data_truncated) {
    syncWarnings.push(
      "Một phần dữ liệu KiotViet chạm giới hạn phân trang — vui lòng đối chiếu lại tổng số liệu với KiotViet."
    );
  }
  const revSharePct =
    typeof diagnostics.analyzed_revenue_share_pct === "number" &&
    Number.isFinite(diagnostics.analyzed_revenue_share_pct)
      ? diagnostics.analyzed_revenue_share_pct
      : null;

  // COMPACT SUMMARY VARIANT (used inside Kết nối KiotViet section)
  if (variant === "compact") {
    return (
      <section
        aria-label="Tóm tắt chất lượng dữ liệu KiotViet"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-sm sm:text-base font-semibold text-[#111C16]">
            Chất lượng dữ liệu KiotViet
          </h3>
          <span className="text-xs sm:text-sm font-medium text-[#526058] tnum">
            <strong className="text-[#111C16] font-semibold">
              {diagnostics.synced_skus}/{totalCatalog}
            </strong>{" "}
            mặt hàng đang được phân tích ({coveragePctLabel}
            {revSharePct !== null ? ` · ${revSharePct.toFixed(1).replace(".", ",")}% doanh thu kỳ đồng bộ` : ""})
          </span>
        </div>

        {/* Dual-tone coverage progress bar */}
        <div
          className="h-2.5 w-full rounded-full bg-[#ECEFED] overflow-hidden flex"
          role="img"
          aria-label={`${coveragePctLabel} danh mục đang được phân tích`}
        >
          <div
            className="h-full bg-[#0F7B4F] transition-[width] duration-300"
            style={{ width: `${Math.round(coverageRatio * 1000) / 10}%` }}
          />
          {hasMissingCost && (
            <div
              className="h-full bg-[#D49B54] transition-[width] duration-300"
              style={{ width: `${Math.round(missingCostRatio * 1000) / 10}%` }}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm">
          {hasMissingCost ? (
            <span className="inline-flex items-center gap-2 font-medium text-[#B45309] tnum">
              <span className="w-2 h-2 rounded-full bg-[#D49B54] shrink-0" aria-hidden="true" />
              <span>{diagnostics.skipped_missing_cost_count} mặt hàng cần bổ sung giá vốn</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 font-medium text-[#0F7B4F]">
              <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Toàn bộ danh mục đã có đủ giá vốn để phân tích</span>
            </span>
          )}

          {onViewDetails && (
            <button
              type="button"
              onClick={onViewDetails}
              className="text-xs sm:text-sm font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1 cursor-pointer"
            >
              <span>Xem chi tiết</span>
              <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            </button>
          )}
        </div>

        {syncWarnings.length > 0 && (
          <div
            role="status"
            className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2 text-xs text-[#92400E] space-y-1"
          >
            {syncWarnings.map((warn, idx) => (
              <p key={idx} className="flex items-start gap-1.5 leading-relaxed">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#B45309]" strokeWidth={1.8} aria-hidden="true" />
                <span>{warn}</span>
              </p>
            ))}
          </div>
        )}
      </section>
    );
  }

  // FULL DATA QUALITY CENTER VARIANT (Dedicated Chất lượng dữ liệu section)
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const greenArc = circumference * coverageRatio;
  const amberArc = circumference * missingCostRatio;

  const currentIssueLabel =
    activeTab === "missing_cost" ? "Thiếu giá vốn trên KiotViet" : "Chưa phát sinh đơn bán";
  const currentActionLabel =
    activeTab === "missing_cost"
      ? "Cập nhật giá vốn > 0đ trên KiotViet rồi đồng bộ lại"
      : "Tự động phân tích khi có hóa đơn bán hàng";

  return (
    <div className="space-y-4">
      {/* Overview Card with Coverage Donut & Callout */}
      <section
        aria-label="Chất lượng dữ liệu cửa hàng"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
      >
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
          <div className="space-y-0.5">
            <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
              Chất lượng dữ liệu cửa hàng
            </h2>
            <p className="text-xs sm:text-sm text-[#526058]">
              Tỷ lệ mặt hàng trong danh mục KiotViet đủ điều kiện đưa vào dự báo và tối ưu nhập
              hàng.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {diagnostics.branch_name && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] text-xs font-medium text-[#111C16]">
                <Building2 className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.6} aria-hidden="true" />
                <span>{diagnostics.branch_name}</span>
              </span>
            )}
            {showMlBadge && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[#EBF4EF] border border-[#C6DFD2] text-xs font-semibold text-[#0F7B4F] tnum">
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span>{diagnostics.complete_months_count} tháng dữ liệu đầy đủ</span>
              </span>
            )}
          </div>
        </div>

        {/* Visual Donut + Legend */}
        {syncWarnings.length > 0 && (
          <div
            role="alert"
            className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-4 py-3 text-xs sm:text-[13px] text-[#92400E] space-y-1.5"
          >
            <p className="font-semibold text-[#B45309] flex items-center gap-1.5">
              <AlertTriangle className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Cảnh báo độ đầy đủ dữ liệu đồng bộ từ KiotViet</span>
            </p>
            <ul className="list-disc pl-5 space-y-1 leading-relaxed">
              {syncWarnings.map((warn, idx) => (
                <li key={idx}>{warn}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex flex-col sm:flex-row sm:items-center gap-6">
          <div className="relative w-[128px] h-[128px] shrink-0">
            <svg
              viewBox="0 0 128 128"
              className="w-full h-full -rotate-90"
              role="img"
              aria-label={`Tỷ lệ hàng đủ thông tin ${coveragePctLabel}`}
            >
              <circle
                cx="64"
                cy="64"
                r={radius}
                fill="none"
                stroke="#ECEFED"
                strokeWidth="10"
              />
              {amberArc > 0 && (
                <circle
                  cx="64"
                  cy="64"
                  r={radius}
                  fill="none"
                  stroke="#D49B54"
                  strokeWidth="10"
                  strokeDasharray={`${amberArc} ${circumference}`}
                  strokeDashoffset={-greenArc}
                />
              )}
              {greenArc > 0 && (
                <circle
                  cx="64"
                  cy="64"
                  r={radius}
                  fill="none"
                  stroke="#0F7B4F"
                  strokeWidth="10"
                  strokeDasharray={`${greenArc} ${circumference}`}
                />
              )}
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center text-center pointer-events-none px-4">
              <span className="text-lg font-bold text-[#111C16] tnum leading-none">
                {coveragePctLabel}
              </span>
              <span className="text-[10.5px] text-[#526058] mt-1 leading-tight">
                Được phân tích
              </span>
            </div>
          </div>

          <div className="space-y-3 flex-1 min-w-0">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="flex items-start gap-2.5">
                <span className="w-2.5 h-2.5 rounded-full bg-[#0F7B4F] mt-1.5 shrink-0" aria-hidden="true" />
                <div>
                  <p className="text-base font-semibold text-[#111C16] tnum leading-snug">
                    {diagnostics.synced_skus} mặt hàng
                  </p>
                  <p className="text-xs text-[#526058]">
                    Đang được phân tích &amp; dự báo
                    {revSharePct !== null
                      ? ` · bao phủ ${revSharePct.toFixed(1).replace(".", ",")}% doanh thu kỳ đồng bộ`
                      : ""}
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-2.5">
                <span className="w-2.5 h-2.5 rounded-full bg-[#D49B54] mt-1.5 shrink-0" aria-hidden="true" />
                <div>
                  <p className="text-base font-semibold text-[#111C16] tnum leading-snug">
                    {diagnostics.skipped_missing_cost_count} mặt hàng
                  </p>
                  <p className="text-xs text-[#526058]">Thiếu giá vốn trên KiotViet</p>
                </div>
              </div>
            </div>

            <p className="text-xs text-[#6E7B73] leading-relaxed">
              Tỷ lệ {coveragePctLabel} phản ánh mức độ đầy đủ dữ liệu danh mục KiotViet (
              {diagnostics.synced_skus}/{totalCatalog} mã), không phải độ chính xác của dự báo bán
              hàng.
            </p>
          </div>
        </div>

        {/* Secondary Metrics Row */}
        <div className="grid grid-cols-2 gap-4 pt-4 border-t border-[#E3E7E4]">
          <div>
            <p className="text-xs text-[#6E7B73]">Chưa có đơn bán</p>
            <p className="text-xl font-semibold text-[#111C16] tnum mt-0.5">
              {diagnostics.skipped_unsold_count}
            </p>
          </div>
          <div>
            <p className="text-xs text-[#6E7B73]">Hóa đơn hủy đã lọc</p>
            <p className="text-xl font-semibold text-[#111C16] tnum mt-0.5">
              {diagnostics.cancelled_invoices_excluded}
            </p>
          </div>
        </div>

        {/* Actionable Callout */}
        {hasMissingCost ? (
          <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="flex items-start gap-2.5 min-w-0">
              <AlertTriangle
                className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5"
                strokeWidth={1.9}
                aria-hidden="true"
              />
              <div className="space-y-0.5 min-w-0">
                <p className="text-sm font-semibold text-[#111C16] tnum">
                  Cần bổ sung giá vốn cho {diagnostics.skipped_missing_cost_count} mặt hàng
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Một phần danh mục cửa hàng chưa được sử dụng trong kết quả phân tích và lập kế
                  hoạch nhập hàng vì thiếu giá vốn.
                </p>
              </div>
            </div>

            {onResync12Months && canTriggerSync && (
              <button
                type="button"
                disabled={isSyncing}
                onClick={onResync12Months}
                className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center justify-center gap-1.5 shrink-0 cursor-pointer whitespace-nowrap"
              >
                <History className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>{isSyncing ? "Đang đồng bộ..." : "Đồng bộ lại lịch sử"}</span>
              </button>
            )}
          </div>
        ) : (
          <div className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] p-4 flex items-center gap-2.5 text-sm text-[#0F7B4F] font-medium">
            <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={2} aria-hidden="true" />
            <span>
              Toàn bộ mặt hàng trong danh mục KiotViet đều đã có giá vốn và đủ điều kiện phân tích.
            </span>
          </div>
        )}
      </section>

      {/* 4-Step Action Guide for Shop Owners (shown when missing cost SKUs exist) */}
      {hasMissingCost && (
        <section
          aria-label="Hướng dẫn bổ sung giá vốn trên KiotViet"
          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3"
        >
          <h3 className="text-sm font-semibold text-[#111C16]">
            Cách bổ sung giá vốn nhanh trong 4 bước
          </h3>
          <ol className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs sm:text-[13px]">
            {[
              {
                step: "1",
                title: "Mở KiotViet",
                desc: "Vào mục Hàng hóa → Danh mục trên phần mềm KiotViet.",
              },
              {
                step: "2",
                title: "Cập nhật giá vốn",
                desc: "Tìm các mã hàng bên dưới và nhập Giá vốn lớn hơn 0đ.",
              },
              {
                step: "3",
                title: "Lưu thay đổi",
                desc: "Lưu lại giá vốn hoặc tải danh sách mở bằng Excel bên dưới để giao nhân viên xử lý.",
              },
              {
                step: "4",
                title: "Đồng bộ lại lịch sử",
                desc: "Quay lại đây và bấm Đồng bộ lại lịch sử để đưa các mã này vào dự báo.",
              },
            ].map((item) => (
              <li
                key={item.step}
                className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-1"
              >
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-bold inline-flex items-center justify-center shrink-0 tnum">
                    {item.step}
                  </span>
                  <span className="font-semibold text-[#111C16]">{item.title}</span>
                </div>
                <p className="text-[#526058] leading-snug">{item.desc}</p>
              </li>
            ))}
          </ol>
        </section>
      )}

      {/* Searchable Actionable Table of Skipped SKUs */}
      {hasSkippedSkus && (
        <section
          aria-label="Danh sách mặt hàng cần xử lý dữ liệu"
          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
        >
          <div className="p-4 sm:p-5 border-b border-[#E3E7E4] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div
                role="tablist"
                aria-label="Phân loại mặt hàng cần xử lý"
                className="inline-flex flex-wrap gap-1 p-1 rounded-[10px] bg-[#ECEFED] border border-[#E3E7E4]"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "missing_cost"}
                  onClick={() => setActiveTab("missing_cost")}
                  className={`min-h-[34px] px-3 rounded-[8px] text-xs sm:text-sm transition-colors cursor-pointer tnum ${
                    activeTab === "missing_cost"
                      ? "bg-[#FFFFFF] text-[#111C16] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
                      : "text-[#526058] hover:text-[#111C16] font-medium"
                  }`}
                >
                  Thiếu giá vốn ({diagnostics.skipped_missing_cost_count})
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "unsold"}
                  onClick={() => setActiveTab("unsold")}
                  className={`min-h-[34px] px-3 rounded-[8px] text-xs sm:text-sm transition-colors cursor-pointer tnum ${
                    activeTab === "unsold"
                      ? "bg-[#FFFFFF] text-[#111C16] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
                      : "text-[#526058] hover:text-[#111C16] font-medium"
                  }`}
                >
                  Chưa phát sinh bán ({diagnostics.skipped_unsold_count})
                </button>
              </div>

              {activeRows.length > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    downloadSkippedCsv(
                      activeRows,
                      currentIssueLabel,
                      currentActionLabel,
                      activeTab === "missing_cost"
                        ? "kiotviet_mat_hang_thieu_gia_von.csv"
                        : "kiotviet_mat_hang_chua_ban.csv"
                    )
                  }
                  className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                  <span>Tải danh sách mở bằng Excel</span>
                </button>
              )}
            </div>

            <div className="relative">
              <Search
                className="w-4 h-4 text-[#6E7B73] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
                strokeWidth={1.6}
                aria-hidden="true"
              />
              <input
                type="text"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Tìm theo mã hàng hoặc tên mặt hàng..."
                aria-label="Tìm theo mã hàng hoặc tên mặt hàng"
                className="w-full min-h-[40px] pl-10 pr-9 rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73]"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  aria-label="Xóa tìm kiếm"
                  className="w-7 h-7 rounded-full hover:bg-[#ECEFED] text-[#526058] inline-flex items-center justify-center absolute right-2 top-1/2 -translate-y-1/2 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" strokeWidth={1.7} />
                </button>
              )}
            </div>
          </div>

          {activeRows.length === 0 ? (
            <p className="p-6 text-center text-sm text-[#526058]">
              {searchQuery
                ? `Không tìm thấy mặt hàng khớp với "${searchQuery}".`
                : activeTab === "missing_cost"
                  ? "Không có mặt hàng nào bị thiếu giá vốn."
                  : "Tất cả mặt hàng có giá vốn đều đã phát sinh đơn bán."}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-2.5 px-4 font-semibold whitespace-nowrap">Mã hàng</th>
                    <th className="py-2.5 px-4 font-semibold">Tên mặt hàng</th>
                    <th className="py-2.5 px-4 font-semibold whitespace-nowrap">Vấn đề</th>
                    <th className="py-2.5 px-4 font-semibold">Hướng xử lý</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {activeRows.map((item, idx) => (
                    <tr key={`${item.sku}-${idx}`} className="hover:bg-[#F6F7F6]/60">
                      <td className="py-2.5 px-4 font-medium whitespace-nowrap tnum text-[#526058]">
                        {item.sku}
                      </td>
                      <td className="py-2.5 px-4 font-medium leading-snug">{item.product_name}</td>
                      <td className="py-2.5 px-4 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-[6px] text-xs font-medium ${
                            activeTab === "missing_cost"
                              ? "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]"
                              : "bg-[#F6F7F6] text-[#526058] border border-[#E3E7E4]"
                          }`}
                        >
                          {activeTab === "missing_cost" ? "Thiếu giá vốn" : "Chưa có đơn bán"}
                        </span>
                      </td>
                      <td className="py-2.5 px-4 text-[#526058] leading-snug">
                        {currentActionLabel}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

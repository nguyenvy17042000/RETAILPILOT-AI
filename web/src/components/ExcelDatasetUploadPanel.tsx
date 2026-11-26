import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Archive,
  ArrowRight,
  Building2,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  Eye,
  FileSpreadsheet,
  Loader2,
  SlidersHorizontal,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type ChangeEvent } from "react";
import { Link } from "react-router-dom";

import {
  ApiError,
  downloadDatasetTemplate,
  downloadDatasetTemplateBundle,
  formatPosSourceLabel,
  inspectDatasetHeaders,
  uploadDatasetFiles,
  type DatasetTemplateKind,
  type DatasetUploadActionOut,
  type HeaderInspectOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";

const CORE_INVALIDATE_KEYS: readonly string[][] = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["uploads-list"],
  ["pos-sync-config"],
  ["store-onboarding"],
];

const POS_SOURCE_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "excel", label: "File Excel / CSV tự ghi (hoặc theo file mẫu)" },
  { value: "sapo", label: "Sapo (file xuất Excel / CSV)" },
  { value: "misa", label: "MISA eShop (file xuất Excel / CSV)" },
  { value: "sobanhang", label: "Sổ Bán Hàng / POS khác" },
  { value: "ipos", label: "iPOS" },
  { value: "kiotviet", label: "File xuất từ KiotViet" },
];

interface TemplateColumnDef {
  name: string;
  required: "required" | "recommended" | "optional";
}

interface TemplateSpec {
  kind: DatasetTemplateKind;
  title: string;
  requirementLabel: string;
  required: boolean;
  description: string;
  columns: TemplateColumnDef[];
  rows: (dMinus26: string, dMinus18: string, dMinus1: string, todayIso: string) => string[][];
}

function isoDateDaysAgo(daysAgo: number): string {
  const vnNow = new Date(Date.now() + 7 * 60 * 60 * 1000 - daysAgo * 86400 * 1000);
  const yyyy = vnNow.getUTCFullYear();
  const mm = String(vnNow.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(vnNow.getUTCDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}`;
}

const TEMPLATE_SPECS: readonly TemplateSpec[] = [
  {
    kind: "sales",
    title: "Lịch sử bán hàng",
    requirementLabel: "Bắt buộc",
    required: true,
    description: "Hóa đơn bán ra theo từng ngày để AI học tốc độ bán và xu hướng từng mặt hàng.",
    columns: [
      { name: "Ngày giao dịch", required: "required" },
      { name: "Số hóa đơn", required: "required" },
      { name: "Mã sản phẩm (SKU)", required: "required" },
      { name: "Tên sản phẩm", required: "required" },
      { name: "ĐVT", required: "required" },
      { name: "Số lượng", required: "required" },
      { name: "Đơn giá bán (VND)", required: "recommended" },
      { name: "Thành tiền (VND)", required: "required" },
      { name: "Giá vốn (VND)", required: "recommended" },
    ],
    rows: (d26, d18, d1) => [
      [d26, "HD001", "HH001", "Mì Hảo Hảo tôm chua cay (thùng 30 gói)", "Thùng", "5", "115.000", "575.000", "96.000"],
      [d18, "HD008", "VM002", "Sữa tươi Vinamilk 180ml (lốc 4 hộp)", "Lốc", "12", "34.000", "408.000", "28.500"],
      [d1, "HD021", "ST003", "Nước tăng lực Sting dâu (thùng 24 chai)", "Thùng", "6", "215.000", "1.290.000", "185.000"],
    ],
  },
  {
    kind: "stock",
    title: "Tồn kho hiện tại",
    requirementLabel: "Bắt buộc",
    required: true,
    description: "Số lượng hàng có thể bán ngay tại thời điểm kiểm kê để tính số ngày đủ bán.",
    columns: [
      { name: "Mã hàng", required: "required" },
      { name: "Tên hàng", required: "recommended" },
      { name: "Tồn kho hiện tại", required: "required" },
      { name: "ĐVT", required: "required" },
      { name: "Ngày chốt tồn", required: "recommended" },
      { name: "Chi nhánh", required: "optional" },
    ],
    rows: (_d26, _d18, _d1, todayIso) => [
      ["HH001", "Mì Hảo Hảo tôm chua cay (thùng 30 gói)", "4", "Thùng", todayIso, "Cửa hàng chính"],
      ["VM002", "Sữa tươi Vinamilk 180ml (lốc 4 hộp)", "6", "Lốc", todayIso, "Cửa hàng chính"],
      ["ST003", "Nước tăng lực Sting dâu (thùng 24 chai)", "3", "Thùng", todayIso, "Cửa hàng chính"],
    ],
  },
  {
    kind: "terms",
    title: "Giá nhập & Nhà cung cấp",
    requirementLabel: "Tùy chọn",
    required: false,
    description: "Giá nhập, quy cách kiện, MOQ và tên nhà cung cấp để gom đơn & tạo tin nhắn Zalo.",
    columns: [
      { name: "Mã hàng", required: "required" },
      { name: "ĐVT", required: "required" },
      { name: "Giá nhập hiện tại", required: "required" },
      { name: "Số ĐVT mỗi kiện", required: "required" },
      { name: "SL đặt tối thiểu", required: "required" },
      { name: "Nhà cung cấp", required: "recommended" },
      { name: "Thời gian giao (ngày)", required: "optional" },
    ],
    rows: () => [
      ["HH001", "Thùng", "96.000", "1", "2", "NPP Ánh Dương", "1"],
      ["VM002", "Lốc", "28.500", "12", "12", "NPP Sữa Việt", "2"],
      ["ST003", "Thùng", "185.000", "1", "2", "NPP Nước Giải Khát Minh Phát", "1"],
    ],
  },
];

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatIssueItem(issue: unknown): string {
  if (typeof issue === "string") {
    return issue;
  }
  if (issue && typeof issue === "object") {
    const rec = issue as Record<string, unknown>;
    const preferred = [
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

export interface ExcelDatasetUploadPanelProps {
  compact?: boolean;
  onUploadSuccess?: (res: DatasetUploadActionOut) => void;
}

export function ExcelDatasetUploadPanel({
  compact = false,
  onUploadSuccess,
}: ExcelDatasetUploadPanelProps) {
  const { subscription, isPendingActivation, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  const [previewKind, setPreviewKind] = useState<DatasetTemplateKind>("sales");
  const [previewExpanded, setPreviewExpanded] = useState<boolean>(!compact);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);

  const [posSource, setPosSource] = useState<string>("excel");
  const [branch, setBranch] = useState<string>("");
  const [stockDate, setStockDate] = useState<string>("");

  const [files, setFiles] = useState<Record<DatasetTemplateKind, File | null>>({
    sales: null,
    stock: null,
    terms: null,
  });
  const [inspecting, setInspecting] = useState<Record<DatasetTemplateKind, boolean>>({
    sales: false,
    stock: false,
    terms: false,
  });
  const [inspectResults, setInspectResults] = useState<
    Record<DatasetTemplateKind, HeaderInspectOut | null>
  >({
    sales: null,
    stock: null,
    terms: null,
  });
  const [inspectErrors, setInspectErrors] = useState<Record<DatasetTemplateKind, string | null>>({
    sales: null,
    stock: null,
    terms: null,
  });
  const [manualMappings, setManualMappings] = useState<
    Record<DatasetTemplateKind, Record<string, string>>
  >({
    sales: {},
    stock: {},
    terms: {},
  });
  const [mappingOpen, setMappingOpen] = useState<Record<DatasetTemplateKind, boolean>>({
    sales: false,
    stock: false,
    terms: false,
  });

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadResult, setUploadResult] = useState<DatasetUploadActionOut | null>(null);
  const [postUploadTrialState, setPostUploadTrialState] = useState<
    "none" | "activated" | "already_claimed"
  >("none");

  const inspectReqCounterRef = useRef<Record<DatasetTemplateKind, number>>({
    sales: 0,
    stock: 0,
    terms: 0,
  });

  const sampleDates = useMemo(() => {
    const d26 = isoDateDaysAgo(26);
    const d18 = isoDateDaysAgo(18);
    const d1 = isoDateDaysAgo(1);
    const todayIso = isoDateDaysAgo(0);
    return { d26, d18, d1, todayIso };
  }, []);

  const activePreviewSpec =
    TEMPLATE_SPECS.find((spec) => spec.kind === previewKind) ?? TEMPLATE_SPECS[0];
  const activePreviewRows = activePreviewSpec.rows(
    sampleDates.d26,
    sampleDates.d18,
    sampleDates.d1,
    sampleDates.todayIso
  );

  const runInspectForKind = async (
    kind: DatasetTemplateKind,
    file: File,
    sourceValue: string
  ) => {
    const reqId = ++inspectReqCounterRef.current[kind];
    setInspecting((prev) => ({ ...prev, [kind]: true }));
    setInspectErrors((prev) => ({ ...prev, [kind]: null }));
    try {
      const res = await inspectDatasetHeaders(file, kind, sourceValue);
      if (inspectReqCounterRef.current[kind] !== reqId) {
        return;
      }
      setInspectResults((prev) => ({ ...prev, [kind]: res }));
      const initialMap: Record<string, string> = {};
      for (const [target, col] of Object.entries(res.detected_mapping || {})) {
        if (col) {
          initialMap[target] = col;
        }
      }
      setManualMappings((prev) => ({ ...prev, [kind]: initialMap }));
      setMappingOpen((prev) => ({ ...prev, [kind]: res.needs_mapping }));
    } catch (err) {
      if (inspectReqCounterRef.current[kind] !== reqId) {
        return;
      }
      const message =
        err instanceof ApiError
          ? err.detail
          : "Không thể đọc tiêu đề cột từ tệp này. Vui lòng kiểm tra định dạng .xlsx hoặc .csv.";
      setInspectResults((prev) => ({ ...prev, [kind]: null }));
      setInspectErrors((prev) => ({ ...prev, [kind]: message }));
      setMappingOpen((prev) => ({ ...prev, [kind]: false }));
    } finally {
      if (inspectReqCounterRef.current[kind] === reqId) {
        setInspecting((prev) => ({ ...prev, [kind]: false }));
      }
    }
  };

  useEffect(() => {
    const kinds: DatasetTemplateKind[] = ["sales", "stock", "terms"];
    for (const kind of kinds) {
      const f = files[kind];
      if (f) {
        void runInspectForKind(kind, f, posSource);
      }
    }
    // Re-inspect selected files whenever posSource changes cleanly.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [posSource]);

  const handleDownloadSingleTemplate = async (kind: DatasetTemplateKind, label: string) => {
    if (downloadingKey) {
      return;
    }
    setDownloadingKey(kind);
    try {
      await downloadDatasetTemplate(kind);
      notify.success("Đã tải file mẫu", `Đã tải xuống mẫu ${label} (.xlsx).`, {
        dedupeKey: `tpl-${kind}`,
      });
    } catch (err) {
      const message =
        err instanceof ApiError ? err.detail : "Chưa thể tải file mẫu lúc này. Vui lòng thử lại.";
      notify.error("Không tải được file mẫu", message, { dedupeKey: `tpl-err-${kind}` });
    } finally {
      setDownloadingKey(null);
    }
  };

  const handleDownloadBundle = async () => {
    if (downloadingKey) {
      return;
    }
    setDownloadingKey("bundle");
    try {
      await downloadDatasetTemplateBundle();
      notify.success(
        "Đã tải trọn bộ file mẫu",
        "Bộ 3 file Excel mẫu và hướng dẫn nhanh đã được tải về máy.",
        { dedupeKey: "tpl-bundle" }
      );
    } catch (err) {
      const message =
        err instanceof ApiError ? err.detail : "Chưa thể tải bộ file mẫu lúc này. Vui lòng thử lại.";
      notify.error("Không tải được bộ file mẫu", message, { dedupeKey: "tpl-bundle-err" });
    } finally {
      setDownloadingKey(null);
    }
  };

  const handleFileChange = (kind: DatasetTemplateKind, event: ChangeEvent<HTMLInputElement>) => {
    const picked = event.target.files?.[0] ?? null;
    event.target.value = "";
    if (!picked) {
      return;
    }
    setUploadError(null);
    setUploadResult(null);
    setFiles((prev) => ({ ...prev, [kind]: picked }));
    void runInspectForKind(kind, picked, posSource);
  };

  const handleClearFile = (kind: DatasetTemplateKind) => {
    inspectReqCounterRef.current[kind] += 1;
    setFiles((prev) => ({ ...prev, [kind]: null }));
    setInspecting((prev) => ({ ...prev, [kind]: false }));
    setInspectResults((prev) => ({ ...prev, [kind]: null }));
    setInspectErrors((prev) => ({ ...prev, [kind]: null }));
    setManualMappings((prev) => ({ ...prev, [kind]: {} }));
    setMappingOpen((prev) => ({ ...prev, [kind]: false }));
    setUploadError(null);
    setUploadResult(null);
  };

  const handleMappingChange = (kind: DatasetTemplateKind, targetField: string, columnName: string) => {
    setManualMappings((prev) => {
      const nextKind = { ...prev[kind] };
      if (columnName) {
        nextKind[targetField] = columnName;
      } else {
        delete nextKind[targetField];
      }
      return { ...prev, [kind]: nextKind };
    });
  };

  const unresolvedRequiredFieldsFor = (kind: DatasetTemplateKind): string[] => {
    const res = inspectResults[kind];
    if (!files[kind] || !res) {
      return [];
    }
    const reqTargets = Object.keys(res.required_field_labels || {});
    const mapForKind = manualMappings[kind] || {};
    return reqTargets.filter((target) => !mapForKind[target]);
  };

  const hasAnyInspecting = inspecting.sales || inspecting.stock || inspecting.terms;
  const hasAnyInspectError = Boolean(inspectErrors.sales || inspectErrors.stock || inspectErrors.terms);
  const unresolvedSales = unresolvedRequiredFieldsFor("sales");
  const unresolvedStock = unresolvedRequiredFieldsFor("stock");
  const unresolvedTerms = unresolvedRequiredFieldsFor("terms");
  const hasUnresolvedMappings =
    unresolvedSales.length > 0 || unresolvedStock.length > 0 || unresolvedTerms.length > 0;

  const canSubmit =
    Boolean(files.sales && files.stock) &&
    !hasAnyInspecting &&
    !hasAnyInspectError &&
    !hasUnresolvedMappings &&
    !uploading;

  const handleUploadSubmit = async () => {
    if (!files.sales || !files.stock || !canSubmit) {
      return;
    }
    setUploading(true);
    setUploadError(null);
    setUploadResult(null);
    setPostUploadTrialState("none");

    const wasPendingBefore =
      isPendingActivation || subscription?.status === "pending_activation";

    const columnMappings: Record<string, Record<string, string>> = {};
    (["sales", "stock", "terms"] as const).forEach((kind) => {
      if (files[kind] && Object.keys(manualMappings[kind]).length > 0) {
        columnMappings[kind] = manualMappings[kind];
      }
    });

    try {
      const res = await uploadDatasetFiles({
        salesFile: files.sales,
        stockFile: files.stock,
        termsFile: files.terms,
        posSource,
        branch,
        stockDate,
        columnMappings: Object.keys(columnMappings).length > 0 ? columnMappings : undefined,
      });

      setUploadResult(res);
      const refreshedMe = await refreshMe();
      await Promise.all(
        CORE_INVALIDATE_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );

      if (res.status === "ready") {
        const nextStatus = refreshedMe?.subscription?.status;
        if (wasPendingBefore && nextStatus === "trialing") {
          setPostUploadTrialState("activated");
        } else if (nextStatus === "expired") {
          setPostUploadTrialState("already_claimed");
        }
        notify.success(
          "Phân tích dữ liệu hoàn tất",
          `Đã phân tích thành công ${res.ready_skus_count} mặt hàng từ ${formatPosSourceLabel(posSource, false)}.`,
          { dedupeKey: "excel-upload-success" }
        );
        onUploadSuccess?.(res);
      } else {
        notify.warning(
          "Dữ liệu cần kiểm tra thêm",
          "Tệp đã được đọc nhưng có sai lệch cần đối chiếu giữa hóa đơn bán và tồn kho.",
          { dedupeKey: "excel-upload-needs-fix" }
        );
      }
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể tải tệp lên lúc này. Vui lòng kiểm tra lại định dạng và thử lại.";
      setUploadError(message);
      notify.error("Không thể tải tệp dữ liệu", message, {
        dedupeKey: "excel-upload-error",
      });
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* STEP 1: Sample Templates + Interactive Preview */}
      <section aria-label="Tải file mẫu chuẩn" className="space-y-3.5">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="space-y-0.5 min-w-0">
            <h2 className="text-sm sm:text-[15px] font-semibold text-[#111C16]">
              Bước 1 · Xem &amp; tải bộ file mẫu chuẩn
            </h2>
            <p className="text-xs text-[#526058] leading-relaxed">
              Điền dữ liệu vào 3 file mẫu dưới đây, hoặc tải thẳng file xuất Excel / CSV từ Sapo,
              MISA eShop, Sổ Bán Hàng, iPOS hay KiotViet.
            </p>
          </div>
          <button
            type="button"
            disabled={downloadingKey !== null}
            onClick={() => void handleDownloadBundle()}
            className="min-h-[38px] px-3.5 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer shrink-0 whitespace-nowrap"
          >
            {downloadingKey === "bundle" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
            ) : (
              <Archive className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            )}
            <span>Tải trọn bộ 3 file mẫu (.zip)</span>
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {TEMPLATE_SPECS.map((spec) => {
            const isPreviewActive = previewExpanded && previewKind === spec.kind;
            return (
              <div
                key={spec.kind}
                className={`rounded-[12px] border p-3.5 flex flex-col justify-between gap-3 transition-colors ${
                  isPreviewActive
                    ? "border-[#0F7B4F] bg-[#F5FAF7]"
                    : "border-[#E3E7E4] bg-[#F6F7F6]/70"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-[13px] font-semibold text-[#111C16] flex items-start gap-1.5 leading-snug">
                      <FileSpreadsheet
                        className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                        strokeWidth={1.6}
                        aria-hidden="true"
                      />
                      <span>{spec.title}</span>
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-[6px] text-[11px] font-semibold shrink-0 whitespace-nowrap ${
                        spec.required
                          ? "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]"
                          : "bg-[#FFFFFF] text-[#526058] border border-[#E3E7E4]"
                      }`}
                    >
                      {spec.requirementLabel}
                    </span>
                  </div>
                  <p className="text-xs text-[#526058] leading-relaxed">{spec.description}</p>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={downloadingKey !== null}
                    onClick={() => void handleDownloadSingleTemplate(spec.kind, spec.title)}
                    aria-label={`Tải mẫu ${spec.title}`}
                    className="flex-1 min-h-[34px] px-2 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-60 text-[#111C16] text-xs font-semibold inline-flex items-center justify-center gap-1 whitespace-nowrap transition-colors cursor-pointer"
                  >
                    {downloadingKey === spec.kind ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
                    ) : (
                      <Download className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    )}
                    <span>Tải mẫu .xlsx</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPreviewKind(spec.kind);
                      setPreviewExpanded(true);
                    }}
                    aria-label={`Xem cột mẫu ${spec.title}`}
                    className={`min-h-[34px] px-2.5 rounded-[8px] border text-xs font-medium inline-flex items-center justify-center gap-1 whitespace-nowrap transition-colors cursor-pointer shrink-0 ${
                      isPreviewActive
                        ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                        : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#526058]"
                    }`}
                  >
                    <Eye className="w-3.5 h-3.5 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                    <span>Xem cột</span>
                  </button>
                </div>
              </div>
            );
          })}
        </div>

        {/* Interactive Column & Sample Rows Preview */}
        <div className="rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden">
          <div className="px-4 py-2.5 bg-[#F6F7F6] border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Xem trước cấu trúc các file mẫu">
              {TEMPLATE_SPECS.map((spec) => {
                const selected = previewKind === spec.kind;
                return (
                  <button
                    key={spec.kind}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => {
                      setPreviewKind(spec.kind);
                      setPreviewExpanded(true);
                    }}
                    className={`min-h-[30px] px-2.5 rounded-[7px] text-xs font-semibold transition-colors cursor-pointer ${
                      selected
                        ? "bg-[#0F7B4F] text-[#FFFFFF]"
                        : "bg-[#FFFFFF] border border-[#E3E7E4] text-[#526058] hover:text-[#111C16]"
                    }`}
                  >
                    {spec.title}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => setPreviewExpanded((prev) => !prev)}
              aria-expanded={previewExpanded}
              className="text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1 cursor-pointer"
            >
              <span>{previewExpanded ? "Thu gọn bảng mẫu" : "Mở xem trước bảng mẫu"}</span>
              {previewExpanded ? (
                <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>
          </div>

          {previewExpanded && (
            <div className="p-3.5 space-y-2.5">
              <div className="overflow-x-auto border border-[#E3E7E4] rounded-[9px]">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4]">
                      {activePreviewSpec.columns.map((col) => (
                        <th
                          key={col.name}
                          className="py-2 px-3 font-semibold text-[#111C16] whitespace-nowrap align-top"
                        >
                          <div className="space-y-1">
                            <span>{col.name}</span>
                            <div>
                              <span
                                className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                                  col.required === "required"
                                    ? "bg-[#EBF4EF] text-[#0F7B4F]"
                                    : "bg-[#EAEFED] text-[#526058]"
                                }`}
                              >
                                {col.required === "required"
                                  ? "Bắt buộc"
                                  : col.required === "recommended"
                                    ? "Khuyến nghị"
                                    : "Tùy chọn"}
                              </span>
                            </div>
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                    {activePreviewRows.map((row, rIdx) => (
                      <tr key={rIdx} className="hover:bg-[#F6F7F6]/60">
                        {row.map((cellVal, cIdx) => (
                          <td
                            key={cIdx}
                            className="py-2 px-3 whitespace-nowrap tnum text-[#334139]"
                          >
                            {cellVal}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-[#526058] leading-relaxed">
                Mỗi file mẫu tải về đều có sẵn 6 mặt hàng tạp hóa đồng bộ cùng 1 sheet{" "}
                <strong>Hướng dẫn</strong> chi tiết. Lưu ý: <strong>Mã hàng</strong> và{" "}
                <strong>ĐVT</strong> cần khớp nhau giữa các file.
              </p>
            </div>
          )}
        </div>
      </section>

      {/* STEP 2: POS Source & File Pickers + Auto Header Inspection */}
      <section aria-label="Chọn nguồn và tải tệp dữ liệu" className="space-y-4">
        <div className="space-y-0.5">
          <h2 className="text-sm sm:text-[15px] font-semibold text-[#111C16]">
            Bước 2 · Chọn nguồn phần mềm &amp; tải tệp lên (.xlsx / .csv)
          </h2>
          <p className="text-xs text-[#526058]">
            Giới hạn tối đa 20MB mỗi tệp. Nếu dùng file <code>.xls</code> cũ, hãy mở bằng Excel và
            chọn <strong>Lưu dưới dạng (.xlsx)</strong> trước khi tải lên.
          </p>
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor={`${idPrefix}-pos-source`}
            className="block text-[13px] font-semibold text-[#111C16]"
          >
            Nguồn tệp dữ liệu của bạn
          </label>
          <select
            id={`${idPrefix}-pos-source`}
            value={posSource}
            onChange={(e) => {
              setPosSource(e.target.value);
              setUploadError(null);
            }}
            className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none"
          >
            {POS_SOURCE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {/* 3 File Pickers with Header Inspection & Column Mapping */}
        <div className="space-y-3">
          {TEMPLATE_SPECS.map((spec) => {
            const selectedFile = files[spec.kind];
            const isBusy = inspecting[spec.kind];
            const inspectErr = inspectErrors[spec.kind];
            const inspectRes = inspectResults[spec.kind];
            const unresolved = unresolvedRequiredFieldsFor(spec.kind);
            const allTargetKeys = inspectRes
              ? Object.keys({
                  ...(inspectRes.required_field_labels || {}),
                  ...(inspectRes.detected_mapping || {}),
                })
              : [];

            return (
              <div
                key={spec.kind}
                className="rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] p-4 space-y-3"
              >
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
                  <div className="space-y-0.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13px] font-semibold text-[#111C16]">
                        {spec.kind === "sales"
                          ? "1. File lịch sử bán hàng"
                          : spec.kind === "stock"
                            ? "2. File tồn kho hiện tại"
                            : "3. File giá nhập & nhà cung cấp"}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-[6px] text-[11px] font-semibold ${
                          spec.required
                            ? "bg-[#EBF4EF] text-[#0F7B4F]"
                            : "bg-[#F6F7F6] text-[#526058]"
                        }`}
                      >
                        {spec.requirementLabel}
                      </span>
                    </div>
                    {selectedFile ? (
                      <p className="text-xs text-[#0F7B4F] font-medium truncate">
                        {selectedFile.name} ·{" "}
                        <span className="tnum text-[#526058]">
                          {formatFileSize(selectedFile.size)}
                        </span>
                      </p>
                    ) : (
                      <p className="text-xs text-[#6E7B73]">
                        Chưa chọn tệp (.xlsx hoặc .csv)
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <label
                      htmlFor={`${idPrefix}-file-${spec.kind}`}
                      className="min-h-[36px] px-3.5 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer transition-colors"
                    >
                      <Upload className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      <span>{selectedFile ? "Đổi tệp khác" : "Chọn tệp (.xlsx / .csv)"}</span>
                    </label>
                    <input
                      id={`${idPrefix}-file-${spec.kind}`}
                      type="file"
                      accept=".xlsx,.csv"
                      className="sr-only"
                      onChange={(e) => handleFileChange(spec.kind, e)}
                    />
                    {selectedFile && (
                      <button
                        type="button"
                        onClick={() => handleClearFile(spec.kind)}
                        aria-label={`Bỏ chọn tệp ${spec.title}`}
                        className="min-h-[36px] w-9 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:text-[#C0362C] text-[#526058] inline-flex items-center justify-center cursor-pointer transition-colors"
                      >
                        <X className="w-4 h-4" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>

                {/* Inspection Feedback */}
                {isBusy && (
                  <div className="flex items-center gap-2 text-xs text-[#526058]">
                    <Loader2 className="w-3.5 h-3.5 animate-spin text-[#0F7B4F]" aria-hidden="true" />
                    <span>Đang kiểm tra tiêu đề cột trong tệp...</span>
                  </div>
                )}

                {inspectErr && (
                  <div
                    role="alert"
                    className="rounded-[9px] bg-[#FEF2F2] border border-[#FECACA] px-3 py-2 text-xs text-[#991B1B] flex items-start gap-2"
                  >
                    <AlertCircle className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5" aria-hidden="true" />
                    <span>{inspectErr}</span>
                  </div>
                )}

                {inspectRes && !inspectErr && !isBusy && (
                  <div className="space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      {unresolved.length === 0 ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0F7B4F]">
                          <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                          <span>
                            Đã khớp đủ cột chuẩn ({inspectRes.columns.length} cột đọc được)
                          </span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#B45309]">
                          <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                          <span>
                            Cần ghép thêm {unresolved.length} cột bắt buộc từ tệp của bạn
                          </span>
                        </span>
                      )}

                      <button
                        type="button"
                        onClick={() =>
                          setMappingOpen((prev) => ({
                            ...prev,
                            [spec.kind]: !prev[spec.kind],
                          }))
                        }
                        className="text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1 cursor-pointer"
                      >
                        <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>{mappingOpen[spec.kind] ? "Ẩn ghép cột" : "Chỉnh ghép cột"}</span>
                      </button>
                    </div>

                    {mappingOpen[spec.kind] && (
                      <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-2.5">
                        <p className="text-xs text-[#526058]">
                          Chọn cột trong tệp <strong>{inspectRes.filename}</strong> tương ứng với
                          từng trường của RetailPilot AI:
                        </p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                          {allTargetKeys.map((target) => {
                            const reqLabel = inspectRes.required_field_labels?.[target];
                            const isReq = Boolean(reqLabel);
                            const currentVal = manualMappings[spec.kind]?.[target] ?? "";
                            const missingThis = isReq && !currentVal;
                            return (
                              <div key={target} className="space-y-1">
                                <label
                                  htmlFor={`${idPrefix}-map-${spec.kind}-${target}`}
                                  className="block text-[11px] font-semibold text-[#111C16]"
                                >
                                  {reqLabel || target}{" "}
                                  {isReq && <span className="text-[#C0362C]">*</span>}
                                </label>
                                <select
                                  id={`${idPrefix}-map-${spec.kind}-${target}`}
                                  value={currentVal}
                                  onChange={(e) =>
                                    handleMappingChange(spec.kind, target, e.target.value)
                                  }
                                  className={`w-full min-h-[34px] px-2.5 rounded-[8px] border text-xs bg-[#FFFFFF] focus:outline-none ${
                                    missingThis
                                      ? "border-[#D97706] text-[#9A4A0B]"
                                      : "border-[#E3E7E4] text-[#111C16] focus:border-[#0F7B4F]"
                                  }`}
                                >
                                  <option value="">-- Chọn cột tương ứng --</option>
                                  {inspectRes.columns.map((col) => (
                                    <option key={col} value={col}>
                                      {col}
                                    </option>
                                  ))}
                                </select>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Optional Branch & Stock Date */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-branch`}
              className="flex items-center gap-1.5 text-xs font-semibold text-[#111C16]"
            >
              <Building2 className="w-3.5 h-3.5 text-[#0F7B4F]" aria-hidden="true" />
              <span>Tên chi nhánh (tùy chọn)</span>
            </label>
            <input
              id={`${idPrefix}-branch`}
              type="text"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder="Ví dụ: Cửa hàng chính"
              className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#0F7B4F] focus:outline-none"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-stock-date`}
              className="flex items-center gap-1.5 text-xs font-semibold text-[#111C16]"
            >
              <Calendar className="w-3.5 h-3.5 text-[#0F7B4F]" aria-hidden="true" />
              <span>Ngày chốt tồn kho (tùy chọn)</span>
            </label>
            <input
              id={`${idPrefix}-stock-date`}
              type="date"
              value={stockDate}
              onChange={(e) => setStockDate(e.target.value)}
              className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] focus:border-[#0F7B4F] focus:outline-none"
            />
          </div>
        </div>
      </section>

      {/* STEP 3: Errors / Results / Submit Action */}
      {uploadError && (
        <div
          role="alert"
          className="rounded-[12px] border border-[#FECACA] bg-[#FEF2F2] p-4 flex items-start gap-2.5 text-xs sm:text-[13px] text-[#991B1B]"
        >
          <AlertCircle className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5" aria-hidden="true" />
          <span>{uploadError}</span>
        </div>
      )}

      {uploadResult && uploadResult.status === "ready" && (
        <div className="rounded-[12px] border border-[#C6DFD2] bg-[#EBF4EF] p-4 space-y-3.5">
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="w-5 h-5 text-[#0F7B4F] shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-1 min-w-0">
              <p className="text-sm font-semibold text-[#111C16]">
                Phân tích dữ liệu hoàn tất —{" "}
                <span className="text-[#0F7B4F] tnum">{uploadResult.ready_skus_count}</span> mặt hàng
                sẵn sàng
              </p>
              <p className="text-xs text-[#334139] leading-relaxed">
                Nguồn: <strong>{formatPosSourceLabel(uploadResult.pos_source, false)}</strong>
                {uploadResult.branch ? ` · Chi nhánh: ${uploadResult.branch}` : ""}
                {uploadResult.stock_date ? ` · Chốt tồn: ${uploadResult.stock_date}` : ""}
              </p>
            </div>
          </div>

          {postUploadTrialState === "activated" && (
            <div className="rounded-[9px] bg-[#FFFFFF] border border-[#C6DFD2] px-3.5 py-2.5 flex items-center gap-2 text-xs text-[#111C16]">
              <Sparkles className="w-4 h-4 text-[#0F7B4F] shrink-0" aria-hidden="true" />
              <span>
                Gói dùng thử miễn phí <strong>14 ngày</strong> đã chính thức kích hoạt cho cửa hàng
                của bạn.
              </span>
            </div>
          )}

          {uploadResult.warnings_json && uploadResult.warnings_json.length > 0 && (
            <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 space-y-1 text-xs text-[#7C3F0E]">
              <p className="font-semibold">Lưu ý chất lượng dữ liệu:</p>
              <ul className="list-disc pl-4 space-y-0.5">
                {uploadResult.warnings_json.slice(0, 4).map((w, idx) => (
                  <li key={idx}>{formatIssueItem(w)}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
            <Link
              to="/app"
              className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors"
            >
              <span>Xem kết quả phân tích</span>
              <ArrowRight className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            </Link>
            <Link
              to="/app/orders"
              className="min-h-[40px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#F5FAF7] text-[#0F7B4F] text-xs sm:text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors"
            >
              <span>Lập đơn nhập hàng</span>
            </Link>
          </div>
        </div>
      )}

      {uploadResult && uploadResult.status !== "ready" && (
        <div
          role="alert"
          className="rounded-[12px] border border-[#EFE0C4] bg-[#FFFBF2] p-4 space-y-2 text-xs sm:text-[13px] text-[#7C3F0E]"
        >
          <div className="flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-1">
              <p className="font-semibold text-[#111C16]">
                Dữ liệu chưa khớp để đưa vào phân tích
              </p>
              <p className="text-xs text-[#526058]">
                Vui lòng kiểm tra các điểm dưới đây và tải lại tệp đã sửa (dữ liệu đang dùng trước
                đó của cửa hàng vẫn được giữ nguyên an toàn):
              </p>
            </div>
          </div>
          <ul className="list-disc pl-6 space-y-1 text-xs">
            {(uploadResult.warnings_json || []).map((w, i) => (
              <li key={`w-${i}`}>{formatIssueItem(w)}</li>
            ))}
            {(uploadResult.reconciliation_issues_json || []).slice(0, 6).map((iss, i) => (
              <li key={`i-${i}`}>{formatIssueItem(iss)}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-2">
        <button
          type="button"
          disabled={!canSubmit}
          aria-busy={uploading}
          onClick={() => void handleUploadSubmit()}
          className="w-full min-h-[46px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-55 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer disabled:cursor-not-allowed"
        >
          {uploading ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
              <span>Đang tải lên &amp; phân tích dữ liệu...</span>
            </>
          ) : (
            <>
              <Check className="w-4 h-4 shrink-0" strokeWidth={2} aria-hidden="true" />
              <span>Tải lên &amp; Phân tích dữ liệu</span>
            </>
          )}
        </button>

        {!files.sales || !files.stock ? (
          <p className="text-center text-xs text-[#6E7B73]">
            Vui lòng chọn đủ 2 tệp bắt buộc: <strong>Lịch sử bán hàng</strong> và{" "}
            <strong>Tồn kho hiện tại</strong>.
          </p>
        ) : hasUnresolvedMappings ? (
          <p className="text-center text-xs text-[#B45309] font-medium">
            Vui lòng ghép đủ các cột có dấu (*) trước khi tải lên phân tích.
          </p>
        ) : null}
      </div>
    </div>
  );
}

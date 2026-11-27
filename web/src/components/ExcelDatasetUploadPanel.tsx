import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Archive,
  ArrowLeft,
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
  commitDatasetPreview,
  downloadDatasetTemplate,
  downloadDatasetTemplateBundle,
  downloadPreviewReport,
  formatPosSourceLabel,
  inspectDatasetHeaders,
  previewDatasetImport,
  type DatasetImportMode,
  type DatasetTemplateKind,
  type DatasetUpdateScope,
  type DatasetUploadActionOut,
  type HeaderInspectOut,
  type ImportPreviewOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { ImportReviewStep } from "./ImportReviewStep";

const CORE_INVALIDATE_KEYS: readonly string[][] = [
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

const POS_SOURCE_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "kiotviet", label: "KiotViet" },
  { value: "sapo", label: "Sapo" },
  { value: "misa", label: "MISA eShop" },
  { value: "sobanhang", label: "Sổ Bán Hàng" },
  { value: "ipos", label: "iPOS" },
  { value: "excel", label: "Excel / Phần mềm khác" },
];

const UPDATE_SCOPE_OPTIONS: readonly {
  value: DatasetUpdateScope;
  label: string;
  hint: string;
}[] = [
  {
    value: "all",
    label: "Trọn bộ (Hóa đơn + Tồn kho)",
    hint: "Tải hóa đơn bán hàng & tồn kho hiện tại",
  },
  {
    value: "stock_only",
    label: "Chỉ cập nhật tồn kho hôm nay",
    hint: "Giữ nguyên lịch sử bán hàng đã có",
  },
  {
    value: "sales_only",
    label: "Chỉ thêm hóa đơn mới",
    hint: "Giữ nguyên tồn kho & ngày chốt tồn hiện tại",
  },
  {
    value: "terms_only",
    label: "Chỉ cập nhật điều kiện nhập",
    hint: "Cập nhật giá nhập, quy cách kiện, mức đặt tối thiểu & nhà cung cấp",
  },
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
    description: "Giá nhập, quy cách kiện, mức đặt tối thiểu và tên nhà cung cấp để gom đơn & tạo tin nhắn Zalo.",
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

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `imp-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function normalizeSourceFamily(source: string | null | undefined): string {
  const s = (source || "").trim().toLowerCase();
  if (!s || s === "standard" || s === "other" || s === "excel") {
    return "excel";
  }
  return s;
}

export interface ExcelDatasetUploadPanelProps {
  compact?: boolean;
  initialScope?: DatasetUpdateScope;
  initialSource?: string;
  onUploadSuccess?: (res: DatasetUploadActionOut) => void;
}

export function ExcelDatasetUploadPanel({
  compact = false,
  initialScope = "all",
  initialSource,
  onUploadSuccess,
}: ExcelDatasetUploadPanelProps) {
  const { store, subscription, isPendingActivation, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  const hasRealDataset = Boolean(store?.active_upload_id) && !store?.is_demo_mode;
  const activeSource = store?.active_dataset_summary?.pos_source || store?.pos_source || "";

  const [wizardStep, setWizardStep] = useState<1 | 2 | 3>(1);

  const [posSource, setPosSource] = useState<string>(() => {
    if (initialSource?.trim()) {
      return initialSource.trim().toLowerCase();
    }
    if (hasRealDataset && activeSource) {
      return normalizeSourceFamily(activeSource);
    }
    return "excel";
  });
  const [updateScope, setUpdateScope] = useState<DatasetUpdateScope>(
    hasRealDataset ? initialScope : "all"
  );
  const [importMode, setImportMode] = useState<DatasetImportMode>("merge_history");
  const [confirmSourceSwitch, setConfirmSourceSwitch] = useState(false);
  const [confirmBranchSwitch, setConfirmBranchSwitch] = useState(false);

  const [templatesOpen, setTemplatesOpen] = useState<boolean>(!compact && !hasRealDataset);
  const [previewKind, setPreviewKind] = useState<DatasetTemplateKind>("sales");
  const [previewExpanded, setPreviewExpanded] = useState<boolean>(!compact);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);

  const [branch, setBranch] = useState<string>(store?.active_dataset_summary?.branch || "");
  const [stockDate, setStockDate] = useState<string>("");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [salesCoverageStart, setSalesCoverageStart] = useState<string>("");
  const [salesCoverageEnd, setSalesCoverageEnd] = useState<string>("");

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

  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewResult, setPreviewResult] = useState<ImportPreviewOut | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState<string>("");

  const [committing, setCommitting] = useState(false);
  const [commitError, setCommitError] = useState<{ message: string; status?: number } | null>(null);
  const [downloadingReport, setDownloadingReport] = useState(false);
  const [committedResult, setCommittedResult] = useState<DatasetUploadActionOut | null>(null);
  const [postUploadTrialState, setPostUploadTrialState] = useState<
    "none" | "activated" | "already_claimed"
  >("none");

  const inspectReqCounterRef = useRef<Record<DatasetTemplateKind, number>>({
    sales: 0,
    stock: 0,
    terms: 0,
  });

  useEffect(() => {
    if (hasRealDataset && initialScope !== "all") {
      setUpdateScope(initialScope);
    }
  }, [hasRealDataset, initialScope]);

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

  const isSourceSwitching =
    hasRealDataset &&
    (updateScope === "all" || updateScope === "sales_only") &&
    normalizeSourceFamily(posSource) !== normalizeSourceFamily(activeSource);

  const visibleSpecs = useMemo(() => {
    if (updateScope === "stock_only") {
      return TEMPLATE_SPECS.filter((s) => s.kind === "stock");
    }
    if (updateScope === "sales_only") {
      return TEMPLATE_SPECS.filter((s) => s.kind === "sales");
    }
    if (updateScope === "terms_only") {
      return TEMPLATE_SPECS.filter((s) => s.kind === "terms").map((s) => ({
        ...s,
        required: true,
        requirementLabel: "Bắt buộc",
      }));
    }
    return [...TEMPLATE_SPECS];
  }, [updateScope]);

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
    setPreviewError(null);
    setPreviewResult(null);
    setCommittedResult(null);
    setCommitError(null);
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
    setPreviewError(null);
    setPreviewResult(null);
    setCommittedResult(null);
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

  const hasRequiredFiles = useMemo(() => {
    if (updateScope === "sales_only") {
      return Boolean(files.sales);
    }
    if (updateScope === "stock_only") {
      return Boolean(files.stock);
    }
    if (updateScope === "terms_only") {
      return Boolean(files.terms);
    }
    return Boolean(files.sales && files.stock);
  }, [files.sales, files.stock, files.terms, updateScope]);

  const activeKinds = visibleSpecs.map((s) => s.kind);
  const hasAnyInspecting = activeKinds.some((k) => inspecting[k]);
  const hasAnyInspectError = activeKinds.some((k) => Boolean(inspectErrors[k]));
  const hasUnresolvedMappings = activeKinds.some((k) => unresolvedRequiredFieldsFor(k).length > 0);

  const canRunPreview =
    hasRequiredFiles &&
    !hasAnyInspecting &&
    !hasAnyInspectError &&
    !hasUnresolvedMappings &&
    !previewBusy;

  const handleRunPreview = async () => {
    if (!canRunPreview) {
      return;
    }
    setPreviewBusy(true);
    setPreviewError(null);
    setCommitError(null);

    const columnMappings: Record<string, Record<string, string>> = {};
    activeKinds.forEach((kind) => {
      if (files[kind] && Object.keys(manualMappings[kind]).length > 0) {
        columnMappings[kind] = manualMappings[kind];
      }
    });

    try {
      const preview = await previewDatasetImport({
        salesFile: updateScope === "all" || updateScope === "sales_only" ? files.sales : null,
        stockFile: updateScope === "all" || updateScope === "stock_only" ? files.stock : null,
        termsFile: updateScope === "all" || updateScope === "terms_only" ? files.terms : null,
        posSource,
        branch,
        stockDate: updateScope === "all" || updateScope === "stock_only" ? stockDate : "",
        salesCoverageStart,
        salesCoverageEnd,
        columnMappings: Object.keys(columnMappings).length > 0 ? columnMappings : undefined,
        importMode:
          updateScope === "all" || updateScope === "sales_only" ? importMode : "merge_history",
        updateScope,
        confirmBranchSwitch,
        confirmSourceSwitch,
      });

      setPreviewResult(preview);
      setIdempotencyKey(generateIdempotencyKey());
      setCommittedResult(null);
      setWizardStep(3);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể kiểm tra bộ tệp lúc này. Vui lòng kiểm tra lại định dạng và thử lại.";
      setPreviewError(message);
      notify.error("Không thể kiểm tra tệp dữ liệu", message, {
        dedupeKey: "dataset-preview-error",
      });
    } finally {
      setPreviewBusy(false);
    }
  };

  const handleCommitPreview = async () => {
    if (!previewResult || committing) {
      return;
    }
    setCommitting(true);
    setCommitError(null);
    setPostUploadTrialState("none");

    const wasPendingBefore =
      isPendingActivation || subscription?.status === "pending_activation";

    try {
      const res = await commitDatasetPreview(
        previewResult.preview_id,
        {
          expected_dataset_version: previewResult.base_dataset_version,
          expected_bundle_sha256: previewResult.bundle_sha256,
          idempotency_key: idempotencyKey || undefined,
        },
        idempotencyKey || undefined
      );

      setCommittedResult(res);
      const refreshedMe = await refreshMe();
      await Promise.all(
        CORE_INVALIDATE_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );

      const nextStatus = refreshedMe?.subscription?.status;
      if (wasPendingBefore && nextStatus === "trialing") {
        setPostUploadTrialState("activated");
      } else if (nextStatus === "expired") {
        setPostUploadTrialState("already_claimed");
      }
      notify.success(
        "Cập nhật dữ liệu thành công",
        `Đã kích hoạt phân tích cho ${res.ready_skus_count} mặt hàng từ ${formatPosSourceLabel(res.pos_source, false)}.`,
        { dedupeKey: "dataset-commit-success" }
      );
      onUploadSuccess?.(res);
    } catch (err) {
      const apiStatus = err instanceof ApiError ? err.status : undefined;
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể xác nhận cập nhật dữ liệu lúc này. Vui lòng thử lại.";
      setCommitError({ message, status: apiStatus });
      notify.error("Chưa xác nhận cập nhật", message, {
        dedupeKey: "dataset-commit-error",
      });
    } finally {
      setCommitting(false);
    }
  };

  const handleDownloadPreviewReport = async () => {
    if (!previewResult || downloadingReport) {
      return;
    }
    setDownloadingReport(true);
    try {
      await downloadPreviewReport(previewResult.preview_id);
      notify.success("Đã tải báo cáo kiểm tra", "File báo cáo chi tiết (.xlsx) đã tải về máy.", {
        dedupeKey: "preview-report-dl",
      });
    } catch (err) {
      const message =
        err instanceof ApiError ? err.detail : "Không tải được báo cáo kiểm tra lúc này.";
      notify.error("Lỗi tải báo cáo", message, { dedupeKey: "preview-report-err" });
    } finally {
      setDownloadingReport(false);
    }
  };

  const handleResetWizard = () => {
    setFiles({ sales: null, stock: null, terms: null });
    setInspectResults({ sales: null, stock: null, terms: null });
    setInspectErrors({ sales: null, stock: null, terms: null });
    setManualMappings({ sales: {}, stock: {}, terms: {} });
    setMappingOpen({ sales: false, stock: false, terms: false });
    setPreviewResult(null);
    setPreviewError(null);
    setCommitError(null);
    setCommittedResult(null);
    setWizardStep(1);
  };

  const wizardSteps = [
    { id: 1 as const, label: "Nguồn dữ liệu" },
    { id: 2 as const, label: "Tải tệp lên" },
    { id: 3 as const, label: "Kiểm tra & xác nhận" },
  ];

  return (
    <div className="space-y-6">
      {/* 3-Step Import Wizard Header */}
      <nav aria-label="Quy trình thêm dữ liệu 3 bước">
        <ol className="grid grid-cols-3 gap-2">
          {wizardSteps.map((st) => {
            const isActive = wizardStep === st.id;
            const isDone =
              wizardStep > st.id || (st.id === 3 && Boolean(committedResult));
            const canClickStep =
              (st.id === 1 && !committedResult) ||
              (st.id === 2 && wizardStep >= 2 && !committedResult);
            return (
              <li key={st.id} aria-current={isActive ? "step" : undefined}>
                <button
                  type="button"
                  disabled={!canClickStep && !isActive}
                  onClick={() => {
                    if (st.id === 1 && !committedResult) {
                      setWizardStep(1);
                    } else if (st.id === 2 && !committedResult) {
                      setWizardStep(2);
                    }
                  }}
                  className={`w-full rounded-[10px] border px-3 py-2.5 flex items-center gap-2 text-xs font-medium transition-colors text-left ${
                    isDone
                      ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F] cursor-pointer"
                      : isActive
                        ? "bg-[#0F7B4F] border-[#0F7B4F] text-[#FFFFFF]"
                        : "bg-[#F6F7F6] border-[#E3E7E4] text-[#526058]"
                  } disabled:cursor-default`}
                >
                  <span
                    className={`w-5 h-5 rounded-full inline-flex items-center justify-center text-[11px] font-bold tnum shrink-0 ${
                      isDone
                        ? "bg-[#0F7B4F] text-[#FFFFFF]"
                        : isActive
                          ? "bg-[#FFFFFF] text-[#0F7B4F]"
                          : "bg-[#E3E7E4] text-[#526058]"
                    }`}
                  >
                    {isDone ? (
                      <Check className="w-3 h-3" strokeWidth={2.5} aria-hidden="true" />
                    ) : (
                      st.id
                    )}
                  </span>
                  <span className="truncate">{st.label}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      {/* STEP 1: Source & Update Scope */}
      {wizardStep === 1 && (
        <section aria-label="Chọn nguồn dữ liệu" className="space-y-5">
          <div className="space-y-3">
            <h2 className="text-base sm:text-lg font-bold text-[#111C16]">
              Bạn lấy dữ liệu từ đâu?
            </h2>

            <div
              role="radiogroup"
              aria-label="Nguồn dữ liệu cửa hàng"
              className="grid grid-cols-1 sm:grid-cols-2 gap-2.5"
            >
              {POS_SOURCE_OPTIONS.map((opt) => {
                const selected = posSource === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    onClick={() => {
                      setPosSource(opt.value);
                      setPreviewError(null);
                      setConfirmSourceSwitch(false);
                    }}
                    className={`min-h-[48px] px-4 py-3 rounded-[10px] border text-left flex items-center gap-3 transition-colors cursor-pointer ${
                      selected
                        ? "border-[#0F7B4F] bg-[#EBF4EF]/70 text-[#111C16] font-semibold"
                        : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                    }`}
                  >
                    <span
                      className={`w-4 h-4 rounded-full border inline-flex items-center justify-center shrink-0 ${
                        selected ? "border-[#0F7B4F]" : "border-[#B7C4BC]"
                      }`}
                    >
                      {selected && <span className="w-2 h-2 rounded-full bg-[#0F7B4F]" />}
                    </span>
                    <span className="text-sm">{opt.label}</span>
                  </button>
                );
              })}
            </div>

            <p className="text-xs text-[#526058]">
              Bạn có thể sử dụng file đã xuất từ phần mềm bán hàng mà không cần nhập lại toàn bộ dữ
              liệu.
            </p>
          </div>

          {hasRealDataset && (
            <div className="rounded-[12px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-4 space-y-4">
              <div className="space-y-2">
                <p className="text-xs font-semibold text-[#111C16]">
                  Bạn muốn cập nhật phần nào?
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {UPDATE_SCOPE_OPTIONS.map((opt) => {
                    const active = updateScope === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        aria-pressed={active}
                        onClick={() => {
                          setUpdateScope(opt.value);
                          setPreviewResult(null);
                          setPreviewError(null);
                        }}
                        className={`rounded-[9px] border px-3 py-2.5 text-left transition-colors cursor-pointer ${
                          active
                            ? "border-[#0F7B4F] bg-[#FFFFFF] ring-1 ring-[#0F7B4F]/20"
                            : "border-[#E3E7E4] bg-[#FFFFFF]/70 hover:bg-[#FFFFFF]"
                        }`}
                      >
                        <p className="text-xs font-semibold text-[#111C16]">{opt.label}</p>
                        <p className="text-[11px] text-[#526058] mt-0.5">{opt.hint}</p>
                      </button>
                    );
                  })}
                </div>
              </div>

              {(updateScope === "all" || updateScope === "sales_only") && (
                <div className="space-y-2 pt-2 border-t border-[#E3E7E4]">
                  <p className="text-xs font-semibold text-[#111C16]">
                    Xử lý lịch sử hóa đơn cũ
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <button
                      type="button"
                      aria-pressed={importMode === "merge_history"}
                      onClick={() => setImportMode("merge_history")}
                      className={`rounded-[9px] border px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                        importMode === "merge_history"
                          ? "border-[#0F7B4F] bg-[#FFFFFF] font-semibold text-[#0F7B4F]"
                          : "border-[#E3E7E4] bg-[#FFFFFF]/70 text-[#526058]"
                      }`}
                    >
                      Gộp vào lịch sử hiện tại (Khuyên dùng)
                    </button>
                    <button
                      type="button"
                      aria-pressed={importMode === "replace_all"}
                      onClick={() => setImportMode("replace_all")}
                      className={`rounded-[9px] border px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                        importMode === "replace_all"
                          ? "border-[#0F7B4F] bg-[#FFFFFF] font-semibold text-[#0F7B4F]"
                          : "border-[#E3E7E4] bg-[#FFFFFF]/70 text-[#526058]"
                      }`}
                    >
                      Thay thế toàn bộ lịch sử cũ
                    </button>
                  </div>
                </div>
              )}

              {isSourceSwitching && (
                <label className="flex items-start gap-2.5 rounded-[9px] border border-[#EFE0C4] bg-[#FFFBF2] px-3 py-2.5 text-xs text-[#7C3F0E] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={confirmSourceSwitch}
                    onChange={(e) => setConfirmSourceSwitch(e.target.checked)}
                    className="mt-0.5 rounded border-[#D1D8D4] text-[#0F7B4F] focus:ring-[#0F7B4F]"
                  />
                  <span>
                    Tôi xác nhận chuyển nguồn dữ liệu cửa hàng sang{" "}
                    <strong>{formatPosSourceLabel(posSource, false)}</strong> (hệ thống sẽ tách
                    lịch sử nguồn mới theo tùy chọn đã chọn).
                  </span>
                </label>
              )}
            </div>
          )}

          <div className="pt-2 flex justify-end">
            <button
              type="button"
              disabled={isSourceSwitching && !confirmSourceSwitch}
              onClick={() => setWizardStep(2)}
              className="min-h-[42px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-55 text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer disabled:cursor-not-allowed"
            >
              <span>Tiếp tục</span>
              <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
            </button>
          </div>
        </section>
      )}

      {/* STEP 2: Upload Files + Optional Templates Drawer + Inspect + Metadata */}
      {wizardStep === 2 && (
        <section aria-label="Tải tệp dữ liệu lên" className="space-y-5">
          {/* Collapsible Sample Templates Section */}
          <div className="rounded-[12px] border border-[#E3E7E4] bg-[#F6F7F6]/60 overflow-hidden">
            <div className="px-4 py-3 flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                aria-expanded={templatesOpen}
                onClick={() => setTemplatesOpen((prev) => !prev)}
                className="text-xs sm:text-[13px] font-semibold text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <FileSpreadsheet className="w-4 h-4 text-[#0F7B4F]" aria-hidden="true" />
                <span>Chưa có file sẵn? Xem &amp; tải bộ file mẫu chuẩn (.zip / .xlsx)</span>
                {templatesOpen ? (
                  <ChevronUp className="w-3.5 h-3.5 text-[#526058]" aria-hidden="true" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5 text-[#526058]" aria-hidden="true" />
                )}
              </button>

              <button
                type="button"
                disabled={downloadingKey !== null}
                onClick={() => void handleDownloadBundle()}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer shrink-0 whitespace-nowrap"
              >
                {downloadingKey === "bundle" ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
                ) : (
                  <Archive className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                )}
                <span>Tải trọn bộ 3 file mẫu (.zip)</span>
              </button>
            </div>

            {templatesOpen && (
              <div className="px-4 pb-4 pt-2 border-t border-[#E3E7E4] bg-[#FFFFFF] space-y-3.5">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {TEMPLATE_SPECS.map((spec) => {
                    const isPreviewActive = previewExpanded && previewKind === spec.kind;
                    return (
                      <div
                        key={spec.kind}
                        className={`rounded-[10px] border p-3 flex flex-col justify-between gap-2.5 ${
                          isPreviewActive
                            ? "border-[#0F7B4F] bg-[#F5FAF7]"
                            : "border-[#E3E7E4] bg-[#F6F7F6]/60"
                        }`}
                      >
                        <div className="space-y-1">
                          <div className="flex items-start justify-between gap-2">
                            <span className="text-xs font-semibold text-[#111C16]">
                              {spec.title}
                            </span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                                spec.required
                                  ? "bg-[#EBF4EF] text-[#0F7B4F]"
                                  : "bg-[#FFFFFF] text-[#526058] border border-[#E3E7E4]"
                              }`}
                            >
                              {spec.requirementLabel}
                            </span>
                          </div>
                          <p className="text-[11px] text-[#526058] leading-relaxed">
                            {spec.description}
                          </p>
                        </div>

                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={downloadingKey !== null}
                            onClick={() => void handleDownloadSingleTemplate(spec.kind, spec.title)}
                            aria-label={`Tải mẫu ${spec.title}`}
                            className="flex-1 min-h-[32px] px-2 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#111C16] text-xs font-semibold inline-flex items-center justify-center gap-1 cursor-pointer"
                          >
                            {downloadingKey === spec.kind ? (
                              <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" />
                            ) : (
                              <Download className="w-3 h-3 text-[#0F7B4F]" aria-hidden="true" />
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
                            className={`min-h-[32px] px-2.5 rounded-[7px] border text-xs font-medium inline-flex items-center gap-1 cursor-pointer ${
                              isPreviewActive
                                ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                                : "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058]"
                            }`}
                          >
                            <Eye className="w-3 h-3" aria-hidden="true" />
                            <span>Xem cột</span>
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {previewExpanded && (
                  <div className="overflow-x-auto border border-[#E3E7E4] rounded-[9px]">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4]">
                          {activePreviewSpec.columns.map((col) => (
                            <th
                              key={col.name}
                              className="py-2 px-3 font-semibold text-[#111C16] whitespace-nowrap"
                            >
                              {col.name}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E3E7E4] text-[#334139]">
                        {activePreviewRows.map((row, rIdx) => (
                          <tr key={rIdx}>
                            {row.map((cellVal, cIdx) => (
                              <td key={cIdx} className="py-1.5 px-3 whitespace-nowrap tnum">
                                {cellVal}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>

          {hasRealDataset && updateScope !== "all" && (
            <div className="rounded-[9px] bg-[#F5FAF7] border border-[#D4E6DC] px-3.5 py-2 text-xs text-[#0F7B4F] font-medium">
              {updateScope === "stock_only"
                ? "Đang ở chế độ chỉ cập nhật tồn kho — lịch sử hóa đơn và điều kiện nhập hiện tại được giữ nguyên."
                : updateScope === "sales_only"
                  ? "Đang ở chế độ chỉ thêm hóa đơn mới — tồn kho và ngày chốt tồn hiện tại được giữ nguyên."
                  : "Đang ở chế độ chỉ cập nhật điều kiện nhập — lịch sử hóa đơn và tồn kho hiện tại được giữ nguyên."}
            </div>
          )}

          {/* Scoped File Pickers */}
          <div className="space-y-3">
            {visibleSpecs.map((spec) => {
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
                          {spec.title}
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
                          Chưa chọn tệp (.xlsx hoặc .csv · tối đa 20MB)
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

          {/* Metadata & Stock Date */}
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

            {(updateScope === "all" || updateScope === "stock_only") && (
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
            )}
          </div>

          {/* Optional Advanced Coverage Dates & Branch Confirmation */}
          <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/40 px-3.5 py-2.5">
            <button
              type="button"
              aria-expanded={advancedOpen}
              onClick={() => setAdvancedOpen((prev) => !prev)}
              className="text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <span>Tùy chọn nâng cao (Khoảng ngày bán xác thực &amp; đổi chi nhánh)</span>
              {advancedOpen ? (
                <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>

            {advancedOpen && (
              <div className="mt-3 pt-3 border-t border-[#E3E7E4] space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label
                      htmlFor={`${idPrefix}-cov-start`}
                      className="block text-xs font-semibold text-[#111C16]"
                    >
                      Từ ngày bán hàng (tùy chọn)
                    </label>
                    <input
                      id={`${idPrefix}-cov-start`}
                      type="date"
                      value={salesCoverageStart}
                      onChange={(e) => setSalesCoverageStart(e.target.value)}
                      className="w-full min-h-[38px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16] focus:border-[#0F7B4F] focus:outline-none"
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor={`${idPrefix}-cov-end`}
                      className="block text-xs font-semibold text-[#111C16]"
                    >
                      Đến ngày bán hàng (tùy chọn)
                    </label>
                    <input
                      id={`${idPrefix}-cov-end`}
                      type="date"
                      value={salesCoverageEnd}
                      onChange={(e) => setSalesCoverageEnd(e.target.value)}
                      className="w-full min-h-[38px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16] focus:border-[#0F7B4F] focus:outline-none"
                    />
                  </div>
                </div>

                {hasRealDataset && (
                  <label className="flex items-center gap-2 text-xs text-[#526058] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={confirmBranchSwitch}
                      onChange={(e) => setConfirmBranchSwitch(e.target.checked)}
                      className="rounded border-[#D1D8D4] text-[#0F7B4F]"
                    />
                    <span>Xác nhận nếu tải tệp từ chi nhánh khác với lần nhập trước</span>
                  </label>
                )}
              </div>
            )}
          </div>

          {previewError && (
            <div
              role="alert"
              className="rounded-[12px] border border-[#FECACA] bg-[#FEF2F2] p-4 flex items-start gap-2.5 text-xs sm:text-[13px] text-[#991B1B]"
            >
              <AlertCircle className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5" aria-hidden="true" />
              <span>{previewError}</span>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <button
              type="button"
              onClick={() => setWizardStep(1)}
              className="min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <ArrowLeft className="w-4 h-4" aria-hidden="true" />
              <span>Quay lại</span>
            </button>

            <button
              type="button"
              disabled={!canRunPreview}
              aria-busy={previewBusy}
              onClick={() => void handleRunPreview()}
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-55 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer disabled:cursor-not-allowed"
            >
              {previewBusy ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                  <span>Đang đọc &amp; kiểm tra tệp...</span>
                </>
              ) : (
                <>
                  <span>Kiểm tra dữ liệu</span>
                  <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
                </>
              )}
            </button>
          </div>

          {hasUnresolvedMappings && (
            <p className="text-right text-xs text-[#B45309] font-medium">
              Vui lòng ghép đủ các cột có dấu (*) trước khi kiểm tra dữ liệu.
            </p>
          )}
        </section>
      )}

      {/* STEP 3: Import Review or Commit Completion */}
      {wizardStep === 3 && previewResult && !committedResult && (
        <ImportReviewStep
          preview={previewResult}
          committing={committing}
          commitError={commitError}
          downloadingReport={downloadingReport}
          onBack={() => {
            setCommitError(null);
            setWizardStep(2);
          }}
          onDownloadReport={() => void handleDownloadPreviewReport()}
          onCommit={() => void handleCommitPreview()}
          onRePreview={() => {
            setCommitError(null);
            setPreviewResult(null);
            setWizardStep(2);
          }}
        />
      )}

      {wizardStep === 3 && committedResult && (
        <section
          aria-label="Cập nhật dữ liệu thành công"
          className="rounded-[12px] border border-[#C6DFD2] bg-[#EBF4EF] p-5 space-y-4"
        >
          <div className="flex items-start gap-3">
            <CheckCircle2 className="w-5 h-5 text-[#0F7B4F] shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-1 min-w-0">
              <p className="text-base font-bold text-[#111C16]">
                Phân tích dữ liệu hoàn tất —{" "}
                <span className="text-[#0F7B4F] tnum">{committedResult.ready_skus_count}</span> mặt
                hàng sẵn sàng
              </p>
              <p className="text-xs text-[#334139] leading-relaxed">
                Nguồn: <strong>{formatPosSourceLabel(committedResult.pos_source, false)}</strong>
                {committedResult.branch ? ` · Chi nhánh: ${committedResult.branch}` : ""}
                {committedResult.stock_date ? ` · Chốt tồn: ${committedResult.stock_date}` : ""}
              </p>
            </div>
          </div>

          {committedResult.pos_auto_sync_paused && (
            <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2 text-xs text-[#7C3F0E]">
              Đồng bộ tự động KiotViet đã được tạm dừng để bảo vệ bộ dữ liệu bạn vừa cập nhật.
            </div>
          )}

          {postUploadTrialState === "activated" && (
            <div className="rounded-[9px] bg-[#FFFFFF] border border-[#C6DFD2] px-3.5 py-2.5 flex items-center gap-2 text-xs text-[#111C16]">
              <Sparkles className="w-4 h-4 text-[#0F7B4F] shrink-0" aria-hidden="true" />
              <span>
                Gói dùng thử miễn phí <strong>14 ngày</strong> đã chính thức kích hoạt cho cửa hàng
                của bạn.
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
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
            <button
              type="button"
              onClick={handleResetWizard}
              className="min-h-[40px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] cursor-pointer"
            >
              Cập nhật thêm dữ liệu
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

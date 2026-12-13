import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Building2,
  Check,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  FileSpreadsheet,
  KeyRound,
  Link2,
  Loader2,
  Lock,
  LogOut,
  RefreshCw,
  ShoppingBag,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { ExcelDatasetUploadPanel } from "../components/ExcelDatasetUploadPanel";
import { KiotVietApiGuideModal } from "../components/KiotVietApiGuideModal";
import {
  activateDemoDataset,
  ApiError,
  apiRequest,
  type PosSyncConfigOut,
  type PosSyncDiscoverResponse,
  type PosSyncRunResponse,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";

const NIGHTLY_HOURS = [20, 21, 22, 23, 0, 1, 2, 3, 4, 5, 6] as const;

const CORE_QUERY_KEYS: readonly string[][] = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["pos-sync-config"],
  ["store-onboarding"],
];

const STEPS = [
  { id: 1 as const, label: "Kết nối gian hàng" },
  { id: 2 as const, label: "Chọn chi nhánh" },
  { id: 3 as const, label: "Đồng bộ dữ liệu" },
];

type SyncStageStatus = "pending" | "running" | "done" | "error";

interface SyncStageItem {
  key: string;
  label: string;
  status: SyncStageStatus;
}

interface SyncProgressResponse {
  active: boolean;
  status: "idle" | "running" | "done" | "error";
  current_stage: string | null;
  stages: SyncStageItem[];
  error: string | null;
  updated_at: string | null;
}

const DEFAULT_SYNC_STAGES: SyncStageItem[] = [
  { key: "catalog", label: "Tải danh sách hàng hóa và nhà cung cấp", status: "running" },
  { key: "inventory", label: "Đồng bộ tồn kho và hàng đang về", status: "pending" },
  { key: "invoices", label: "Đồng bộ lịch sử hóa đơn", status: "pending" },
  { key: "quality", label: "Kiểm tra chất lượng dữ liệu", status: "pending" },
  { key: "forecast", label: "Phân tích và dự báo nhu cầu", status: "pending" },
];

type ErrorRecoveryKind =
  | "credentials"
  | "retailer"
  | "permission"
  | "timeout"
  | "no_invoices"
  | "sync_failed";

interface ClassifiedError {
  kind: ErrorRecoveryKind;
  title: string;
  detail: string;
}

function classifyStep1Error(rawMessage: string): ClassifiedError {
  const lower = rawMessage.toLowerCase();
  if (lower.includes("403") || lower.includes("quyền") || lower.includes("forbidden")) {
    return {
      kind: "permission",
      title: "Kết nối chưa có đủ quyền cần thiết",
      detail: rawMessage,
    };
  }
  if (lower.includes("tên gian hàng") || lower.includes("retailer") || lower.includes("không tìm thấy gian hàng")) {
    return {
      kind: "retailer",
      title: "Không thể xác thực gian hàng này",
      detail: rawMessage,
    };
  }
  if (
    lower.includes("timeout") ||
    lower.includes("quá thời gian") ||
    lower.includes("không phản hồi") ||
    lower.includes("502") ||
    lower.includes("503") ||
    lower.includes("504")
  ) {
    return {
      kind: "timeout",
      title: "KiotViet chưa phản hồi, vui lòng thử lại",
      detail: rawMessage,
    };
  }
  return {
    kind: "credentials",
    title: "Thông tin kết nối chưa chính xác",
    detail: rawMessage,
  };
}

function classifyStep3Error(rawMessage: string): ClassifiedError {
  const lower = rawMessage.toLowerCase();
  if (
    lower.includes("chưa có hóa đơn") ||
    lower.includes("không tìm thấy hóa đơn") ||
    lower.includes("không có hóa đơn") ||
    lower.includes("chưa có lịch sử bán")
  ) {
    return {
      kind: "no_invoices",
      title: "Chưa có đủ lịch sử bán hàng để dự báo",
      detail: rawMessage,
    };
  }
  if (
    lower.includes("timeout") ||
    lower.includes("quá thời gian") ||
    lower.includes("chưa phản hồi") ||
    lower.includes("504")
  ) {
    return {
      kind: "timeout",
      title: "KiotViet chưa phản hồi, vui lòng thử lại",
      detail: rawMessage,
    };
  }
  return {
    kind: "sync_failed",
    title: "Kết nối thành công nhưng chưa tải được dữ liệu",
    detail: rawMessage,
  };
}

function formatHourLabel(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`;
}

export function ConnectKiotVietPage() {
  const { user, store, subscription, isPendingActivation, logout, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const isPaidPlan =
    subscription?.status === "active" &&
    (subscription?.plan_code || "").trim().toLowerCase() !== "trial";

  const requestedTab = searchParams.get("tab");
  const activeTab: "kiotviet" | "upload" =
    requestedTab === "upload" || searchParams.get("mode") === "excel"
      ? "upload"
      : requestedTab === "kiotviet"
        ? "kiotviet"
        : isPaidPlan
          ? "kiotviet"
          : "upload";

  const handleSelectTab = (tab: "kiotviet" | "upload") => {
    const next = new URLSearchParams(searchParams);
    next.delete("mode");
    next.set("tab", tab);
    setSearchParams(next, { replace: true });
  };

  const isStaff = (user?.role || "owner").toLowerCase() === "staff";

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [guideOpen, setGuideOpen] = useState(false);

  // Step 1 credentials
  const [retailerName, setRetailerName] = useState(
    () => store?.pos_sync_summary?.retailer_name || ""
  );
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [showSecret, setShowSecret] = useState(false);
  const [discoverBusy, setDiscoverBusy] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);
  const [hasSavedCredentials, setHasSavedCredentials] = useState(false);
  const [savedCredentialHint, setSavedCredentialHint] = useState("");
  const [configRestoredBanner, setConfigRestoredBanner] = useState(false);
  const [step1Error, setStep1Error] = useState<ClassifiedError | null>(null);

  const retailerInputRef = useRef<HTMLInputElement>(null);
  const clientIdInputRef = useRef<HTMLInputElement>(null);
  const configHydratedUserIdRef = useRef<number | null>(null);

  // Step 2 branch & nightly sync schedule
  const [discovered, setDiscovered] = useState<PosSyncDiscoverResponse | null>(null);
  const [selectedBranchId, setSelectedBranchId] = useState<number | null>(null);
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(true);
  const [syncHourVn, setSyncHourVn] = useState<number>(22);
  const [configSavedForSelection, setConfigSavedForSelection] = useState(false);

  // Step 3 save + 12-month backfill sync (with real backend progress polling)
  const [syncPhase, setSyncPhase] = useState<"running" | "done" | "error">("running");
  const [syncStages, setSyncStages] = useState<SyncStageItem[]>(DEFAULT_SYNC_STAGES);
  const [syncError, setSyncError] = useState<ClassifiedError | null>(null);
  const [syncResult, setSyncResult] = useState<PosSyncRunResponse | null>(null);
  const [postSyncTrialState, setPostSyncTrialState] = useState<
    "none" | "activated" | "already_claimed"
  >("none");
  const syncInFlightRef = useRef(false);

  // Hydrate previously saved POS sync configuration across page refreshes (F5 recovery)
  useEffect(() => {
    if (!user || isStaff) {
      return;
    }
    if (configHydratedUserIdRef.current === user.id) {
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const cfg = await apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", {
          method: "GET",
        });
        if (cancelled) {
          return;
        }
        configHydratedUserIdRef.current = user.id;
        if (!cfg || cfg.use_test_mode) {
          return;
        }
        if (cfg.retailer_name && cfg.retailer_name.trim()) {
          setRetailerName((prev) => (prev.trim() ? prev : cfg.retailer_name));
        }
        setAutoSyncEnabled(Boolean(cfg.auto_sync_enabled));
        if (typeof cfg.sync_hour_vn === "number" && Number.isFinite(cfg.sync_hour_vn)) {
          setSyncHourVn(cfg.sync_hour_vn);
        }
        setSelectedBranchId((prev) => (prev !== null ? prev : cfg.branch_id));
        if (cfg.has_credentials) {
          setHasSavedCredentials(true);
          setSavedCredentialHint(cfg.credential_hint || "");
          setConfigRestoredBanner(true);
        }
      } catch {
        // Ignore missing/unavailable saved config on initial onboarding load.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user, isStaff]);

  // Poll real backend sync stage progress while Step 3 is actively running
  useEffect(() => {
    if (step !== 3 || syncPhase !== "running") {
      return;
    }
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await apiRequest<SyncProgressResponse>("/api/v1/pos-sync/progress", {
          method: "GET",
        });
        if (!cancelled && Array.isArray(res.stages) && res.stages.length > 0 && res.status !== "idle") {
          setSyncStages(res.stages);
        }
      } catch {
        // Ignore transient polling failures; POST /pos-sync/run remains source of truth.
      }
    };
    const timer = window.setInterval(() => {
      void poll();
    }, 850);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [step, syncPhase]);

  const invalidateCoreQueries = async () => {
    await Promise.all(
      CORE_QUERY_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
    );
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const handleActivateDemo = async () => {
    if (demoBusy || discoverBusy) {
      return;
    }
    setDemoBusy(true);
    setStep1Error(null);
    try {
      await activateDemoDataset();
      await refreshMe();
      await invalidateCoreQueries();
      notify.success(
        "Đã bật Chế độ dữ liệu mẫu",
        "Bạn đang khám phá toàn bộ biểu đồ, dự báo và Trợ lý AI bằng dữ liệu tạp hóa mẫu 7,5 tháng — thời gian dùng thử 14 ngày chưa bắt đầu tính.",
        { dedupeKey: "demo-mode-activate" }
      );
      navigate("/app", { replace: true });
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể bật Chế độ dữ liệu mẫu lúc này. Vui lòng thử lại.";
      notify.error("Không thể bật Chế độ dữ liệu mẫu", message, {
        dedupeKey: "demo-mode-activate-error",
      });
    } finally {
      setDemoBusy(false);
    }
  };

  const handleDiscover = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (discoverBusy || demoBusy) {
      return;
    }
    setStep1Error(null);

    const cleanedRetailer = retailerName.trim();
    const cleanedClientId = clientId.trim();
    const cleanedSecret = clientSecret.trim();

    if (!cleanedRetailer) {
      setStep1Error({
        kind: "retailer",
        title: "Thiếu tên gian hàng KiotViet",
        detail: "Vui lòng nhập Tên gian hàng KiotViet của bạn (ví dụ: taphoacolan).",
      });
      retailerInputRef.current?.focus();
      return;
    }
    if (cleanedClientId.includes("@")) {
      setStep1Error({
        kind: "credentials",
        title: "Client ID không phải là email",
        detail:
          "Vui lòng dán Client ID từ mục Thiết lập kết nối trên KiotViet, không nhập địa chỉ email đăng nhập.",
      });
      clientIdInputRef.current?.focus();
      return;
    }
    if (!hasSavedCredentials) {
      if (!cleanedClientId) {
        setStep1Error({
          kind: "credentials",
          title: "Thiếu Client ID",
          detail: "Vui lòng dán Client ID từ mục Thiết lập kết nối trên KiotViet.",
        });
        clientIdInputRef.current?.focus();
        return;
      }
      if (!cleanedSecret) {
        setStep1Error({
          kind: "credentials",
          title: "Thiếu Mã bảo mật",
          detail: "Vui lòng dán Mã bảo mật từ mục Thiết lập kết nối trên KiotViet.",
        });
        return;
      }
    }

    setDiscoverBusy(true);
    try {
      const res = await apiRequest<PosSyncDiscoverResponse>("/api/v1/pos-sync/discover", {
        method: "POST",
        json: {
          retailer_name: cleanedRetailer,
          ...(cleanedClientId ? { client_id: cleanedClientId } : {}),
          ...(cleanedSecret ? { client_secret: cleanedSecret } : {}),
        },
      });
      setDiscovered(res);
      setConfigSavedForSelection(false);
      // Auto-select hydrated branch (if valid), single branch, or default branch cleanly
      const keepHydratedBranch =
        selectedBranchId !== null && res.branches.some((b) => b.id === selectedBranchId);
      const initialBranch = keepHydratedBranch
        ? selectedBranchId
        : res.branches.length === 1
          ? res.branches[0].id
          : (res.default_branch_id ?? (res.branches.length > 0 ? res.branches[0].id : null));
      setSelectedBranchId(initialBranch);
      setStep(2);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể kết nối tới KiotViet lúc này. Vui lòng kiểm tra lại thông tin và thử lại.";
      const classified = classifyStep1Error(message);
      setStep1Error(classified);
      notify.error(classified.title, classified.detail, {
        dedupeKey: "kiotviet-discover-error",
      });
    } finally {
      setDiscoverBusy(false);
    }
  };

  const runSaveAndBackfill = async (options?: { skipConfigSave?: boolean }) => {
    if (syncInFlightRef.current) {
      return;
    }
    syncInFlightRef.current = true;
    const wasPendingBeforeSync =
      isPendingActivation || subscription?.status === "pending_activation";
    setStep(3);
    setSyncPhase("running");
    setSyncError(null);
    setSyncResult(null);
    setPostSyncTrialState("none");
    setSyncStages(DEFAULT_SYNC_STAGES);

    const selectedBranch = discovered?.branches.find((b) => b.id === selectedBranchId) ?? null;

    try {
      if (!options?.skipConfigSave || !configSavedForSelection) {
        await apiRequest("/api/v1/pos-sync/config", {
          method: "PUT",
          json: {
            provider: "kiotviet",
            retailer_name: (discovered?.retailer_name || retailerName).trim(),
            ...(clientId.trim() ? { client_id: clientId.trim() } : {}),
            ...(clientSecret.trim() ? { client_secret: clientSecret.trim() } : {}),
            use_test_mode: false,
            auto_sync_enabled: autoSyncEnabled,
            sync_hour_vn: syncHourVn,
            branch_id: selectedBranchId,
            branch_name: selectedBranch?.name ?? "",
          },
        });
        setConfigSavedForSelection(true);
      }

      const runRes = await apiRequest<PosSyncRunResponse>(
        "/api/v1/pos-sync/run?full_backfill=true",
        { method: "POST" }
      );

      const refreshedMe = await refreshMe();
      await invalidateCoreQueries();

      const nextSubStatus = refreshedMe?.subscription?.status;
      if (wasPendingBeforeSync && nextSubStatus === "trialing") {
        setPostSyncTrialState("activated");
      } else if (nextSubStatus === "expired") {
        setPostSyncTrialState("already_claimed");
      } else {
        setPostSyncTrialState("none");
      }

      setSyncStages((prev) => prev.map((stage) => ({ ...stage, status: "done" })));
      setSyncResult(runRes);
      setSyncPhase("done");
      notify.success(
        wasPendingBeforeSync && nextSubStatus === "trialing"
          ? "Gói dùng thử 14 ngày đã kích hoạt"
          : "Cửa hàng đã sẵn sàng",
        runRes.message || "Dữ liệu KiotViet đã được đồng bộ và phân tích thành công.",
        { dedupeKey: "kiotviet-sync-done" }
      );
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Đồng bộ dữ liệu KiotViet chưa hoàn tất. Vui lòng thử lại.";
      const classified = classifyStep3Error(message);
      setSyncPhase("error");
      setSyncError(classified);
      notify.error(classified.title, classified.detail, {
        dedupeKey: "kiotviet-sync-error",
      });
    } finally {
      syncInFlightRef.current = false;
    }
  };

  const rawScope = searchParams.get("scope");
  const initialScope =
    rawScope === "sales_only" ||
    rawScope === "stock_only" ||
    rawScope === "terms_only" ||
    rawScope === "all"
      ? rawScope
      : "all";

  const headerTitle =
    activeTab === "upload"
      ? "Thêm dữ liệu cửa hàng"
      : step === 1
        ? "Kết nối gian hàng KiotViet"
        : step === 2
          ? "Chọn chi nhánh của bạn"
          : syncPhase === "done"
            ? "Cửa hàng đã sẵn sàng"
            : syncPhase === "error"
              ? "Đồng bộ dữ liệu chưa hoàn tất"
              : "Đang chuẩn bị dữ liệu cửa hàng";

  const headerSubtitle =
    activeTab === "upload"
      ? "Tải file xuất từ Sapo, MISA eShop, Sổ Bán Hàng, iPOS, KiotViet hoặc tệp Excel / CSV của bạn."
      : step === 1
        ? "Thiết lập một lần để tự động cập nhật dữ liệu cửa hàng."
        : step === 2
          ? "Kiểm tra thông tin gian hàng và chọn chi nhánh cần quản lý."
          : syncPhase === "done"
            ? "Dữ liệu KiotViet đã được đồng bộ và phân tích thành công."
            : syncPhase === "error"
              ? "Thông tin kết nối KiotViet đã được lưu — bạn không cần nhập lại từ đầu."
              : "RetailPilot AI đang lấy và phân tích dữ liệu từ KiotViet.";

  const missingCostCount = syncResult?.diagnostics?.skipped_missing_cost_count ?? 0;
  const completeMonthsCount = syncResult?.diagnostics?.complete_months_count ?? 0;
  const suppliersCount = discovered?.suppliers.length ?? 0;
  const trialExpiredAfterSync =
    postSyncTrialState === "already_claimed" || subscription?.status === "expired";
  const trialJustActivated = !trialExpiredAfterSync && postSyncTrialState === "activated";
  const clientIdLooksLikeEmail = clientId.includes("@");

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col">
      {/* Minimal Distraction-Free Top Bar */}
      <header className="sticky top-0 z-30 h-14 bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#E3E7E4]">
        <div className="max-w-[1200px] h-full mx-auto px-4 lg:px-6 flex items-center justify-between gap-4">
          <Link to="/app" className="inline-flex items-center gap-2.5 min-h-[40px] shrink-0">
            <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
              <ShoppingBag className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            </span>
            <span className="text-[15px] font-semibold tracking-[-0.01em] text-[#111C16]">
              RetailPilot AI
            </span>
          </Link>

          <div className="flex items-center gap-3 min-w-0">
            {store && (
              <span
                className="text-[13px] font-medium text-[#526058] truncate max-w-[180px] sm:max-w-[260px]"
                title={store.name}
              >
                {store.name}
              </span>
            )}
            <button
              type="button"
              onClick={() => void handleLogout()}
              className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#526058] hover:text-[#111C16] text-xs font-medium inline-flex items-center gap-1.5 shrink-0 transition-colors duration-150 cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
              <span>Đăng xuất</span>
            </button>
          </div>
        </div>
      </header>

      {/* Fixed-Top Vertically Anchored Onboarding Card (zero vertical jump between steps) */}
      <main className="flex-1 px-4 pt-6 pb-12 sm:pt-12 lg:pt-14">
        <div
          className={`w-full ${
            activeTab === "upload" ? "max-w-[840px]" : "max-w-[660px]"
          } mx-auto bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_4px_24px_rgba(17,28,22,0.05)] rounded-[16px] overflow-hidden transition-[max-width] duration-200`}
        >
          {isStaff ? (
            <div className="p-6 sm:p-8 space-y-5 text-center">
              <div className="w-12 h-12 mx-auto rounded-[12px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center">
                <KeyRound className="w-6 h-6" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <div className="space-y-1.5">
                <h1 className="text-xl font-semibold text-[#111C16]">
                  Chỉ chủ cửa hàng mới thay đổi được nguồn dữ liệu
                </h1>
                <p className="text-sm text-[#526058] leading-relaxed max-w-[460px] mx-auto">
                  Tài khoản nhân viên không có quyền thay đổi kết nối KiotViet hoặc tải lên bộ dữ
                  liệu mới. Vui lòng nhờ chủ cửa hàng thực hiện thao tác này.
                </p>
              </div>
              <Link
                to="/app"
                className="min-h-[42px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
              >
                <span>Về Dự báo</span>
                <ArrowRight className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
              </Link>
            </div>
          ) : (
            <>
              {/* Consistent Card Header & Mode Switcher */}
              <div className="px-5 pt-6 pb-5 sm:px-8 sm:pt-8 border-b border-[#E3E7E4] space-y-4">
                {(activeTab === "upload" || step === 1) && (
                  <div
                    role="tablist"
                    aria-label="Phương thức đưa dữ liệu vào RetailPilot AI"
                    className="grid grid-cols-2 gap-1.5 p-1 rounded-[11px] bg-[#F6F7F6] border border-[#E3E7E4]"
                  >
                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "kiotviet"}
                      onClick={() => handleSelectTab("kiotviet")}
                      className={`min-h-[40px] px-3 rounded-[8px] text-xs sm:text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                        activeTab === "kiotviet"
                          ? "bg-[#FFFFFF] text-[#0F7B4F] shadow-[0_1px_3px_rgba(17,28,22,0.08)]"
                          : "text-[#526058] hover:text-[#111C16]"
                      }`}
                    >
                      {isPaidPlan ? (
                        <Link2 className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      ) : (
                        <Lock className="w-3.5 h-3.5 shrink-0 text-[#9A4A0B]" strokeWidth={1.8} aria-hidden="true" />
                      )}
                      <span>Kết nối tự động KiotViet</span>
                      {!isPaidPlan && (
                        <span className="px-1.5 py-0.5 rounded-[5px] bg-[#FFF4E0] border border-[#EED096] text-[#9A4A0B] text-[10px] font-bold leading-none">
                          Trả phí
                        </span>
                      )}
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "upload"}
                      onClick={() => handleSelectTab("upload")}
                      className={`min-h-[40px] px-3 rounded-[8px] text-xs sm:text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                        activeTab === "upload"
                          ? "bg-[#FFFFFF] text-[#0F7B4F] shadow-[0_1px_3px_rgba(17,28,22,0.08)]"
                          : "text-[#526058] hover:text-[#111C16]"
                      }`}
                    >
                      <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      <span>Tải file Excel / CSV</span>
                    </button>
                  </div>
                )}

                <div className="space-y-1">
                  <h1 className="text-xl sm:text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
                    {headerTitle}
                  </h1>
                  <p className="text-sm text-[#526058] leading-relaxed">{headerSubtitle}</p>
                </div>

                {isPendingActivation && (
                  <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 flex items-start gap-2.5 text-xs sm:text-[13px] text-[#7C3F0E] leading-relaxed">
                    <Sparkles
                      className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5"
                      strokeWidth={1.75}
                      aria-hidden="true"
                    />
                    <span>
                      {activeTab === "upload"
                        ? "Gói dùng thử miễn phí 14 ngày sẽ tự động kích hoạt ngay sau khi tải lên và phân tích dữ liệu cửa hàng lần đầu thành công."
                        : "Gói dùng thử miễn phí 14 ngày sẽ tự động kích hoạt ngay sau khi đồng bộ dữ liệu KiotViet lần đầu thành công."}
                    </span>
                  </div>
                )}

                {activeTab === "kiotviet" && isPaidPlan && (
                  <ol
                    aria-label="Tiến trình kết nối KiotViet 3 bước"
                    className="grid grid-cols-1 sm:grid-cols-3 gap-2"
                  >
                    {STEPS.map((item) => {
                      const isActive = step === item.id;
                      const isDone = step > item.id || (step === 3 && syncPhase === "done");
                      return (
                        <li
                          key={item.id}
                          aria-current={isActive ? "step" : undefined}
                          className={`rounded-[10px] border px-3 py-2 flex items-center gap-2 text-xs font-medium transition-colors ${
                            isDone
                              ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                              : isActive
                                ? "bg-[#0F7B4F] border-[#0F7B4F] text-[#FFFFFF]"
                                : "bg-[#F6F7F6] border-[#E3E7E4] text-[#526058]"
                          }`}
                        >
                          <span
                            className={`w-5 h-5 rounded-full inline-flex items-center justify-center text-[11px] font-semibold tnum shrink-0 ${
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
                              item.id
                            )}
                          </span>
                          <span className="truncate">{item.label}</span>
                        </li>
                      );
                    })}
                  </ol>
                )}
              </div>

              {/* Step / Tab Body */}
              <div className="p-5 sm:p-8 space-y-6">
                {activeTab === "upload" ? (
                  <ExcelDatasetUploadPanel initialScope={initialScope} />
                ) : !isPaidPlan ? (
                  <div className="rounded-[12px] border border-[#EFE0C4] bg-[#FFFDF7] p-6 sm:p-7 text-center space-y-4">
                    <div className="w-12 h-12 mx-auto rounded-[12px] bg-[#FFF4E0] border border-[#EED096] text-[#9A4A0B] inline-flex items-center justify-center">
                      <Lock className="w-6 h-6" strokeWidth={1.7} aria-hidden="true" />
                    </div>
                    <div className="space-y-1.5 max-w-[460px] mx-auto">
                      <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                        Kết nối tự động KiotViet thuộc Gói Trả phí
                      </h2>
                      <p className="text-xs sm:text-sm text-[#526058] leading-relaxed">
                        Ở gói <strong>Dùng thử miễn phí 14 ngày</strong> (giới hạn 50 lượt hỏi Trợ lý AI), bạn có thể đưa dữ liệu vào bằng <strong>tệp Excel / CSV</strong>. Nâng cấp gói Trả phí để mở khóa đồng bộ KiotViet tự động mỗi đêm và đẩy phiếu nhập tạm trực tiếp lên KiotViet.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
                      <Link
                        to="/app/checkout"
                        className="min-h-[42px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors"
                      >
                        <span>Nâng cấp gói để mở khóa KiotViet</span>
                        <ArrowRight className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                      </Link>
                      <button
                        type="button"
                        onClick={() => handleSelectTab("upload")}
                        className="min-h-[42px] px-4 rounded-[10px] border border-[#D4E6DC] bg-[#FFFFFF] hover:bg-[#F4F8F6] text-[#0F7B4F] text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                      >
                        <FileSpreadsheet className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                        <span>Tải file Excel / CSV ngay</span>
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    {step === 1 && (
                  <div className="space-y-5">
                    {(!store?.active_upload_id || Boolean(store?.is_demo_mode)) && (
                      <div className="rounded-[12px] bg-[#F5FAF7] border border-[#C6DFD2] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                        <div className="space-y-0.5 min-w-0">
                          <p className="text-[13px] font-semibold text-[#111C16]">
                            Chưa tiện lấy thông tin kết nối KiotViet ngay?
                          </p>
                          <p className="text-xs text-[#526058] leading-relaxed">
                            Dùng thử ngay với dữ liệu tạp hóa mẫu 7,5 tháng — chưa tính vào 14 ngày
                            dùng thử.
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={demoBusy || discoverBusy}
                          aria-busy={demoBusy}
                          onClick={() => void handleActivateDemo()}
                          className="min-h-[40px] px-4 rounded-[9px] border border-[#0F7B4F] bg-[#FFFFFF] hover:bg-[#EBF4EF] disabled:opacity-60 text-[#0F7B4F] text-xs sm:text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer shrink-0 whitespace-nowrap"
                        >
                          {demoBusy ? (
                            <>
                              <Loader2
                                className="w-3.5 h-3.5 animate-spin shrink-0"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                              <span>Đang chuẩn bị...</span>
                            </>
                          ) : (
                            <>
                              <Sparkles className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                              <span>Xem thử dữ liệu mẫu ngay</span>
                            </>
                          )}
                        </button>
                      </div>
                    )}

                    <form onSubmit={(e) => void handleDiscover(e)} className="space-y-5" autoComplete="off" noValidate>
                      {/* Visual Step-by-Step Guide Callout */}
                      <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                        <div className="space-y-1 min-w-0">
                          <p className="text-[13px] font-semibold text-[#111C16]">
                            Bạn chưa biết lấy thông tin kết nối?
                          </p>
                          <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                            Mở KiotViet và vào mục <strong>Thiết lập kết nối API</strong> trong phần{" "}
                            <strong>Thiết lập cửa hàng</strong>.
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => setGuideOpen(true)}
                          className="min-h-[38px] px-3.5 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer shrink-0 whitespace-nowrap"
                        >
                          <BookOpen className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                          <span>Xem hướng dẫn bằng hình ảnh</span>
                        </button>
                      </div>

                      {configRestoredBanner && (
                        <div
                          role="status"
                          className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-3.5 py-2.5 flex items-start gap-2.5 text-xs sm:text-[13px] text-[#1F3A2C] leading-relaxed"
                        >
                          <CheckCircle2
                            className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                            strokeWidth={1.8}
                            aria-hidden="true"
                          />
                          <span>
                            Đã khôi phục cấu hình gian hàng đã lưu trước đó — bạn có thể bấm Kiểm
                            tra kết nối ngay hoặc nhập thông tin mới để thay thế.
                          </span>
                        </div>
                      )}

                      {step1Error && (
                        <div
                          role="alert"
                          className="rounded-[12px] border border-[#FECACA] bg-[#FEF2F2] p-3.5 sm:p-4 space-y-2.5 text-[#991B1B]"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-start gap-2.5 min-w-0 flex-1">
                              <AlertCircle
                                className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                              <div className="space-y-0.5 min-w-0 flex-1">
                                <p className="text-sm font-semibold text-[#991B1B] leading-snug">
                                  {step1Error.title}
                                </p>
                                <p className="text-xs sm:text-[13px] text-[#991B1B]/90 leading-relaxed break-words">
                                  {step1Error.detail}
                                </p>
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => setStep1Error(null)}
                              aria-label="Đóng thông báo lỗi"
                              className="w-8 h-8 -mt-1 -mr-1 rounded-[7px] hover:bg-[#FEE2E2] text-[#991B1B] inline-flex items-center justify-center shrink-0 cursor-pointer"
                            >
                              <X className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                            </button>
                          </div>

                          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 pl-6 text-xs font-semibold">
                            {step1Error.kind === "permission" && (
                              <button
                                type="button"
                                onClick={() => setGuideOpen(true)}
                                className="min-h-[36px] px-3 rounded-[7px] bg-[#FFFFFF] border border-[#FECACA] hover:bg-[#FEF2F2] text-xs font-semibold text-[#C0362C] inline-flex items-center cursor-pointer whitespace-nowrap"
                              >
                                Xem hướng dẫn
                              </button>
                            )}
                            {step1Error.kind === "retailer" && (
                              <button
                                type="button"
                                onClick={() => retailerInputRef.current?.focus()}
                                className="min-h-[36px] px-3 rounded-[7px] bg-[#FFFFFF] border border-[#FECACA] hover:bg-[#FEF2F2] text-xs font-semibold text-[#C0362C] inline-flex items-center cursor-pointer whitespace-nowrap"
                              >
                                Sửa tên gian hàng
                              </button>
                            )}
                            <Link
                              to="/help#kiotviet-api"
                              className="min-h-[36px] inline-flex items-center text-[#991B1B] underline underline-offset-2 hover:text-[#7F1D1D]"
                            >
                              Xem hướng dẫn khắc phục lỗi
                            </Link>
                            <Link
                              to="/app/settings?section=support"
                              className="min-h-[36px] inline-flex items-center text-[#991B1B] underline underline-offset-2 hover:text-[#7F1D1D]"
                            >
                              Gửi yêu cầu hỗ trợ
                            </Link>
                          </div>
                        </div>
                      )}

                      <div className="space-y-4">
                        <div className="space-y-2">
                          <label
                            htmlFor="kv-retailer-name"
                            className="block text-[13px] font-semibold text-[#111C16]"
                          >
                            Tên gian hàng KiotViet
                          </label>
                          <input
                            ref={retailerInputRef}
                            id="kv-retailer-name"
                            name="retailer_name"
                            type="text"
                            autoComplete="off"
                            autoCorrect="off"
                            autoCapitalize="off"
                            spellCheck={false}
                            value={retailerName}
                            onChange={(e) => {
                              setRetailerName(e.target.value);
                              setStep1Error(null);
                            }}
                            placeholder="Ví dụ: taphoacolan"
                            className="w-full min-h-[44px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none transition-colors"
                          />
                          <p className="text-xs text-[#6E7B73]">
                            Là phần chữ đứng trước <code>.kiotviet.vn</code> trên thanh địa chỉ KiotViet.
                          </p>
                        </div>

                        <div className="space-y-2">
                          <label
                            htmlFor="kv-client-id"
                            className="block text-[13px] font-semibold text-[#111C16]"
                          >
                            Client ID
                          </label>
                          <input
                            ref={clientIdInputRef}
                            id="kv-client-id"
                            name="kv_api_client_id"
                            type="text"
                            autoComplete="off"
                            autoCorrect="off"
                            autoCapitalize="off"
                            spellCheck={false}
                            data-lpignore="true"
                            data-1p-ignore="true"
                            aria-invalid={clientIdLooksLikeEmail}
                            aria-describedby={clientIdLooksLikeEmail ? "kv-client-id-email-warning" : undefined}
                            value={clientId}
                            onChange={(e) => {
                              setClientId(e.target.value);
                              setStep1Error(null);
                            }}
                            placeholder={
                              hasSavedCredentials
                                ? `Đã lưu sẵn (${savedCredentialHint || "ẩn bảo mật"}) — để trống nếu giữ nguyên`
                                : "Dán Client ID từ KiotViet"
                            }
                            className={`w-full min-h-[44px] px-3.5 rounded-[10px] border text-sm text-[#111C16] placeholder:text-[#6E7B73] focus:outline-none transition-colors ${
                              clientIdLooksLikeEmail
                                ? "border-[#C0362C] bg-[#FEF2F2]/40 focus:border-[#C0362C] focus:ring-2 focus:ring-[#C0362C]/15"
                                : "border-[#E3E7E4] bg-[#FFFFFF] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15"
                            }`}
                          />
                          {clientIdLooksLikeEmail && (
                            <p
                              id="kv-client-id-email-warning"
                              role="alert"
                              className="text-xs font-medium text-[#C0362C]"
                            >
                              Ô này là Client ID trong mục Thiết lập kết nối trên KiotViet, không
                              phải địa chỉ email đăng nhập.
                            </p>
                          )}
                        </div>

                        <div className="space-y-2">
                          <label
                            htmlFor="kv-client-secret"
                            className="block text-[13px] font-semibold text-[#111C16]"
                          >
                            Mã bảo mật
                          </label>
                          <div className="relative">
                            <input
                              id="kv-client-secret"
                              name="kv_api_client_secret"
                              type={showSecret ? "text" : "password"}
                              autoComplete="new-password"
                              data-lpignore="true"
                              data-1p-ignore="true"
                              value={clientSecret}
                              onChange={(e) => {
                                setClientSecret(e.target.value);
                                setStep1Error(null);
                              }}
                              placeholder={
                                hasSavedCredentials
                                  ? `Đã lưu sẵn (${savedCredentialHint || "ẩn bảo mật"}) — để trống nếu giữ nguyên`
                                  : "Dán mã bảo mật từ KiotViet"
                              }
                              className="w-full min-h-[44px] pl-3.5 pr-11 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none transition-colors"
                            />
                            <button
                              type="button"
                              onClick={() => setShowSecret((prev) => !prev)}
                              aria-label={showSecret ? "Ẩn mã bảo mật" : "Hiện mã bảo mật"}
                              className="absolute right-0 top-0 min-w-[44px] min-h-[44px] inline-flex items-center justify-center text-[#526058] hover:text-[#111C16] rounded-r-[10px] cursor-pointer"
                            >
                              {showSecret ? (
                                <EyeOff className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                              ) : (
                                <Eye className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                              )}
                            </button>
                          </div>
                        </div>
                      </div>

                      {/* Concise Security & Control Assurance */}
                      <p className="flex items-start gap-2 text-xs text-[#526058] leading-relaxed">
                        <Lock
                          className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0 mt-0.5"
                          strokeWidth={1.7}
                          aria-hidden="true"
                        />
                        <span>
                          Thông tin kết nối được mã hóa khi lưu. RetailPilot AI chỉ tạo phiếu nhập tạm
                          trên KiotViet khi bạn xác nhận.
                        </span>
                      </p>

                      <button
                        type="submit"
                        disabled={discoverBusy || demoBusy}
                        aria-busy={discoverBusy}
                        className="w-full min-h-[46px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
                      >
                        {discoverBusy ? (
                          <>
                            <Loader2
                              className="w-4 h-4 animate-spin shrink-0"
                              strokeWidth={1.8}
                              aria-hidden="true"
                            />
                            <span>Đang kiểm tra kết nối...</span>
                          </>
                        ) : (
                          <>
                            <span>Kiểm tra kết nối</span>
                            <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                          </>
                        )}
                      </button>
                    </form>
                  </div>
                )}

                {step === 2 && discovered && (
                  <div className="space-y-5">
                    {/* Verified Store Summary with 3 Clean Stat Tiles */}
                    <div className="rounded-[12px] bg-[#EBF4EF] border border-[#C6DFD2] p-4 space-y-3.5">
                      <div className="flex items-start sm:items-center gap-2.5">
                        <CheckCircle2
                          className="w-5 h-5 text-[#0F7B4F] shrink-0 mt-0.5 sm:mt-0"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                        <div className="space-y-0.5">
                          <p className="text-sm font-semibold text-[#111C16]">
                            Kết nối KiotViet thành công
                          </p>
                          <p className="text-xs text-[#526058]">
                            Đã xác thực gian hàng{" "}
                            <strong className="text-[#0F7B4F]">{discovered.retailer_name}</strong>
                          </p>
                        </div>
                      </div>

                      <div className="grid grid-cols-3 gap-2.5">
                        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#D4E6DC] px-3 py-2.5">
                          <p className="text-lg font-semibold text-[#111C16] tnum leading-tight">
                            {discovered.product_count}
                          </p>
                          <p className="text-xs text-[#526058] mt-0.5">Hàng hóa</p>
                        </div>
                        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#D4E6DC] px-3 py-2.5">
                          <p className="text-lg font-semibold text-[#111C16] tnum leading-tight">
                            {discovered.suppliers.length}
                          </p>
                          <p className="text-xs text-[#526058] mt-0.5">Nhà cung cấp</p>
                        </div>
                        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#D4E6DC] px-3 py-2.5">
                          <p className="text-lg font-semibold text-[#111C16] tnum leading-tight">
                            {Math.max(1, discovered.branches.length)}
                          </p>
                          <p className="text-xs text-[#526058] mt-0.5">Chi nhánh</p>
                        </div>
                      </div>
                    </div>

                    {/* Branch Selector */}
                    <div className="space-y-2">
                      <label
                        htmlFor="connect-branch-select"
                        className="flex items-center gap-1.5 text-[13px] font-semibold text-[#111C16]"
                      >
                        <Building2
                          className="w-4 h-4 text-[#0F7B4F] shrink-0"
                          strokeWidth={1.6}
                          aria-hidden="true"
                        />
                        <span>Chi nhánh cần quản lý</span>
                      </label>
                      {discovered.branches.length > 0 ? (
                        <select
                          id="connect-branch-select"
                          value={selectedBranchId ?? ""}
                          onChange={(e) => {
                            setSelectedBranchId(e.target.value ? Number(e.target.value) : null);
                            setConfigSavedForSelection(false);
                          }}
                          className="w-full min-h-[44px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none"
                        >
                          {discovered.branches.map((branch) => (
                            <option key={branch.id} value={branch.id}>
                              {branch.name}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <p className="text-sm text-[#526058] rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-3.5 py-2.5">
                          Gian hàng đang dùng chi nhánh mặc định của KiotViet.
                        </p>
                      )}
                      <p className="text-xs text-[#526058]">
                        RetailPilot AI chỉ phân tích dữ liệu thuộc chi nhánh được chọn.
                      </p>
                    </div>

                    {/* Nightly Auto-Sync Schedule */}
                    <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 space-y-2">
                      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                        <label
                          htmlFor="connect-auto-sync"
                          className="inline-flex items-center gap-2.5 text-sm font-medium text-[#111C16] cursor-pointer"
                        >
                          <input
                            id="connect-auto-sync"
                            type="checkbox"
                            checked={autoSyncEnabled}
                            onChange={(e) => {
                              setAutoSyncEnabled(e.target.checked);
                              setConfigSavedForSelection(false);
                            }}
                            className="w-4 h-4 rounded accent-[#0F7B4F] cursor-pointer"
                          />
                          <Clock
                            className="w-4 h-4 text-[#0F7B4F] shrink-0"
                            strokeWidth={1.6}
                            aria-hidden="true"
                          />
                          <span>Tự động đồng bộ mỗi ngày</span>
                        </label>

                        <select
                          aria-label="Khung giờ đồng bộ hằng đêm"
                          value={syncHourVn}
                          disabled={!autoSyncEnabled}
                          onChange={(e) => {
                            setSyncHourVn(Number(e.target.value));
                            setConfigSavedForSelection(false);
                          }}
                          className="min-h-[38px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:opacity-50 text-sm font-medium text-[#111C16] tnum focus:border-[#0F7B4F] focus:outline-none"
                        >
                          {NIGHTLY_HOURS.map((hour) => (
                            <option key={hour} value={hour}>
                              {formatHourLabel(hour)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <p className="text-xs text-[#526058]">
                        Bạn có thể thay đổi thời gian trong mục Tài khoản sau khi kết nối.
                      </p>
                    </div>

                    {/* Step 2 Actions */}
                    <div className="space-y-2.5 pt-1">
                      <div className="flex flex-col-reverse sm:flex-row sm:items-center gap-3">
                        <button
                          type="button"
                          onClick={() => {
                            setStep(1);
                            setStep1Error(null);
                          }}
                          className="min-h-[46px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
                        >
                          <ArrowLeft className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                          <span>Quay lại</span>
                        </button>

                        <button
                          type="button"
                          onClick={() => void runSaveAndBackfill()}
                          className="flex-1 min-h-[46px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
                        >
                          <span>Bắt đầu đồng bộ dữ liệu</span>
                          <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                        </button>
                      </div>
                      <p className="text-center text-xs text-[#526058]">
                        Lần đầu, hệ thống sẽ lấy lịch sử bán hàng tối đa 12 tháng.
                      </p>
                    </div>
                  </div>
                )}

                {step === 3 && (
                  <div className="space-y-5">
                    {syncPhase === "running" && (
                      <div className="space-y-4">
                        <ol
                          aria-label="Tiến trình đồng bộ dữ liệu từ KiotViet"
                          className="rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] divide-y divide-[#E3E7E4]"
                        >
                          {syncStages.map((stage) => {
                            const isDone = stage.status === "done";
                            const isRunning = stage.status === "running";
                            return (
                              <li
                                key={stage.key}
                                className="px-4 py-3 flex items-center justify-between gap-3 text-sm"
                              >
                                <div className="flex items-center gap-3 min-w-0">
                                  {isDone ? (
                                    <CheckCircle2
                                      className="w-4 h-4 text-[#0F7B4F] shrink-0"
                                      strokeWidth={1.9}
                                      aria-hidden="true"
                                    />
                                  ) : isRunning ? (
                                    <Loader2
                                      className="w-4 h-4 text-[#0F7B4F] animate-spin shrink-0"
                                      strokeWidth={1.9}
                                      aria-hidden="true"
                                    />
                                  ) : (
                                    <span
                                      className="w-4 h-4 rounded-full border border-[#D1D8D4] bg-[#F6F7F6] shrink-0"
                                      aria-hidden="true"
                                    />
                                  )}
                                  <span
                                    className={
                                      isRunning || isDone
                                        ? "font-medium text-[#111C16]"
                                        : "text-[#526058]"
                                    }
                                  >
                                    {stage.label}
                                  </span>
                                </div>
                                <span
                                  className={`text-xs font-medium shrink-0 ${
                                    isDone
                                      ? "text-[#0F7B4F]"
                                      : isRunning
                                        ? "text-[#0F7B4F]"
                                        : "text-[#6E7B73]"
                                  }`}
                                >
                                  {isDone ? "Hoàn tất" : isRunning ? "Đang xử lý" : "Chờ"}
                                </span>
                              </li>
                            );
                          })}
                        </ol>

                        <p className="text-xs text-[#526058] text-center leading-relaxed">
                          Lần đồng bộ đầu tiên có thể mất nhiều thời gian hơn tùy vào số lượng hóa
                          đơn của cửa hàng.
                        </p>
                      </div>
                    )}

                    {syncPhase === "done" && syncResult && (
                      <div className="space-y-5">
                        {/* First Value Moment — 3 Real Metrics */}
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                          <div className="rounded-[12px] bg-[#EBF4EF] border border-[#C6DFD2] p-4">
                            <p className="text-2xl font-semibold text-[#0F7B4F] tnum leading-tight">
                              {syncResult.ready_skus_count}
                            </p>
                            <p className="text-xs font-medium text-[#111C16] mt-1">
                              Mặt hàng đang phân tích
                            </p>
                          </div>
                          <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4">
                            <p className="text-2xl font-semibold text-[#111C16] tnum leading-tight">
                              {completeMonthsCount > 0 ? `${completeMonthsCount} tháng` : "Dữ liệu mới"}
                            </p>
                            <p className="text-xs font-medium text-[#526058] mt-1">
                              Lịch sử đầy đủ
                            </p>
                          </div>
                          <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4">
                            <p className="text-2xl font-semibold text-[#111C16] tnum leading-tight">
                              {suppliersCount}
                            </p>
                            <p className="text-xs font-medium text-[#526058] mt-1">
                              Nhà cung cấp
                            </p>
                          </div>
                        </div>

                        {/* Trial Activation Celebration OR Already-Claimed Notice */}
                        {trialJustActivated && (
                          <div className="rounded-[12px] bg-[#EBF4EF] border border-[#C6DFD2] p-4 flex items-start gap-3">
                            <span className="w-8 h-8 rounded-[9px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
                              <Sparkles className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                            </span>
                            <div className="space-y-0.5 min-w-0">
                              <p className="text-sm font-semibold text-[#111C16]">
                                Gói dùng thử miễn phí 14 ngày đã được kích hoạt
                              </p>
                              <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                                Bạn có toàn quyền trải nghiệm dự báo nhu cầu, tối ưu vốn nhập hàng
                                và Trợ lý AI trong{" "}
                                <strong className="text-[#0F7B4F] tnum">
                                  {subscription?.days_remaining ?? 14} ngày
                                </strong>{" "}
                                tới — không tự động thu phí khi hết hạn.
                              </p>
                            </div>
                          </div>
                        )}

                        {trialExpiredAfterSync && (
                          <div className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-2.5">
                            <div className="flex items-start gap-2.5">
                              <AlertTriangle
                                className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                              <div className="space-y-1 min-w-0">
                                <p className="text-sm font-semibold text-[#111C16]">
                                  Gian hàng này đã sử dụng gói dùng thử 14 ngày trước đó
                                </p>
                                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                                  Dữ liệu KiotViet của bạn đã được đồng bộ và lưu an toàn. Vì gian
                                  hàng hoặc email này đã sử dụng lượt dùng thử 14 ngày trước đây,
                                  vui lòng nâng cấp gói dịch vụ để mở khóa toàn bộ tính năng phân
                                  tích và đặt hàng.
                                </p>
                              </div>
                            </div>
                            <div className="pl-6">
                              <Link
                                to="/app/settings?section=billing"
                                className="inline-flex items-center gap-1.5 text-xs sm:text-[13px] font-semibold text-[#9A4A0B] hover:text-[#7C3F0E] hover:underline"
                              >
                                <span>Xem gói cước &amp; nâng cấp</span>
                                <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                              </Link>
                            </div>
                          </div>
                        )}

                        {/* Missing-Cost Data Quality Notice */}
                        {missingCostCount > 0 && (
                          <div className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-2">
                            <div className="flex items-start gap-2.5">
                              <AlertTriangle
                                className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                              <div className="space-y-1 min-w-0">
                                <p className="text-sm font-semibold text-[#111C16] tnum">
                                  {missingCostCount} mặt hàng cần bổ sung giá vốn
                                </p>
                                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                                  Bạn vẫn có thể khám phá kết quả ngay và bổ sung giá vốn trên
                                  KiotViet để nhận gợi ý đầy đủ hơn.
                                </p>
                              </div>
                            </div>
                            <div className="pl-6">
                              <Link
                                to="/app/settings?section=quality"
                                className="inline-flex items-center gap-1 text-xs font-semibold text-[#B45309] hover:underline"
                              >
                                <span>Xem báo cáo chất lượng dữ liệu</span>
                                <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                              </Link>
                            </div>
                          </div>
                        )}

                        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-end gap-3 pt-1">
                          <Link
                            to="/app/settings?section=quality"
                            className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center transition-colors"
                          >
                            Xem chất lượng dữ liệu
                          </Link>
                          <button
                            type="button"
                            onClick={() => navigate("/app", { replace: true })}
                            className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                          >
                            <span>Xem kết quả phân tích</span>
                            <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    )}

                    {syncPhase === "error" && (
                      <div className="space-y-5">
                        <div className="flex items-start gap-3">
                          <div className="w-10 h-10 rounded-[10px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] inline-flex items-center justify-center shrink-0">
                            <AlertCircle className="w-5 h-5" strokeWidth={1.8} aria-hidden="true" />
                          </div>
                          <div className="space-y-1 min-w-0 flex-1">
                            <h2 className="text-base font-semibold text-[#111C16]">
                              {syncError?.title || "Kết nối thành công nhưng chưa tải được dữ liệu"}
                            </h2>
                            <p className="text-sm text-[#526058] leading-relaxed">
                              {syncError?.detail ||
                                "Đồng bộ dữ liệu KiotViet chưa hoàn tất. Vui lòng thử đồng bộ lại."}
                            </p>
                          </div>
                        </div>

                        <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-3.5 py-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                          <Link
                            to="/help#kiotviet-api"
                            className="min-h-[36px] inline-flex items-center font-semibold text-[#0F7B4F] hover:underline"
                          >
                            Xem hướng dẫn khắc phục lỗi
                          </Link>
                          <Link
                            to="/app/settings?section=support"
                            className="min-h-[36px] inline-flex items-center font-semibold text-[#526058] hover:text-[#111C16] hover:underline"
                          >
                            Gửi yêu cầu hỗ trợ
                          </Link>
                        </div>

                        <div className="flex flex-wrap items-center justify-end gap-3 pt-1">
                          <button
                            type="button"
                            onClick={() => setStep(2)}
                            className="min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                          >
                            <ArrowLeft className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                            <span>Quay lại chọn chi nhánh</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => void runSaveAndBackfill({ skipConfigSave: true })}
                            className="min-h-[42px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 cursor-pointer"
                          >
                            <RefreshCw className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                            <span>Đồng bộ lại</span>
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </main>

      <KiotVietApiGuideModal open={guideOpen} onClose={() => setGuideOpen(false)} />
    </div>
  );
}

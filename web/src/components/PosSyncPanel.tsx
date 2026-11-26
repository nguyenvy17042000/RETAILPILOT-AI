import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  BookOpen,
  Building2,
  CheckCircle2,
  History,
  Info,
  Link2,
  Loader2,
  RefreshCw,
  Save,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import {
  ApiError,
  apiRequest,
  type KiotVietBranchOut,
  type PosSyncConfigOut,
  type PosSyncDiscoverResponse,
  type PosSyncRunResponse,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { AlertBanner } from "./AlertBanner";
import { KiotVietApiGuideModal } from "./KiotVietApiGuideModal";
import { Select } from "./Select";
import { SyncProgressBar, type SyncProgressSnapshot } from "./SyncProgressBar";

const SYNC_HOURS: readonly number[] = Array.from({ length: 24 }, (_, idx) => idx);
const EMAIL_LIKE_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const INVALIDATE_KEYS = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["uploads-list"],
  ["dataset-history"],
  ["pos-sync-config"],
] as const;

export interface PosSyncPanelProps {
  onSynced?: () => void;
  /** Incrementing this counter opens the 12-month backfill confirmation modal from sibling sections. */
  externalResyncRequestKey?: number;
}

function formatHourVn(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`;
}

function formatSyncDateTime(iso: string | null | undefined): string {
  if (!iso) {
    return "Chưa đồng bộ";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  try {
    const time = new Intl.DateTimeFormat("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
    const day = new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
    return `${time} · ${day}`;
  } catch {
    return date.toLocaleString("vi-VN");
  }
}

export function PosSyncPanel({
  onSynced,
  externalResyncRequestKey = 0,
}: PosSyncPanelProps) {
  const { user, store, refreshMe } = useAuth();
  const isStaff = (user?.role || "owner").toLowerCase() === "staff";
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  const [isEditing, setIsEditing] = useState(false);
  const [retailerName, setRetailerName] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [selectedBranchId, setSelectedBranchId] = useState<number | null>(null);
  const [discoveredBranches, setDiscoveredBranches] = useState<KiotVietBranchOut[]>([]);
  const [discoverSummary, setDiscoverSummary] = useState<string | null>(null);
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(false);
  const [syncHourVn, setSyncHourVn] = useState(22);

  const [formError, setFormError] = useState<string | null>(null);
  const [clientIdWarning, setClientIdWarning] = useState<string | null>(null);
  const [resyncModalOpen, setResyncModalOpen] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [syncProgress, setSyncProgress] = useState<SyncProgressSnapshot | null>(null);
  const [syncModeLabel, setSyncModeLabel] = useState<"incremental" | "full">("incremental");

  const prevExternalKeyRef = useRef(externalResyncRequestKey);

  useEffect(() => {
    if (
      externalResyncRequestKey > 0 &&
      externalResyncRequestKey !== prevExternalKeyRef.current
    ) {
      prevExternalKeyRef.current = externalResyncRequestKey;
      setResyncModalOpen(true);
    }
  }, [externalResyncRequestKey]);

  const configQuery = useQuery<PosSyncConfigOut>({
    queryKey: ["pos-sync-config"],
    queryFn: () => apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", { method: "GET" }),
    enabled: !isStaff,
  });

  const config = configQuery.data;
  const isConnected = Boolean(
    config &&
      !config.use_test_mode &&
      config.has_credentials &&
      config.retailer_name.trim().length > 0
  );

  // Sync local form fields cleanly from server config (NEVER populate clientId / clientSecret!)
  const hydrateEditFormFromConfig = (cfg: PosSyncConfigOut | undefined) => {
    if (!cfg) {
      return;
    }
    setRetailerName(cfg.retailer_name || "");
    setClientId("");
    setClientSecret("");
    setClientIdWarning(null);
    setAutoSyncEnabled(Boolean(cfg.auto_sync_enabled));
    setSyncHourVn(typeof cfg.sync_hour_vn === "number" ? cfg.sync_hour_vn : 22);
    setSelectedBranchId(cfg.branch_id ?? null);
    setDiscoveredBranches(cfg.branches ?? []);
    setDiscoverSummary(null);
    setFormError(null);
  };

  useEffect(() => {
    if (!config) {
      return;
    }
    if (!isEditing) {
      hydrateEditFormFromConfig(config);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    config?.retailer_name,
    config?.auto_sync_enabled,
    config?.sync_hour_vn,
    config?.branch_id,
    config?.has_credentials,
    config?.use_test_mode,
  ]);

  const branchOptions = useMemo<Array<{ value: string; label: string }>>(() => {
    const list =
      discoveredBranches.length > 0 ? discoveredBranches : (config?.branches ?? []);
    const options: Array<{ value: string; label: string }> = list.map((b) => ({
      value: String(b.id),
      label: b.name,
    }));
    if (
      selectedBranchId !== null &&
      !options.some((o) => o.value === String(selectedBranchId))
    ) {
      options.unshift({
        value: String(selectedBranchId),
        label: config?.branch_name || `Chi nhánh #${selectedBranchId}`,
      });
    }
    return options;
  }, [discoveredBranches, config?.branches, config?.branch_name, selectedBranchId]);

  const hourOptions = useMemo<Array<{ value: string; label: string }>>(
    () =>
      SYNC_HOURS.map((h) => ({
        value: String(h),
        label: `${formatHourVn(h)} mỗi ngày (giờ VN)`,
      })),
    []
  );

  const selectedBranchName = useMemo(() => {
    if (selectedBranchId === null) {
      return config?.branch_name || "";
    }
    const found = branchOptions.find((o) => o.value === String(selectedBranchId));
    return found?.label || config?.branch_name || "";
  }, [selectedBranchId, branchOptions, config?.branch_name]);

  const validateClientIdSafe = (rawValue: string): boolean => {
    const trimmed = rawValue.trim();
    if (!trimmed) {
      setClientIdWarning(null);
      return true;
    }
    const userEmail = (user?.identifier || "").trim().toLowerCase();
    if (EMAIL_LIKE_RE.test(trimmed) || (userEmail && trimmed.toLowerCase() === userEmail)) {
      const msg =
        "Ô Client ID không phải là email đăng nhập. Vui lòng dán mã Client ID lấy từ mục Thiết lập kết nối API trên KiotViet.";
      setClientIdWarning(msg);
      return false;
    }
    setClientIdWarning(null);
    return true;
  };

  const discoverMutation = useMutation({
    mutationFn: () =>
      apiRequest<PosSyncDiscoverResponse>("/api/v1/pos-sync/discover", {
        method: "POST",
        json: {
          retailer_name: retailerName.trim(),
          ...(clientId.trim() ? { client_id: clientId.trim() } : {}),
          ...(clientSecret.trim() ? { client_secret: clientSecret.trim() } : {}),
        },
      }),
    onSuccess: (res) => {
      setFormError(null);
      setDiscoveredBranches(res.branches);
      if (res.branches.length > 0) {
        const keepExisting =
          selectedBranchId !== null && res.branches.some((b) => b.id === selectedBranchId);
        if (!keepExisting) {
          setSelectedBranchId(res.default_branch_id ?? res.branches[0].id);
        }
      }
      setDiscoverSummary(
        `Đã kết nối thành công gian hàng ${res.retailer_name} (${res.product_count} mặt hàng · ${res.branches.length} chi nhánh · ${res.suppliers.length} nhà cung cấp).`
      );
      notify.success("Kết nối KiotViet hợp lệ", res.message, {
        dedupeKey: "pos-sync-discover",
      });
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Không kết nối được với KiotViet. Vui lòng kiểm tra lại thông tin.";
      setFormError(msg);
      setDiscoverSummary(null);
    },
  });

  const saveMutation = useMutation({
    mutationFn: () =>
      apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", {
        method: "PUT",
        json: {
          provider: "kiotviet",
          retailer_name: retailerName.trim(),
          ...(clientId.trim() ? { client_id: clientId.trim() } : {}),
          ...(clientSecret.trim() ? { client_secret: clientSecret.trim() } : {}),
          use_test_mode: false,
          auto_sync_enabled: autoSyncEnabled,
          sync_hour_vn: syncHourVn,
          ...(selectedBranchId !== null ? { branch_id: selectedBranchId } : {}),
          ...(selectedBranchName ? { branch_name: selectedBranchName } : {}),
        },
      }),
    onSuccess: (saved) => {
      queryClient.setQueryData(["pos-sync-config"], saved);
      setClientId("");
      setClientSecret("");
      setClientIdWarning(null);
      setFormError(null);
      setIsEditing(false);
      void refreshMe();
      notify.success("Đã lưu cấu hình kết nối KiotViet", undefined, {
        dedupeKey: "pos-sync-save",
      });
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Chưa lưu được cấu hình kết nối. Vui lòng thử lại.";
      setFormError(msg);
    },
  });

  const runSyncMutation = useMutation({
    mutationFn: async (fullBackfill: boolean) => {
      setSyncModeLabel(fullBackfill ? "full" : "incremental");
      return apiRequest<PosSyncRunResponse>(
        fullBackfill ? "/api/v1/pos-sync/run?full_backfill=true" : "/api/v1/pos-sync/run",
        { method: "POST" }
      );
    },
    onSuccess: async (res) => {
      setResyncModalOpen(false);
      setFormError(null);
      await refreshMe();
      await Promise.all(
        INVALIDATE_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );
      notify.success("Đã đồng bộ dữ liệu KiotViet", res.message, {
        dedupeKey: "pos-sync-run",
      });
      onSynced?.();
    },
    onError: (err) => {
      setResyncModalOpen(false);
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Không thể đồng bộ dữ liệu KiotViet lúc này. Vui lòng thử lại.";
      setFormError(msg);
      void queryClient.invalidateQueries({ queryKey: ["pos-sync-config"] });
      notify.error("Đồng bộ KiotViet thất bại", msg, { dedupeKey: "pos-sync-run" });
    },
  });

  // Poll live sync progress while runSyncMutation is active
  useEffect(() => {
    if (!runSyncMutation.isPending) {
      setSyncProgress(null);
      return;
    }
    let cancelled = false;
    const poll = async () => {
      try {
        const snap = await apiRequest<SyncProgressSnapshot>("/api/v1/pos-sync/progress", {
          method: "GET",
        });
        if (!cancelled) {
          setSyncProgress(snap);
        }
      } catch {
        // Ignore transient polling errors.
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 900);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [runSyncMutation.isPending]);

  const handleDiscoverClick = () => {
    setFormError(null);
    if (!retailerName.trim()) {
      setFormError("Vui lòng nhập Tên gian hàng KiotViet trước khi kiểm tra kết nối.");
      return;
    }
    if (!validateClientIdSafe(clientId)) {
      return;
    }
    if (!config?.has_credentials && (!clientId.trim() || !clientSecret.trim())) {
      setFormError("Vui lòng nhập đầy đủ Client ID và Mã bảo mật để kiểm tra kết nối.");
      return;
    }
    discoverMutation.mutate();
  };

  const handleSaveSubmit = (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);
    if (!retailerName.trim()) {
      setFormError("Vui lòng nhập Tên gian hàng KiotViet.");
      return;
    }
    if (!validateClientIdSafe(clientId)) {
      return;
    }
    if (!config?.has_credentials && (!clientId.trim() || !clientSecret.trim())) {
      setFormError("Vui lòng nhập đầy đủ Client ID và Mã bảo mật KiotViet.");
      return;
    }
    saveMutation.mutate();
  };

  // Staff read-only view
  if (isStaff) {
    const posSummary = store?.pos_sync_summary;
    return (
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
        <div className="flex items-center gap-3">
          <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
            <Link2 className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-base font-semibold text-[#111C16]">Kết nối KiotViet</h2>
            <p className="text-xs text-[#526058]">
              Chỉ Chủ cửa hàng mới có quyền chỉnh sửa khóa kết nối hoặc chạy đồng bộ dữ liệu.
            </p>
          </div>
        </div>
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-3 border-t border-[#E3E7E4] text-sm">
          <div>
            <dt className="text-xs text-[#6E7B73]">Trạng thái</dt>
            <dd className="font-semibold text-[#111C16] mt-0.5">
              {posSummary?.connected ? "Đang kết nối" : "Chưa kết nối"}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-[#6E7B73]">Chi nhánh đang sử dụng</dt>
            <dd className="font-semibold text-[#111C16] mt-0.5">
              {posSummary?.branch_name || "Chi nhánh trung tâm"}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-[#6E7B73]">Lần đồng bộ gần nhất</dt>
            <dd className="font-semibold text-[#111C16] mt-0.5 tnum">
              {formatSyncDateTime(posSummary?.last_synced_at)}
            </dd>
          </div>
        </dl>
      </section>
    );
  }

  if (configQuery.isLoading) {
    return (
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 space-y-4 animate-pulse">
        <div className="h-6 w-48 rounded bg-[#ECEFED]" />
        <div className="grid grid-cols-2 gap-4">
          <div className="h-12 rounded bg-[#F6F7F6]" />
          <div className="h-12 rounded bg-[#F6F7F6]" />
          <div className="h-12 rounded bg-[#F6F7F6]" />
          <div className="h-12 rounded bg-[#F6F7F6]" />
        </div>
      </section>
    );
  }

  const isSyncError = (config?.last_sync_status || "").toLowerCase() === "failed";
  const lastSuccessfulEntry = (config?.sync_history ?? []).find((e) => e.status === "success");
  const lastSuccessTimestamp = lastSuccessfulEntry?.synced_at ?? (!isSyncError ? config?.last_synced_at : null);
  const catalogCount = config?.last_sync_diagnostics?.total_catalog_skus ?? 0;
  const supplierCount = config?.suppliers?.length ?? 0;
  const showEditMode = !isConnected || isEditing;

  return (
    <>
      <section
        aria-label="Kết nối KiotViet"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
      >
        {/* Card Header */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Link2 className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h2 className="text-base sm:text-lg font-semibold text-[#111C16] leading-snug">
                {showEditMode && isConnected ? "Chỉnh sửa kết nối KiotViet" : "Kết nối KiotViet"}
              </h2>
              <div className="flex items-center gap-1.5 mt-0.5 text-xs font-medium">
                {isConnected ? (
                  isSyncError ? (
                    <span className="inline-flex items-center gap-1.5 text-[#C0362C]">
                      <span className="w-1.5 h-1.5 rounded-full bg-[#C0362C]" aria-hidden="true" />
                      <span>Đang kết nối · Lần đồng bộ gần nhất gặp lỗi</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 text-[#0F7B4F]">
                      <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
                      <span>Đang kết nối</span>
                    </span>
                  )
                ) : (
                  <span className="text-[#526058]">Chưa kết nối gian hàng KiotViet</span>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {showEditMode && (
              <button
                type="button"
                onClick={() => setGuideOpen(true)}
                className="min-h-[38px] px-3 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
              >
                <BookOpen className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Hướng dẫn lấy mã KiotViet</span>
              </button>
            )}

            {isConnected && !showEditMode && (
              <button
                type="button"
                disabled={runSyncMutation.isPending}
                onClick={() => {
                  hydrateEditFormFromConfig(config);
                  setIsEditing(true);
                }}
                className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-xs sm:text-sm font-semibold text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
              >
                <SlidersHorizontal className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                <span>Chỉnh sửa</span>
              </button>
            )}

            {isConnected && showEditMode && (
              <button
                type="button"
                disabled={saveMutation.isPending}
                onClick={() => {
                  hydrateEditFormFromConfig(config);
                  setIsEditing(false);
                }}
                className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                <span>Đóng chỉnh sửa</span>
              </button>
            )}
          </div>
        </div>

        {formError && (
          <AlertBanner
            tone="error"
            description={formError}
            closable
            onClose={() => setFormError(null)}
          >
            <Link
              to="/help#kiotviet-api"
              className="inline-block text-xs font-semibold text-[#991B1B] underline underline-offset-2 hover:text-[#7F1D1D]"
            >
              Cần hỗ trợ kết nối? Xem hướng dẫn khắc phục lỗi →
            </Link>
          </AlertBanner>
        )}

        {/* VIEW MODE (Default when already connected) */}
        {!showEditMode ? (
          <div className="space-y-5">
            {isSyncError && config?.last_sync_message && (
              <AlertBanner
                tone="warning"
                title="Lần đồng bộ gần nhất chưa hoàn tất"
                description={`${config.last_sync_message} Dữ liệu phân tích hợp lệ gần nhất của cửa hàng vẫn đang được giữ nguyên.`}
              />
            )}

            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-4 pt-4 border-t border-[#E3E7E4]">
              <div>
                <dt className="text-xs text-[#6E7B73]">Gian hàng</dt>
                <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] mt-0.5 truncate">
                  {config?.retailer_name || "—"}
                </dd>
              </div>

              <div>
                <dt className="text-xs text-[#6E7B73]">Chi nhánh đang sử dụng</dt>
                <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] mt-0.5 truncate">
                  {config?.branch_name || "Chi nhánh trung tâm"}
                </dd>
              </div>

              <div>
                <dt className="text-xs text-[#6E7B73]">Lần đồng bộ thành công gần nhất</dt>
                <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] mt-0.5 tnum">
                  {formatSyncDateTime(lastSuccessTimestamp)}
                </dd>
              </div>

              <div>
                <dt className="text-xs text-[#6E7B73]">Đồng bộ tự động</dt>
                <dd
                  className={`text-sm sm:text-[15px] font-semibold mt-0.5 tnum ${
                    config?.auto_sync_enabled ? "text-[#0F7B4F]" : "text-[#526058]"
                  }`}
                >
                  {config?.auto_sync_enabled
                    ? `Mỗi ngày lúc ${formatHourVn(config.sync_hour_vn)}`
                    : "Đang tắt"}
                </dd>
              </div>

              <div>
                <dt className="text-xs text-[#6E7B73]">Danh mục KiotViet</dt>
                <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] mt-0.5 tnum">
                  {catalogCount > 0 ? `${catalogCount} mặt hàng` : "Chưa có thống kê"}
                </dd>
              </div>

              <div>
                <dt className="text-xs text-[#6E7B73]">Nhà cung cấp</dt>
                <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] mt-0.5 tnum">
                  {supplierCount > 0 ? `${supplierCount} nhà cung cấp` : "Chưa đồng bộ nhà cung cấp"}
                </dd>
              </div>
            </dl>

            {/* Primary & Secondary Sync Actions */}
            <div className="pt-4 border-t border-[#E3E7E4] flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={runSyncMutation.isPending}
                onClick={() => runSyncMutation.mutate(false)}
                className="min-h-[42px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
              >
                <RefreshCw
                  className={`w-4 h-4 shrink-0 ${
                    runSyncMutation.isPending && syncModeLabel === "incremental"
                      ? "animate-spin"
                      : ""
                  }`}
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
                <span>
                  {runSyncMutation.isPending && syncModeLabel === "incremental"
                    ? "Đang đồng bộ..."
                    : "Đồng bộ ngay"}
                </span>
              </button>

              <button
                type="button"
                disabled={runSyncMutation.isPending}
                onClick={() => setResyncModalOpen(true)}
                className="min-h-[42px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-60 text-[#111C16] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
              >
                <History className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Đồng bộ lại lịch sử</span>
              </button>
            </div>

            {runSyncMutation.isPending && (
              <SyncProgressBar
                progress={syncProgress}
                active={runSyncMutation.isPending}
                title={
                  syncModeLabel === "full"
                    ? "Đang đồng bộ lại toàn bộ lịch sử 12 tháng từ KiotViet"
                    : "Đang kéo hóa đơn và tồn kho mới nhất từ KiotViet"
                }
              />
            )}
          </div>
        ) : (
          /* EDIT MODE (Isolated from browser login autofill) */
          <form
            onSubmit={handleSaveSubmit}
            autoComplete="off"
            className="space-y-4 pt-4 border-t border-[#E3E7E4]"
          >
            <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-3.5 py-2.5 text-xs text-[#526058] leading-relaxed">
              Mã bảo mật KiotViet được lưu trữ an toàn và không bao giờ hiển thị lại trên màn
              hình. Nếu chỉ đổi chi nhánh hoặc giờ đồng bộ tự động, bạn có thể để trống 2 ô mã kết
              nối bên dưới.
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor={`${idPrefix}-retailer`}
                className="block text-sm font-semibold text-[#111C16]"
              >
                Tên gian hàng KiotViet
              </label>
              <input
                id={`${idPrefix}-retailer`}
                name="kv_store_slug"
                type="text"
                autoComplete="off"
                spellCheck={false}
                data-lpignore="true"
                data-1p-ignore="true"
                required
                value={retailerName}
                onChange={(event) => setRetailerName(event.target.value)}
                placeholder="Ví dụ: taphoacoba"
                className="w-full min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
              />
              <p className="text-xs text-[#6E7B73]">
                Là phần tên đứng trước <code>.kiotviet.vn</code> trên thanh địa chỉ KiotViet.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label
                  htmlFor={`${idPrefix}-kv-app-key`}
                  className="block text-sm font-semibold text-[#111C16]"
                >
                  Client ID{" "}
                  {config?.has_credentials && (
                    <span className="font-normal text-xs text-[#6E7B73]">(để trống để giữ cũ)</span>
                  )}
                </label>
                <input
                  id={`${idPrefix}-kv-app-key`}
                  name="kv_api_app_key"
                  type="text"
                  inputMode="text"
                  autoComplete="one-time-code"
                  autoCorrect="off"
                  autoCapitalize="off"
                  spellCheck={false}
                  data-lpignore="true"
                  data-1p-ignore="true"
                  data-form-type="other"
                  value={clientId}
                  onChange={(event) => {
                    setClientId(event.target.value);
                    if (clientIdWarning) {
                      validateClientIdSafe(event.target.value);
                    }
                  }}
                  onBlur={() => validateClientIdSafe(clientId)}
                  placeholder={
                    config?.has_credentials
                      ? config.credential_hint || "Đã lưu Client ID"
                      : "Dán Client ID từ KiotViet"
                  }
                  className={`w-full min-h-[42px] px-3 rounded-[10px] border bg-[#FFFFFF] focus:outline-none text-sm text-[#111C16] font-mono ${
                    clientIdWarning
                      ? "border-[#C0362C] focus:border-[#C0362C]"
                      : "border-[#E3E7E4] focus:border-[#0F7B4F]"
                  }`}
                />
                {clientIdWarning && (
                  <p className="text-xs text-[#C0362C] flex items-start gap-1.5 leading-snug">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" strokeWidth={1.8} />
                    <span>{clientIdWarning}</span>
                  </p>
                )}
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor={`${idPrefix}-kv-app-secret`}
                  className="block text-sm font-semibold text-[#111C16]"
                >
                  Mã bảo mật{" "}
                  {config?.has_credentials && (
                    <span className="font-normal text-xs text-[#6E7B73]">(để trống để giữ cũ)</span>
                  )}
                </label>
                <input
                  id={`${idPrefix}-kv-app-secret`}
                  name="kv_api_app_secret"
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  data-lpignore="true"
                  data-1p-ignore="true"
                  data-form-type="other"
                  value={clientSecret}
                  onChange={(event) => setClientSecret(event.target.value)}
                  placeholder={
                    config?.has_credentials
                      ? "•••••••• (đã lưu, để trống nếu giữ cũ)"
                      : "Dán Mã bảo mật từ KiotViet"
                  }
                  className="w-full min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <Link
                to="/help#kiotviet-api"
                className="font-medium text-[#0F7B4F] hover:underline inline-flex items-center gap-1"
              >
                <span>Cần hỗ trợ kết nối? Xem hướng dẫn khắc phục lỗi →</span>
              </Link>
            </div>

            {/* Discover button + status */}
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={discoverMutation.isPending}
                onClick={handleDiscoverClick}
                className="min-h-[38px] px-3.5 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
              >
                {discoverMutation.isPending ? (
                  <Loader2 className="w-4 h-4 animate-spin" strokeWidth={1.8} aria-hidden="true" />
                ) : (
                  <Link2 className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                )}
                <span>
                  {discoverMutation.isPending
                    ? "Đang kiểm tra kết nối..."
                    : "Kiểm tra & tải danh sách chi nhánh"}
                </span>
              </button>
              {discoverSummary && (
                <p className="text-xs text-[#0F7B4F] font-medium">{discoverSummary}</p>
              )}
            </div>

            {/* Branch + Auto-sync schedule */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-3 border-t border-[#E3E7E4]">
              <div className="space-y-1.5">
                <label className="block text-sm font-semibold text-[#111C16]">
                  Chi nhánh đồng bộ
                </label>
                {branchOptions.length > 0 ? (
                  <Select
                    aria-label="Chọn chi nhánh đồng bộ KiotViet"
                    value={selectedBranchId !== null ? String(selectedBranchId) : ""}
                    onChange={(event) =>
                      setSelectedBranchId(event.target.value ? Number(event.target.value) : null)
                    }
                    className="w-full min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
                  >
                    {branchOptions.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </Select>
                ) : (
                  <div className="min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] text-xs text-[#526058] flex items-center gap-2">
                    <Building2 className="w-4 h-4 text-[#6E7B73] shrink-0" strokeWidth={1.6} />
                    <span>Bấm &ldquo;Kiểm tra &amp; tải danh sách chi nhánh&rdquo; ở trên</span>
                  </div>
                )}
              </div>

              <div className="space-y-1.5">
                <label className="block text-sm font-semibold text-[#111C16]">
                  Giờ đồng bộ tự động
                </label>
                <Select
                  aria-label="Chọn giờ đồng bộ tự động mỗi ngày"
                  value={String(syncHourVn)}
                  onChange={(event) => setSyncHourVn(Number(event.target.value))}
                  disabled={!autoSyncEnabled}
                  className="w-full min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] text-sm text-[#111C16] tnum"
                >
                  {hourOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] px-4 py-3">
              <div className="space-y-0.5">
                <p id={`${idPrefix}-autosync-lbl`} className="text-sm font-semibold text-[#111C16]">
                  Tự động đồng bộ hóa đơn &amp; tồn kho mỗi đêm
                </p>
                <p className="text-xs text-[#526058]">
                  Tự động cập nhật tồn kho mới nhất vào khung giờ bạn chọn để sáng hôm sau luôn có
                  gợi ý nhập hàng sẵn sàng.
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={autoSyncEnabled}
                aria-labelledby={`${idPrefix}-autosync-lbl`}
                onClick={() => setAutoSyncEnabled((prev) => !prev)}
                className={`w-11 h-6 px-0.5 rounded-full inline-flex items-center transition-colors cursor-pointer shrink-0 ${
                  autoSyncEnabled ? "bg-[#0F7B4F] justify-end" : "bg-[#D4DAD6] justify-start"
                }`}
              >
                <span className="w-5 h-5 rounded-full bg-[#FFFFFF] shadow-[0_1px_2px_rgba(0,0,0,0.18)] inline-block" />
              </button>
            </div>

            <div className="pt-2 flex flex-wrap items-center justify-end gap-2.5">
              {isConnected && (
                <button
                  type="button"
                  disabled={saveMutation.isPending}
                  onClick={() => {
                    hydrateEditFormFromConfig(config);
                    setIsEditing(false);
                  }}
                  className="min-h-[42px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-semibold text-[#111C16] cursor-pointer"
                >
                  Hủy
                </button>
              )}
              <button
                type="submit"
                disabled={saveMutation.isPending || Boolean(clientIdWarning)}
                className="min-h-[42px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
              >
                <Save className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>{saveMutation.isPending ? "Đang lưu..." : "Lưu cấu hình"}</span>
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Confirmation Modal: Full 12-Month History Resync */}
      {resyncModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby={`${idPrefix}-resync-title`}
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[1px] flex items-center justify-center p-4"
        >
          <div className="rp-modal-in w-full max-w-[520px] rounded-[14px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_20px_48px_rgba(17,28,22,0.18)] p-5 sm:p-6 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                  <History className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
                </span>
                <h3
                  id={`${idPrefix}-resync-title`}
                  className="text-base sm:text-lg font-semibold text-[#111C16]"
                >
                  Đồng bộ lại lịch sử bán hàng?
                </h3>
              </div>
              <button
                type="button"
                disabled={runSyncMutation.isPending}
                onClick={() => setResyncModalOpen(false)}
                aria-label="Đóng hộp thoại"
                className="w-8 h-8 rounded-[8px] hover:bg-[#F6F7F6] text-[#526058] inline-flex items-center justify-center cursor-pointer"
              >
                <X className="w-4 h-4" strokeWidth={1.7} />
              </button>
            </div>

            <p className="text-sm text-[#526058] leading-relaxed">
              Hệ thống sẽ tải lại dữ liệu bán hàng trong 12 tháng gần nhất từ KiotViet và cập nhật
              kết quả phân tích.
            </p>

            <ul className="space-y-2 rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3.5 text-sm text-[#111C16]">
              <li className="flex items-start gap-2">
                <CheckCircle2
                  className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                  strokeWidth={2}
                  aria-hidden="true"
                />
                <span>Cập nhật toàn bộ hóa đơn, giá vốn và dữ liệu tồn kho mới nhất.</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2
                  className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                  strokeWidth={2}
                  aria-hidden="true"
                />
                <span>Tính toán lại dự báo bán hàng và gợi ý nhập hàng cho cửa hàng.</span>
              </li>
              <li className="flex items-start gap-2 text-[#526058]">
                <Info
                  className="w-4 h-4 text-[#6E7B73] shrink-0 mt-0.5"
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
                <span>Có thể mất nhiều thời gian hơn đồng bộ thông thường (khoảng 15–45 giây).</span>
              </li>
            </ul>

            <div className="pt-1 flex items-center justify-end gap-2.5">
              <button
                type="button"
                disabled={runSyncMutation.isPending}
                onClick={() => setResyncModalOpen(false)}
                className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-sm font-semibold text-[#111C16] cursor-pointer"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={runSyncMutation.isPending}
                onClick={() => runSyncMutation.mutate(true)}
                className="min-h-[40px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 cursor-pointer"
              >
                {runSyncMutation.isPending && (
                  <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                )}
                <span>{runSyncMutation.isPending ? "Đang đồng bộ..." : "Bắt đầu đồng bộ"}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      <KiotVietApiGuideModal open={guideOpen} onClose={() => setGuideOpen(false)} />
    </>
  );
}

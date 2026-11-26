import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  CheckCircle2,
  Cloud,
  Database,
  Flag,
  Loader2,
  Mail,
  Megaphone,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Server,
  Sliders,
  Trash2,
  X,
} from "lucide-react";
import { useId, useState, type FormEvent } from "react";

import { ApiError } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { AlertBanner } from "../AlertBanner";
import { ConfirmModal } from "../ConfirmModal";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatKiotVietHealthLabel,
  isLiveServiceStatus,
  type AdminSystemHealthOut,
  type FeatureFlagOut,
  type SystemAnnouncementOut,
} from "./types";

export interface AdminConfigTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

const CORE_PLAN_CODES = ["trial", "starter_monthly", "starter_yearly", "vip"] as const;

const SEVERITY_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "info", label: "Thông tin" },
  { value: "warning", label: "Cảnh báo" },
  { value: "maintenance", label: "Bảo trì" },
  { value: "success", label: "Cập nhật / Tin vui" },
];

const AUDIENCE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "all", label: "Tất cả (kể cả khách vãng lai)" },
  { value: "authenticated", label: "Tất cả người dùng đã đăng nhập" },
  { value: "trial", label: "Cửa hàng đang dùng thử" },
  { value: "paid", label: "Cửa hàng trả phí / VIP" },
  { value: "expired", label: "Cửa hàng hết hạn / Chờ kích hoạt" },
];

const ROLLOUT_MODE_OPTIONS: Array<{ value: string; label: string; desc: string }> = [
  { value: "all", label: "Toàn bộ cửa hàng", desc: "Mở cho mọi cửa hàng trừ danh sách bị tắt." },
  { value: "plans", label: "Theo gói dịch vụ", desc: "Chỉ mở cho các gói đã chọn (và cửa hàng ưu tiên)." },
  { value: "stores", label: "Theo cửa hàng chỉ định", desc: "Chỉ mở cho danh sách mã cửa hàng ưu tiên." },
  { value: "off", label: "Tắt tạm thời", desc: "Tắt hoàn toàn trên toàn hệ thống." },
];

function getSeverityBadge(severity: string): { label: string; className: string } {
  const norm = (severity || "").toLowerCase();
  if (norm === "maintenance") {
    return {
      label: "Bảo trì",
      className: "bg-[#FFF8EB] text-[#9A4A0B] border-[#E7C78C]",
    };
  }
  if (norm === "warning") {
    return {
      label: "Cảnh báo",
      className: "bg-[#FFFBF2] text-[#B45309] border-[#EFE0C4]",
    };
  }
  if (norm === "success") {
    return {
      label: "Tin vui",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
    };
  }
  return {
    label: "Thông tin",
    className: "bg-[#F6F8F7] text-[#526058] border-[#D7E1DC]",
  };
}

function getAudienceLabel(audience: string): string {
  const found = AUDIENCE_OPTIONS.find((opt) => opt.value === audience);
  return found ? found.label : audience;
}

function getRolloutLabel(mode: string): string {
  if (mode === "all") return "Toàn bộ cửa hàng";
  if (mode === "plans") return "Theo gói dịch vụ";
  if (mode === "stores") return "Theo ID cửa hàng";
  if (mode === "off") return "Tắt hoàn toàn";
  return mode;
}

function toDatetimeLocalValue(iso: string | null | undefined): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(
    dt.getHours()
  )}:${pad(dt.getMinutes())}`;
}

function toIsoOrNull(localValue: string): string | null {
  const trimmed = localValue.trim();
  if (!trimmed) return null;
  const dt = new Date(trimmed);
  if (Number.isNaN(dt.getTime())) return null;
  return dt.toISOString();
}

function validateSafeCtaUrlClient(rawUrl: string): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  const low = trimmed.toLowerCase();
  if (low.startsWith("javascript:") || low.startsWith("data:") || low.startsWith("vbscript:")) {
    return "URL nút hành động không an toàn.";
  }
  if (trimmed.startsWith("//")) {
    return "URL tương đối không được bắt đầu bằng '//'.";
  }
  if (trimmed.startsWith("/") || low.startsWith("https://") || low.startsWith("http://")) {
    return null;
  }
  return "URL nút hành động phải bắt đầu bằng '/', 'https://' hoặc 'http://'.";
}

function parsePositiveStoreIds(
  raw: string,
  fieldLabel: string
): { ids: number[]; error: string | null } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ids: [], error: null };
  }
  const tokens = trimmed
    .split(/[,\s]+/)
    .map((t) => t.trim())
    .filter(Boolean);
  const seen = new Set<number>();
  const ids: number[] = [];
  for (const token of tokens) {
    if (!/^\d+$/.test(token)) {
      return {
        ids: [],
        error: `${fieldLabel} chỉ chấp nhận các ID số nguyên dương, ngăn cách bằng dấu phẩy.`,
      };
    }
    const parsed = Number.parseInt(token, 10);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      return {
        ids: [],
        error: `${fieldLabel} chỉ chấp nhận ID cửa hàng lớn hơn 0.`,
      };
    }
    if (!seen.has(parsed)) {
      seen.add(parsed);
      ids.push(parsed);
    }
  }
  return { ids, error: null };
}

function getSystemHealthBadge(status: string): { label: string; className: string } {
  const norm = (status || "").toLowerCase();
  if (norm === "healthy") {
    return {
      label: "Hệ thống ổn định",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
    };
  }
  if (norm === "degraded") {
    return {
      label: "Suy giảm một phần",
      className: "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]",
    };
  }
  return {
    label: "Đang có lỗi",
    className: "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]",
  };
}

export function AdminConfigTab({ adminKey, onActionError }: AdminConfigTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  // --- Khối 1: System Health & Background Jobs ---
  const [probeEdge, setProbeEdge] = useState(false);
  const [forcePosSync, setForcePosSync] = useState(true);
  const [posRunResult, setPosRunResult] = useState<Record<string, unknown> | null>(null);

  const healthQuery = useQuery<AdminSystemHealthOut, ApiError>({
    queryKey: ["admin-system-health", adminKey, probeEdge],
    queryFn: () =>
      adminFetch<AdminSystemHealthOut>(
        `/api/v1/admin/system/health?probe_edge=${probeEdge ? "true" : "false"}`,
        adminKey
      ),
  });

  const edgeProbeMutation = useMutation<AdminSystemHealthOut, ApiError>({
    mutationFn: () =>
      adminFetch<AdminSystemHealthOut>(
        "/api/v1/admin/system/health?probe_edge=true",
        adminKey
      ),
    onSuccess: (res) => {
      onActionError(null);
      setProbeEdge(true);
      queryClient.setQueryData(["admin-system-health", adminKey, true], res);
      const edge = res.cloudflare_edge;
      const edgeOk = Boolean(edge && typeof edge === "object" && "ok" in edge && edge.ok);
      const edgeMsg =
        edge && typeof edge === "object" && "message" in edge && typeof edge.message === "string"
          ? edge.message
          : null;
      if (edgeOk) {
        notify.success("Hạ tầng đám mây (Cloudflare) đang hoạt động bình thường.");
      } else {
        notify.info(edgeMsg || "Hạ tầng đám mây chưa cấu hình hoặc chưa phản hồi.");
      }
    },
    onError: (err) => {
      const msg = err.detail || "Không kiểm tra được hạ tầng đám mây.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const posRunMutation = useMutation<Record<string, unknown>, ApiError, boolean>({
    mutationFn: (forceAll) =>
      adminFetch<Record<string, unknown>>(
        `/api/v1/admin/pos-sync/run-scheduled?force_all_enabled=${forceAll ? "true" : "false"}`,
        adminKey,
        "POST"
      ),
    onSuccess: (res) => {
      onActionError(null);
      setPosRunResult(res);
      notify.success("Đã chạy tiến trình đồng bộ KiotViet theo lịch toàn hệ thống.");
      void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-system-health"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-kiotviet-connections"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
    onError: (err) => {
      const msg = err.detail || "Không kích hoạt được đồng bộ KiotViet.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  // --- Khối 2: System Announcements CRUD ---
  const announcementsQuery = useQuery<SystemAnnouncementOut[], ApiError>({
    queryKey: ["admin-announcements", adminKey],
    queryFn: () =>
      adminFetch<SystemAnnouncementOut[]>("/api/v1/admin/announcements", adminKey),
  });

  const [annModalOpen, setAnnModalOpen] = useState(false);
  const [editingAnn, setEditingAnn] = useState<SystemAnnouncementOut | null>(null);
  const [annTitle, setAnnTitle] = useState("");
  const [annMessage, setAnnMessage] = useState("");
  const [annSeverity, setAnnSeverity] = useState("info");
  const [annAudience, setAnnAudience] = useState("authenticated");
  const [annCtaLabel, setAnnCtaLabel] = useState("");
  const [annCtaUrl, setAnnCtaUrl] = useState("");
  const [annStartsAt, setAnnStartsAt] = useState("");
  const [annEndsAt, setAnnEndsAt] = useState("");
  const [annIsDismissible, setAnnIsDismissible] = useState(true);
  const [annIsActive, setAnnIsActive] = useState(true);
  const [annFormError, setAnnFormError] = useState<string | null>(null);
  const [deleteAnnTarget, setDeleteAnnTarget] = useState<SystemAnnouncementOut | null>(null);

  const openCreateAnnModal = () => {
    setEditingAnn(null);
    setAnnTitle("");
    setAnnMessage("");
    setAnnSeverity("info");
    setAnnAudience("authenticated");
    setAnnCtaLabel("");
    setAnnCtaUrl("");
    setAnnStartsAt("");
    setAnnEndsAt("");
    setAnnIsDismissible(true);
    setAnnIsActive(true);
    setAnnFormError(null);
    setAnnModalOpen(true);
  };

  const openEditAnnModal = (item: SystemAnnouncementOut) => {
    setEditingAnn(item);
    setAnnTitle(item.title);
    setAnnMessage(item.message);
    setAnnSeverity(item.severity || "info");
    setAnnAudience(item.audience || "authenticated");
    setAnnCtaLabel(item.cta_label ?? "");
    setAnnCtaUrl(item.cta_url ?? "");
    setAnnStartsAt(toDatetimeLocalValue(item.starts_at));
    setAnnEndsAt(toDatetimeLocalValue(item.ends_at));
    setAnnIsDismissible(item.is_dismissible);
    setAnnIsActive(item.is_active);
    setAnnFormError(null);
    setAnnModalOpen(true);
  };

  const invalidateAnnouncements = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-announcements"] });
    void queryClient.invalidateQueries({ queryKey: ["system-announcements-active"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
  };

  const saveAnnouncementMutation = useMutation<
    SystemAnnouncementOut,
    ApiError,
    { id?: number; payload: Record<string, unknown> }
  >({
    mutationFn: ({ id, payload }) =>
      id
        ? adminFetch<SystemAnnouncementOut>(
            `/api/v1/admin/announcements/${id}`,
            adminKey,
            "PATCH",
            payload
          )
        : adminFetch<SystemAnnouncementOut>(
            "/api/v1/admin/announcements",
            adminKey,
            "POST",
            payload
          ),
    onSuccess: (saved, vars) => {
      onActionError(null);
      setAnnModalOpen(false);
      setEditingAnn(null);
      setAnnFormError(null);
      invalidateAnnouncements();
      notify.success(
        vars.id
          ? `Đã cập nhật thông báo "${saved.title}".`
          : `Đã tạo thông báo "${saved.title}".`
      );
    },
    onError: (err) => {
      const msg = err.detail || "Không lưu được thông báo hệ thống.";
      onActionError(msg);
      setAnnFormError(msg);
      notify.error(msg);
    },
  });

  const toggleAnnouncementActiveMutation = useMutation<
    SystemAnnouncementOut,
    ApiError,
    { id: number; isActive: boolean }
  >({
    mutationFn: ({ id, isActive }) =>
      adminFetch<SystemAnnouncementOut>(
        `/api/v1/admin/announcements/${id}`,
        adminKey,
        "PATCH",
        { is_active: isActive }
      ),
    onSuccess: (updated) => {
      onActionError(null);
      invalidateAnnouncements();
      notify.success(
        updated.is_active
          ? `Đã bật hiển thị thông báo "${updated.title}".`
          : `Đã tạm tắt thông báo "${updated.title}".`
      );
    },
    onError: (err) => {
      const msg = err.detail || "Không đổi được trạng thái thông báo.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const deleteAnnouncementMutation = useMutation<unknown, ApiError, number>({
    mutationFn: (id) =>
      adminFetch(`/api/v1/admin/announcements/${id}`, adminKey, "DELETE"),
    onSuccess: () => {
      onActionError(null);
      const deletedTitle = deleteAnnTarget?.title || "";
      setDeleteAnnTarget(null);
      invalidateAnnouncements();
      notify.success(
        deletedTitle ? `Đã xóa thông báo "${deletedTitle}".` : "Đã xóa thông báo hệ thống."
      );
    },
    onError: (err) => {
      const msg = err.detail || "Không xóa được thông báo hệ thống.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const handleSaveAnnouncement = (event: FormEvent) => {
    event.preventDefault();
    if (saveAnnouncementMutation.isPending) return;

    const cleanTitle = annTitle.trim();
    const cleanMessage = annMessage.trim();
    if (!cleanTitle) {
      setAnnFormError("Vui lòng nhập tiêu đề thông báo.");
      return;
    }
    if (!cleanMessage) {
      setAnnFormError("Vui lòng nhập nội dung thông báo.");
      return;
    }
    const ctaUrlErr = validateSafeCtaUrlClient(annCtaUrl);
    if (ctaUrlErr) {
      setAnnFormError(ctaUrlErr);
      return;
    }

    const startsIso = toIsoOrNull(annStartsAt);
    const endsIso = toIsoOrNull(annEndsAt);
    if (startsIso && endsIso && new Date(endsIso).getTime() <= new Date(startsIso).getTime()) {
      setAnnFormError("Thời điểm kết thúc thông báo phải sau thời điểm bắt đầu.");
      return;
    }

    saveAnnouncementMutation.mutate({
      id: editingAnn?.id,
      payload: {
        title: cleanTitle,
        message: cleanMessage,
        severity: annSeverity,
        audience: annAudience,
        cta_label: annCtaLabel.trim() || null,
        cta_url: annCtaUrl.trim() || null,
        is_dismissible: annIsDismissible,
        is_active: annIsActive,
        starts_at: startsIso,
        ends_at: endsIso,
      },
    });
  };

  // --- Khối 3: Feature Flags ---
  const flagsQuery = useQuery<FeatureFlagOut[], ApiError>({
    queryKey: ["admin-feature-flags", adminKey],
    queryFn: () =>
      adminFetch<FeatureFlagOut[]>("/api/v1/admin/feature-flags", adminKey),
  });

  const [editingFlagKey, setEditingFlagKey] = useState<string | null>(null);
  const [flagEnabledDraft, setFlagEnabledDraft] = useState(true);
  const [flagModeDraft, setFlagModeDraft] = useState<string>("all");
  const [flagPlansDraft, setFlagPlansDraft] = useState<string[]>([]);
  const [flagAllowedIdsInput, setFlagAllowedIdsInput] = useState("");
  const [flagBlockedIdsInput, setFlagBlockedIdsInput] = useState("");
  const [flagEditorError, setFlagEditorError] = useState<string | null>(null);

  const openFlagEditor = (flag: FeatureFlagOut) => {
    if (editingFlagKey === flag.flag_key) {
      setEditingFlagKey(null);
      setFlagEditorError(null);
      return;
    }
    setEditingFlagKey(flag.flag_key);
    setFlagEnabledDraft(flag.is_enabled);
    setFlagModeDraft(flag.rollout_mode || "all");
    setFlagPlansDraft([...(flag.allowed_plans || [])]);
    setFlagAllowedIdsInput((flag.allowed_store_ids || []).join(", "));
    setFlagBlockedIdsInput((flag.blocked_store_ids || []).join(", "));
    setFlagEditorError(null);
  };

  const invalidateFlags = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-feature-flags"] });
    void queryClient.invalidateQueries({ queryKey: ["system-features"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
  };

  const updateFlagMutation = useMutation<
    FeatureFlagOut,
    ApiError,
    { flagKey: string; payload: Record<string, unknown>; closeEditor?: boolean }
  >({
    mutationFn: ({ flagKey, payload }) =>
      adminFetch<FeatureFlagOut>(
        `/api/v1/admin/feature-flags/${encodeURIComponent(flagKey)}`,
        adminKey,
        "PATCH",
        payload
      ),
    onSuccess: (updated, vars) => {
      onActionError(null);
      setFlagEditorError(null);
      if (vars.closeEditor) {
        setEditingFlagKey(null);
      }
      invalidateFlags();
      notify.success(`Đã cập nhật tính năng "${updated.name}".`);
    },
    onError: (err) => {
      const msg = err.detail || "Không cập nhật được cấu hình tính năng hệ thống.";
      onActionError(msg);
      setFlagEditorError(msg);
      notify.error(msg);
    },
  });

  const handleSaveFlagEditor = (event: FormEvent, flagKey: string) => {
    event.preventDefault();
    if (updateFlagMutation.isPending) return;

    const allowedParsed = parsePositiveStoreIds(
      flagAllowedIdsInput,
      "Danh sách cửa hàng ưu tiên"
    );
    if (allowedParsed.error) {
      setFlagEditorError(allowedParsed.error);
      return;
    }

    const blockedParsed = parsePositiveStoreIds(
      flagBlockedIdsInput,
      "Danh sách cửa hàng bị tắt"
    );
    if (blockedParsed.error) {
      setFlagEditorError(blockedParsed.error);
      return;
    }

    updateFlagMutation.mutate({
      flagKey,
      closeEditor: true,
      payload: {
        is_enabled: flagEnabledDraft,
        rollout_mode: flagModeDraft,
        allowed_plans: flagPlansDraft,
        allowed_store_ids: allowedParsed.ids,
        blocked_store_ids: blockedParsed.ids,
      },
    });
  };

  const togglePlanInDraft = (planCode: string) => {
    setFlagPlansDraft((prev) =>
      prev.includes(planCode) ? prev.filter((p) => p !== planCode) : [...prev, planCode]
    );
  };

  // Safe extraction for Khối 1 scheduler/edge fields
  const health = healthQuery.data;
  const scheduler = (health?.scheduler ?? {}) as Record<string, unknown>;
  const schedulerEnabled = Boolean(scheduler.enabled ?? scheduler.enabled_in_web ?? false);
  const schedulerStale = Boolean(scheduler.heartbeat_stale ?? scheduler.is_stale ?? false);
  const schedulerRunning = Boolean(scheduler.running ?? scheduler.is_running ?? false);
  const schedulerStatus = typeof scheduler.status === "string" ? scheduler.status : "idle";
  const schedulerMode = typeof scheduler.mode === "string" ? scheduler.mode : "";
  const schedulerPollSec =
    typeof scheduler.poll_interval_seconds === "number" ? scheduler.poll_interval_seconds : null;
  const lastTickAt = typeof scheduler.last_tick_at === "string" ? scheduler.last_tick_at : null;
  const lastTickDurationMs =
    typeof scheduler.last_tick_duration_ms === "number" ? scheduler.last_tick_duration_ms : null;
  const lastTickSummary =
    scheduler.last_tick_summary && typeof scheduler.last_tick_summary === "object"
      ? (scheduler.last_tick_summary as Record<string, unknown>)
      : null;
  const lastTickError =
    typeof scheduler.last_tick_error === "string" && scheduler.last_tick_error.trim()
      ? scheduler.last_tick_error.trim()
      : null;

  const edgeData =
    health?.cloudflare_edge && typeof health.cloudflare_edge === "object"
      ? (health.cloudflare_edge as Record<string, unknown>)
      : null;
  const edgeOk = Boolean(edgeData?.ok);
  const edgeUrl = typeof edgeData?.edge_url === "string" ? edgeData.edge_url : "";
  const edgeHostname =
    typeof edgeData?.public_hostname === "string" ? edgeData.public_hostname : "";
  const edgeMessage = typeof edgeData?.message === "string" ? edgeData.message : "";
  const edgeServices =
    edgeData?.services && typeof edgeData.services === "object"
      ? (edgeData.services as Record<string, unknown>)
      : null;

  const emailQueue = health?.email_queue ?? {};
  const kiotvietSummary = health?.kiotviet_summary ?? {};

  return (
    <div className="space-y-6">
      {/* KHỐI 1 — Sức khỏe hệ thống & Tác vụ nền */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Server className="w-4.5 h-4.5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold text-[#111C16]">
                  Khối 1 — Sức khỏe hệ thống &amp; Tác vụ nền
                </h2>
                {health && (
                  <span
                    className={`px-2.5 py-0.5 rounded-full border text-xs font-semibold ${
                      getSystemHealthBadge(health.status).className
                    }`}
                  >
                    {getSystemHealthBadge(health.status).label}
                  </span>
                )}
              </div>
              <p className="text-xs text-[#526058]">
                Kiểm tra trực tiếp cơ sở dữ liệu, tiến trình chạy nền, hàng đợi email, kết nối
                KiotViet và hạ tầng đám mây (Cloudflare).
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={edgeProbeMutation.isPending}
              onClick={() => edgeProbeMutation.mutate()}
              className="min-h-[36px] px-3.5 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              {edgeProbeMutation.isPending ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Cloud className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
              )}
              <span>
                {edgeProbeMutation.isPending ? "Đang kiểm tra..." : "Kiểm tra hạ tầng đám mây"}
              </span>
            </button>

            <button
              type="button"
              disabled={healthQuery.isFetching}
              onClick={() => void healthQuery.refetch()}
              className="min-h-[36px] px-3 rounded-[9px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${healthQuery.isFetching ? "animate-spin" : ""}`}
                strokeWidth={1.7}
                aria-hidden="true"
              />
              <span>Làm mới</span>
            </button>
          </div>
        </div>

        {healthQuery.isLoading ? (
          <div className="py-6 flex items-center gap-2 text-sm text-[#526058]">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            <span>Đang kiểm tra sức khỏe hệ thống...</span>
          </div>
        ) : healthQuery.isError ? (
          <AlertBanner
            tone="error"
            title="Không tải được thông tin sức khỏe hệ thống"
            description={healthQuery.error.detail || "Vui lòng thử lại."}
          />
        ) : health ? (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
              {/* Database Card */}
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#526058] inline-flex items-center gap-1.5">
                    <Database className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.8} aria-hidden="true" />
                    Cơ sở dữ liệu
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                      health.database_ok
                        ? "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]"
                        : "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]"
                    }`}
                  >
                    {health.database_ok ? "Sẵn sàng" : "Mất kết nối"}
                  </span>
                </div>
                <div className="text-lg font-bold text-[#111C16] tnum">
                  {Number.isFinite(health.database_latency_ms)
                    ? `${health.database_latency_ms.toFixed(1)} ms`
                    : "—"}
                </div>
                <div className="text-xs text-[#526058] space-y-0.5">
                  <p>
                    Dialect: <strong className="font-mono text-[#111C16]">{health.database_dialect}</strong>
                  </p>
                  <p>
                    Môi trường: <strong className="font-mono text-[#111C16]">{health.app_env}</strong>
                  </p>
                </div>
                {health.database_error && (
                  <p className="text-xs text-[#C0362C] break-words">{health.database_error}</p>
                )}
              </div>

              {/* Scheduler Heartbeat Card */}
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#526058] inline-flex items-center gap-1.5">
                    <Activity className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.8} aria-hidden="true" />
                    Tiến trình chạy nền tự động
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                      lastTickError || schedulerStatus === "error"
                        ? "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]"
                        : schedulerStale
                          ? "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]"
                          : schedulerRunning
                            ? "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]"
                            : "bg-[#F1F3F1] text-[#526058] border-[#E3E7E4]"
                    }`}
                  >
                    {lastTickError || schedulerStatus === "error"
                      ? "Có lỗi xử lý"
                      : schedulerStale
                        ? "Phản hồi chậm"
                        : schedulerRunning
                          ? "Đang hoạt động"
                          : "Chờ / Tắt"}
                  </span>
                </div>

                <div className="text-xs text-[#526058] space-y-1">
                  <p>
                    Chạy cùng web:{" "}
                    <strong className="text-[#111C16]">{schedulerEnabled ? "Bật" : "Tắt"}</strong>
                    {schedulerMode ? ` · Chế độ: ${schedulerMode}` : ""}
                  </p>
                  <p className="tnum">
                    Lần chạy gần nhất: <strong className="text-[#111C16]">{formatDateTimeVn(lastTickAt)}</strong>
                  </p>
                  <p className="tnum">
                    Thời lượng:{" "}
                    <strong className="text-[#111C16]">
                      {lastTickDurationMs !== null ? `${lastTickDurationMs} ms` : "—"}
                    </strong>
                    {schedulerPollSec !== null ? ` · Chu kỳ ${schedulerPollSec}s` : ""}
                  </p>
                </div>

                {lastTickSummary && Object.keys(lastTickSummary).length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {Object.entries(lastTickSummary).map(([k, v]) => (
                      <span
                        key={k}
                        className="px-1.5 py-0.5 rounded-[5px] bg-[#FFFFFF] border border-[#E3E7E4] text-[10px] font-mono text-[#526058] tnum"
                      >
                        {k}: {String(v)}
                      </span>
                    ))}
                  </div>
                )}

                {lastTickError && (
                  <p className="rounded-[7px] bg-[#FEF2F2] border border-[#FECACA] px-2.5 py-1.5 text-[11px] text-[#C0362C] break-words">
                    {lastTickError}
                  </p>
                )}
              </div>

              {/* Email Queue Card */}
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#526058] inline-flex items-center gap-1.5">
                    <Mail className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.8} aria-hidden="true" />
                    Hàng đợi Email
                  </span>
                  <span className="text-[11px] text-[#6E7B73]">24 giờ gần nhất</span>
                </div>

                <dl className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-[7px] bg-[#FFFFFF] border border-[#E3E7E4] px-2.5 py-1.5">
                    <dt className="text-[11px] text-[#6E7B73]">Đang chờ</dt>
                    <dd className="font-bold text-[#111C16] tnum text-sm">
                      {emailQueue.queued ?? 0}
                    </dd>
                  </div>
                  <div className="rounded-[7px] bg-[#FFFFFF] border border-[#E3E7E4] px-2.5 py-1.5">
                    <dt className="text-[11px] text-[#6E7B73]">Đang thử lại</dt>
                    <dd className="font-bold text-[#9A4A0B] tnum text-sm">
                      {emailQueue.retrying ?? 0}
                    </dd>
                  </div>
                  <div className="rounded-[7px] bg-[#FFFFFF] border border-[#E3E7E4] px-2.5 py-1.5">
                    <dt className="text-[11px] text-[#6E7B73]">Lỗi (24h)</dt>
                    <dd
                      className={`font-bold tnum text-sm ${
                        (emailQueue.failed_24h ?? 0) > 0 ? "text-[#C0362C]" : "text-[#111C16]"
                      }`}
                    >
                      {emailQueue.failed_24h ?? 0}
                    </dd>
                  </div>
                  <div className="rounded-[7px] bg-[#FFFFFF] border border-[#E3E7E4] px-2.5 py-1.5">
                    <dt className="text-[11px] text-[#6E7B73]">Đã gửi (24h)</dt>
                    <dd className="font-bold text-[#0F7B4F] tnum text-sm">
                      {emailQueue.sent_24h ?? 0}
                    </dd>
                  </div>
                </dl>
              </div>

              {/* KiotViet Summary Card */}
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/60 p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#526058]">
                    Tổng quan KiotViet
                  </span>
                  <span className="text-[11px] text-[#6E7B73] tnum">
                    {formatDateTimeVn(health.checked_at)}
                  </span>
                </div>

                {Object.keys(kiotvietSummary).length === 0 ? (
                  <p className="text-xs text-[#6E7B73]">Chưa có dữ liệu kết nối KiotViet.</p>
                ) : (
                  <dl className="space-y-1.5 text-xs">
                    {Object.entries(kiotvietSummary).map(([key, count]) => {
                      const label =
                        key === "total"
                          ? "Tổng kết nối"
                          : key === "connected"
                            ? "Đã cấu hình"
                            : key === "auto_sync_enabled"
                              ? "Bật tự động sync"
                              : formatKiotVietHealthLabel(key);
                      return (
                        <div key={key} className="flex items-center justify-between gap-2">
                          <dt className="text-[#526058]">{label}</dt>
                          <dd
                            className={`font-semibold tnum ${
                              key === "failed" && count > 0
                                ? "text-[#C0362C]"
                                : key === "stale" && count > 0
                                  ? "text-[#9A4A0B]"
                                  : "text-[#111C16]"
                            }`}
                          >
                            {count}
                          </dd>
                        </div>
                      );
                    })}
                  </dl>
                )}
              </div>
            </div>

            {/* Services Status Badges */}
            {health.services && (
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6]/50 px-4 py-3 flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold text-[#526058] mr-1">Dịch vụ tích hợp:</span>
                {(
                  [
                    ["DB", health.services.database],
                    ["Lưu trữ", health.services.storage],
                    ["Email", health.services.email],
                    ["Webhook TT", health.services.payment_webhook],
                    ["LLM", health.services.llm],
                    ["POS Cron", health.services.pos_scheduler],
                    ...(health.services.cloudflare_edge
                      ? [["Edge", health.services.cloudflare_edge]]
                      : []),
                  ] as Array<[string, string]>
                ).map(([label, val]) => (
                  <span
                    key={label}
                    className={`px-2.5 py-1 rounded-full border font-medium ${
                      isLiveServiceStatus(val)
                        ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                        : "bg-[#FFFFFF] border-[#E3E7E4] text-[#526058]"
                    }`}
                  >
                    {label}: <strong>{val}</strong>
                  </span>
                ))}
              </div>
            )}

            {/* Live Cloudflare Edge Result */}
            {edgeData && (
              <div
                className={`rounded-[10px] border px-4 py-3 text-xs space-y-1 ${
                  edgeOk
                    ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                    : "bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B]"
                }`}
              >
                <p className="font-semibold">
                  {edgeOk
                    ? `Cloudflare Edge đang kết nối tốt${edgeUrl ? ` (${edgeUrl})` : ""}`
                    : edgeMessage || "Cloudflare Edge chưa cấu hình hoặc chưa phản hồi."}
                </p>
                {edgeHostname && (
                  <p className="opacity-90">
                    Public hostname: <span className="font-mono">{edgeHostname}</span>
                  </p>
                )}
                {edgeServices && Object.keys(edgeServices).length > 0 && (
                  <p className="font-mono text-[11px] opacity-90 break-all">
                    {JSON.stringify(edgeServices)}
                  </p>
                )}
              </div>
            )}

            {/* Scheduled POS Sync Trigger */}
            <div className="pt-4 border-t border-[#E3E7E4] flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
              <div className="space-y-1.5">
                <div className="flex items-center gap-2">
                  <Play className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.8} aria-hidden="true" />
                  <h3 className="text-sm font-semibold text-[#111C16]">
                    Đồng bộ KiotViet toàn hệ thống theo lịch
                  </h3>
                </div>
                <label className="inline-flex items-center gap-2 text-xs text-[#526058] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={forcePosSync}
                    onChange={(e) => setForcePosSync(e.target.checked)}
                    className="w-4 h-4 accent-[#0F7B4F]"
                  />
                  <span>
                    Chạy ngay cho tất cả cửa hàng đang bật tự động (bỏ qua kiểm tra khung giờ)
                  </span>
                </label>
              </div>

              <button
                type="button"
                disabled={posRunMutation.isPending}
                onClick={() => posRunMutation.mutate(forcePosSync)}
                className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center justify-center gap-2 shrink-0 cursor-pointer"
              >
                <RefreshCw
                  className={`w-4 h-4 ${posRunMutation.isPending ? "animate-spin" : ""}`}
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>
                  {posRunMutation.isPending ? "Đang đồng bộ..." : "Chạy đồng bộ KiotViet theo lịch"}
                </span>
              </button>
            </div>

            {posRunResult && (
              <div className="rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] px-3.5 py-2.5 text-xs text-[#111C16] font-mono break-all">
                {JSON.stringify(posRunResult)}
              </div>
            )}
          </>
        ) : null}
      </section>

      {/* KHỐI 2 — Thông báo hệ thống (SystemAnnouncement) */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Megaphone className="w-4.5 h-4.5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[#111C16]">
                Khối 2 — Thông báo hệ thống (Banner toàn app)
              </h2>
              <p className="text-xs text-[#526058]">
                Phát thông báo bảo trì, cập nhật tính năng hoặc hướng dẫn khẩn cấp tới từng nhóm
                người dùng trên ứng dụng và trang công khai.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={announcementsQuery.isFetching}
              onClick={() => void announcementsQuery.refetch()}
              className="min-h-[36px] px-3 rounded-[9px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${announcementsQuery.isFetching ? "animate-spin" : ""}`}
                strokeWidth={1.7}
                aria-hidden="true"
              />
              <span>Làm mới</span>
            </button>

            <button
              type="button"
              onClick={openCreateAnnModal}
              className="min-h-[36px] px-3.5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              <Plus className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
              <span>Tạo thông báo</span>
            </button>
          </div>
        </div>

        {announcementsQuery.isLoading ? (
          <div className="py-6 flex items-center gap-2 text-sm text-[#526058]">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            <span>Đang tải danh sách thông báo hệ thống...</span>
          </div>
        ) : announcementsQuery.isError ? (
          <AlertBanner
            tone="error"
            title="Không tải được thông báo hệ thống"
            description={announcementsQuery.error.detail || "Vui lòng thử lại."}
          />
        ) : !announcementsQuery.data || announcementsQuery.data.length === 0 ? (
          <div className="rounded-[10px] border border-dashed border-[#E3E7E4] p-8 text-center space-y-2">
            <p className="text-sm font-semibold text-[#111C16]">Chưa có thông báo hệ thống nào</p>
            <p className="text-xs text-[#526058]">
              Tạo thông báo bảo trì hoặc cập nhật để hiển thị banner gọn gàng tới cửa hàng.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {announcementsQuery.data.map((ann) => {
              const sevBadge = getSeverityBadge(ann.severity);
              return (
                <div
                  key={ann.id}
                  className="rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] p-4 flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4"
                >
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${sevBadge.className}`}
                      >
                        {sevBadge.label}
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-[#F1F3F1] text-[11px] font-medium text-[#526058]">
                        {getAudienceLabel(ann.audience)}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${
                          ann.is_active
                            ? "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]"
                            : "bg-[#F1F3F1] text-[#6E7B73] border-[#E3E7E4]"
                        }`}
                      >
                        {ann.is_active ? "Đang bật" : "Đang tắt"}
                      </span>
                      {ann.is_dismissible && (
                        <span className="text-[11px] text-[#6E7B73]">Cho phép tắt tạm</span>
                      )}
                    </div>

                    <h3 className="text-sm font-semibold text-[#111C16]">{ann.title}</h3>
                    <p className="text-xs sm:text-sm text-[#526058] whitespace-pre-wrap leading-relaxed">
                      {ann.message}
                    </p>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#6E7B73] tnum pt-0.5">
                      <span>
                        Hiệu lực: {ann.starts_at ? formatDateTimeVn(ann.starts_at) : "Ngay lập tức"} →{" "}
                        {ann.ends_at ? formatDateTimeVn(ann.ends_at) : "Không giới hạn"}
                      </span>
                      {(ann.cta_label || ann.cta_url) && (
                        <span>
                          CTA: <strong className="text-[#111C16]">{ann.cta_label || "Xem chi tiết"}</strong>{" "}
                          ({ann.cta_url || "—"})
                        </span>
                      )}
                      <span>
                        Tạo bởi <strong className="text-[#526058]">{ann.created_by}</strong> ·{" "}
                        {formatDateTimeVn(ann.updated_at)}
                      </span>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <button
                      type="button"
                      disabled={toggleAnnouncementActiveMutation.isPending}
                      onClick={() =>
                        toggleAnnouncementActiveMutation.mutate({
                          id: ann.id,
                          isActive: !ann.is_active,
                        })
                      }
                      className={`min-h-[34px] px-3 rounded-[8px] border text-xs font-semibold cursor-pointer transition-colors ${
                        ann.is_active
                          ? "border-[#EFE0C4] bg-[#FFFBF2] hover:bg-[#F7EDD8] text-[#9A4A0B]"
                          : "border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F]"
                      }`}
                    >
                      {ann.is_active ? "Tạm tắt" : "Kích hoạt"}
                    </button>

                    <button
                      type="button"
                      onClick={() => openEditAnnModal(ann)}
                      className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <Pencil className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      <span>Sửa</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => setDeleteAnnTarget(ann)}
                      className="min-h-[34px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FEF2F2] hover:bg-[#FDE2E2] text-xs font-semibold text-[#C0362C] inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      <span>Xóa</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* KHỐI 3 — Feature Flags */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Flag className="w-4.5 h-4.5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[#111C16]">
                Khối 3 — Quản lý tính năng hệ thống
              </h2>
              <p className="text-xs text-[#526058]">
                Bật/tắt nhanh hoặc giới hạn phạm vi theo gói dịch vụ / danh sách cửa hàng (ưu tiên
                danh sách bị tắt cao hơn danh sách ưu tiên).
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={flagsQuery.isFetching}
            onClick={() => void flagsQuery.refetch()}
            className="min-h-[36px] px-3 rounded-[9px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${flagsQuery.isFetching ? "animate-spin" : ""}`}
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <span>Làm mới</span>
          </button>
        </div>

        {flagsQuery.isLoading ? (
          <div className="py-6 flex items-center gap-2 text-sm text-[#526058]">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            <span>Đang tải danh sách tính năng hệ thống...</span>
          </div>
        ) : flagsQuery.isError ? (
          <AlertBanner
            tone="error"
            title="Không tải được danh sách tính năng hệ thống"
            description={flagsQuery.error.detail || "Vui lòng thử lại."}
          />
        ) : !flagsQuery.data || flagsQuery.data.length === 0 ? (
          <div className="p-6 text-center text-sm text-[#526058]">
            Chưa có tính năng hệ thống nào được cấu hình.
          </div>
        ) : (
          <div className="space-y-3">
            {flagsQuery.data.map((flag) => {
              const isEditing = editingFlagKey === flag.flag_key;
              const isEffectiveOff = !flag.is_enabled || flag.rollout_mode === "off";

              return (
                <div
                  key={flag.flag_key}
                  className="rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden"
                >
                  <div className="p-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
                    <div className="space-y-1.5 min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-[#111C16]">{flag.name}</h3>
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded-[6px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058]">
                          {flag.flag_key}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${
                            isEffectiveOff
                              ? "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]"
                              : "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]"
                          }`}
                        >
                          {flag.is_enabled ? getRolloutLabel(flag.rollout_mode) : "Đang tắt"}
                        </span>
                      </div>

                      {flag.description && (
                        <p className="text-xs text-[#526058] leading-relaxed">{flag.description}</p>
                      )}

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#6E7B73]">
                        {flag.rollout_mode === "plans" && (
                          <span>
                            Gói cho phép:{" "}
                            <strong className="text-[#111C16]">
                              {flag.allowed_plans.length > 0
                                ? flag.allowed_plans.map((p) => formatAdminPlanLabel(p)).join(", ")
                                : "Chưa chọn gói"}
                            </strong>
                          </span>
                        )}
                        {flag.allowed_store_ids.length > 0 && (
                          <span className="tnum">
                            Cửa hàng ưu tiên: <strong className="text-[#0F7B4F]">{flag.allowed_store_ids.join(", ")}</strong>
                          </span>
                        )}
                        {flag.blocked_store_ids.length > 0 && (
                          <span className="tnum">
                            Cửa hàng bị tắt: <strong className="text-[#C0362C]">{flag.blocked_store_ids.join(", ")}</strong>
                          </span>
                        )}
                        <span className="tnum">
                          Cập nhật bởi <strong>{flag.updated_by}</strong> ·{" "}
                          {formatDateTimeVn(flag.updated_at)}
                        </span>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        disabled={updateFlagMutation.isPending}
                        onClick={() =>
                          updateFlagMutation.mutate({
                            flagKey: flag.flag_key,
                            payload: { is_enabled: !flag.is_enabled },
                          })
                        }
                        className={`min-h-[34px] px-3 rounded-[8px] border text-xs font-semibold cursor-pointer transition-colors ${
                          flag.is_enabled
                            ? "border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F]"
                            : "border-[#E3E7E4] bg-[#F6F7F6] hover:bg-[#ECEFEC] text-[#526058]"
                        }`}
                      >
                        {flag.is_enabled ? "Đang bật · Tắt nhanh" : "Đang tắt · Bật nhanh"}
                      </button>

                      <button
                        type="button"
                        onClick={() => openFlagEditor(flag)}
                        className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <Sliders className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                        <span>{isEditing ? "Đóng cấu hình" : "Cấu hình triển khai"}</span>
                      </button>
                    </div>
                  </div>

                  {/* Expandable Rollout Editor */}
                  {isEditing && (
                    <form
                      onSubmit={(e) => handleSaveFlagEditor(e, flag.flag_key)}
                      className="border-t border-[#E3E7E4] bg-[#F6F7F6]/70 p-4 space-y-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <label className="inline-flex items-center gap-2 text-xs sm:text-sm font-semibold text-[#111C16] cursor-pointer">
                          <input
                            type="checkbox"
                            checked={flagEnabledDraft}
                            onChange={(e) => setFlagEnabledDraft(e.target.checked)}
                            className="w-4 h-4 accent-[#0F7B4F]"
                          />
                          <span>Bật công tắc tổng cho tính năng này</span>
                        </label>
                      </div>

                      <div className="space-y-1.5">
                        <p className="text-xs font-semibold text-[#111C16]">
                          Phạm vi áp dụng
                        </p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                          {ROLLOUT_MODE_OPTIONS.map((opt) => {
                            const selected = flagModeDraft === opt.value;
                            return (
                              <label
                                key={opt.value}
                                className={`rounded-[9px] border p-2.5 cursor-pointer transition-colors ${
                                  selected
                                    ? "bg-[#EBF4EF] border-[#0F7B4F] text-[#111C16]"
                                    : "bg-[#FFFFFF] border-[#E3E7E4] text-[#526058] hover:bg-[#F6F7F6]"
                                }`}
                              >
                                <div className="flex items-center gap-2">
                                  <input
                                    type="radio"
                                    name={`${idPrefix}-mode-${flag.flag_key}`}
                                    value={opt.value}
                                    checked={selected}
                                    onChange={() => setFlagModeDraft(opt.value)}
                                    className="accent-[#0F7B4F]"
                                  />
                                  <span className="text-xs font-semibold">{opt.label}</span>
                                </div>
                                <p className="text-[11px] text-[#526058] mt-1 pl-5">{opt.desc}</p>
                              </label>
                            );
                          })}
                        </div>
                      </div>

                      {flagModeDraft === "plans" && (
                        <div className="space-y-2 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] p-3">
                          <p className="text-xs font-semibold text-[#111C16]">
                            Chọn các gói dịch vụ được áp dụng
                          </p>
                          <div className="flex flex-wrap gap-3">
                            {CORE_PLAN_CODES.map((code) => (
                              <label
                                key={code}
                                className="inline-flex items-center gap-2 text-xs font-medium text-[#111C16] cursor-pointer"
                              >
                                <input
                                  type="checkbox"
                                  checked={flagPlansDraft.includes(code)}
                                  onChange={() => togglePlanInDraft(code)}
                                  className="w-4 h-4 accent-[#0F7B4F]"
                                />
                                <span>
                                  {formatAdminPlanLabel(code)}
                                </span>
                              </label>
                            ))}
                          </div>
                        </div>
                      )}

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div className="space-y-1">
                          <label
                            htmlFor={`${idPrefix}-allowed-${flag.flag_key}`}
                            className="block text-xs font-semibold text-[#111C16]"
                          >
                            Danh sách mã cửa hàng ưu tiên bật
                          </label>
                          <input
                            id={`${idPrefix}-allowed-${flag.flag_key}`}
                            type="text"
                            value={flagAllowedIdsInput}
                            onChange={(e) => setFlagAllowedIdsInput(e.target.value)}
                            placeholder="Ví dụ: 12, 45, 108 (để trống nếu không giới hạn)"
                            className="w-full min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs font-mono text-[#111C16]"
                          />
                        </div>

                        <div className="space-y-1">
                          <label
                            htmlFor={`${idPrefix}-blocked-${flag.flag_key}`}
                            className="block text-xs font-semibold text-[#111C16]"
                          >
                            Danh sách mã cửa hàng bị tắt
                          </label>
                          <input
                            id={`${idPrefix}-blocked-${flag.flag_key}`}
                            type="text"
                            value={flagBlockedIdsInput}
                            onChange={(e) => setFlagBlockedIdsInput(e.target.value)}
                            placeholder="Ví dụ: 5, 19 (ưu tiên chặn cao nhất)"
                            className="w-full min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs font-mono text-[#111C16]"
                          />
                        </div>
                      </div>

                      {flagEditorError && (
                        <AlertBanner
                          tone="error"
                          description={flagEditorError}
                          closable
                          onClose={() => setFlagEditorError(null)}
                        />
                      )}

                      <div className="flex items-center justify-end gap-2">
                        <button
                          type="button"
                          disabled={updateFlagMutation.isPending}
                          onClick={() => {
                            setEditingFlagKey(null);
                            setFlagEditorError(null);
                          }}
                          className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] cursor-pointer"
                        >
                          Hủy
                        </button>
                        <button
                          type="submit"
                          disabled={updateFlagMutation.isPending}
                          className="min-h-[34px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          {updateFlagMutation.isPending ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                          ) : (
                            <CheckCircle2 className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                          )}
                          <span>Lưu cấu hình Flag</span>
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Create / Edit Announcement Modal */}
      {annModalOpen && (
        <div
          className="fixed inset-0 z-[60] bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !saveAnnouncementMutation.isPending) {
              setAnnModalOpen(false);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby={`${idPrefix}-ann-modal-title`}
            className="rp-modal-in w-full max-w-[560px] max-h-[90vh] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] flex flex-col overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
              <h3
                id={`${idPrefix}-ann-modal-title`}
                className="text-base font-semibold text-[#111C16]"
              >
                {editingAnn ? "Chỉnh sửa thông báo hệ thống" : "Tạo thông báo hệ thống mới"}
              </h3>
              <button
                type="button"
                disabled={saveAnnouncementMutation.isPending}
                onClick={() => setAnnModalOpen(false)}
                aria-label="Đóng biểu mẫu thông báo"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              </button>
            </div>

            <form
              onSubmit={handleSaveAnnouncement}
              className="p-5 space-y-4 overflow-y-auto flex-1"
            >
              <div className="space-y-1">
                <label
                  htmlFor={`${idPrefix}-ann-title`}
                  className="block text-xs font-semibold text-[#111C16]"
                >
                  Tiêu đề ngắn gọn <span className="text-[#C0362C]">*</span>
                </label>
                <input
                  id={`${idPrefix}-ann-title`}
                  type="text"
                  required
                  maxLength={160}
                  value={annTitle}
                  onChange={(e) => setAnnTitle(e.target.value)}
                  placeholder="Ví dụ: Bảo trì định kỳ đồng bộ KiotViet"
                  className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                />
              </div>

              <div className="space-y-1">
                <label
                  htmlFor={`${idPrefix}-ann-msg`}
                  className="block text-xs font-semibold text-[#111C16]"
                >
                  Nội dung thông báo <span className="text-[#C0362C]">*</span>
                </label>
                <textarea
                  id={`${idPrefix}-ann-msg`}
                  required
                  rows={3}
                  maxLength={2000}
                  value={annMessage}
                  onChange={(e) => setAnnMessage(e.target.value)}
                  placeholder="Nhập nội dung ngắn gọn hiển thị trên thanh thông báo..."
                  className="w-full p-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label
                    htmlFor={`${idPrefix}-ann-severity`}
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Mức độ (màu hiển thị)
                  </label>
                  <select
                    id={`${idPrefix}-ann-severity`}
                    value={annSeverity}
                    onChange={(e) => setAnnSeverity(e.target.value)}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
                  >
                    {SEVERITY_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor={`${idPrefix}-ann-audience`}
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Đối tượng hiển thị
                  </label>
                  <select
                    id={`${idPrefix}-ann-audience`}
                    value={annAudience}
                    onChange={(e) => setAnnAudience(e.target.value)}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
                  >
                    {AUDIENCE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label
                    htmlFor={`${idPrefix}-ann-cta-label`}
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Nhãn nút hành động (tuỳ chọn)
                  </label>
                  <input
                    id={`${idPrefix}-ann-cta-label`}
                    type="text"
                    maxLength={80}
                    value={annCtaLabel}
                    onChange={(e) => setAnnCtaLabel(e.target.value)}
                    placeholder="Ví dụ: Xem chi tiết"
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor={`${idPrefix}-ann-cta-url`}
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Liên kết nút (tuỳ chọn)
                  </label>
                  <input
                    id={`${idPrefix}-ann-cta-url`}
                    type="text"
                    maxLength={255}
                    value={annCtaUrl}
                    onChange={(e) => setAnnCtaUrl(e.target.value)}
                    placeholder="Đường dẫn trang (vd: /help hoặc https://...)"
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm font-mono text-[#111C16]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label
                    htmlFor={`${idPrefix}-ann-start`}
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Bắt đầu hiệu lực (để trống = ngay)
                  </label>
                  <input
                    id={`${idPrefix}-ann-start`}
                    type="datetime-local"
                    value={annStartsAt}
                    onChange={(e) => setAnnStartsAt(e.target.value)}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor={`${idPrefix}-ann-end`}
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Kết thúc hiệu lực (để trống = vô thời hạn)
                  </label>
                  <input
                    id={`${idPrefix}-ann-end`}
                    type="datetime-local"
                    value={annEndsAt}
                    onChange={(e) => setAnnEndsAt(e.target.value)}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-5 pt-1">
                <label className="inline-flex items-center gap-2 text-xs font-medium text-[#111C16] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={annIsActive}
                    onChange={(e) => setAnnIsActive(e.target.checked)}
                    className="w-4 h-4 accent-[#0F7B4F]"
                  />
                  <span>Kích hoạt hiển thị ngay</span>
                </label>

                <label className="inline-flex items-center gap-2 text-xs font-medium text-[#111C16] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={annIsDismissible}
                    onChange={(e) => setAnnIsDismissible(e.target.checked)}
                    className="w-4 h-4 accent-[#0F7B4F]"
                  />
                  <span>Cho phép người dùng đóng tạm banner</span>
                </label>
              </div>

              {annFormError && (
                <AlertBanner
                  tone="error"
                  description={annFormError}
                  closable
                  onClose={() => setAnnFormError(null)}
                />
              )}

              <div className="pt-3 border-t border-[#E3E7E4] flex items-center justify-end gap-2.5">
                <button
                  type="button"
                  disabled={saveAnnouncementMutation.isPending}
                  onClick={() => setAnnModalOpen(false)}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={saveAnnouncementMutation.isPending}
                  className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                >
                  {saveAnnouncementMutation.isPending && (
                    <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                  )}
                  <span>{editingAnn ? "Lưu thay đổi" : "Tạo thông báo"}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Announcement Confirm Modal */}
      <ConfirmModal
        open={Boolean(deleteAnnTarget)}
        tone="danger"
        title="Xóa thông báo hệ thống"
        description="Thông báo này sẽ bị xóa vĩnh viễn và ngừng hiển thị ngay trên tất cả màn hình người dùng."
        details={
          deleteAnnTarget
            ? [
                { label: "Tiêu đề", value: deleteAnnTarget.title },
                { label: "Đối tượng", value: getAudienceLabel(deleteAnnTarget.audience) },
              ]
            : undefined
        }
        confirmLabel="Xóa thông báo"
        loading={deleteAnnouncementMutation.isPending}
        loadingLabel="Đang xóa..."
        onConfirm={() => {
          if (deleteAnnTarget) {
            deleteAnnouncementMutation.mutate(deleteAnnTarget.id);
          }
        }}
        onCancel={() => setDeleteAnnTarget(null)}
      />
    </div>
  );
}

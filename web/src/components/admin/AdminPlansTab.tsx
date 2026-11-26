import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Eye,
  EyeOff,
  PackageCheck,
  Pencil,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Store,
  X,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import { ApiError, formatVnd } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { ConfirmModal } from "../ConfirmModal";
import { ListRowsSkeleton } from "../PageSkeleton";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  type AdminPlanOut,
  type AdminPlanUpdateRequest,
} from "./types";

export interface AdminPlansTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

const CORE_NON_DISABLEABLE_PLANS = new Set(["trial", "starter_monthly", "starter_yearly"]);

function formatBillingCycleLabel(cycle: string): string {
  const norm = (cycle || "").toLowerCase();
  if (norm === "trial") return "Dùng thử";
  if (norm === "monthly") return "Hàng tháng";
  if (norm === "yearly") return "Hàng năm";
  if (norm === "custom") return "Đặc quyền / Tùy chỉnh";
  return cycle || "—";
}

function formatPlanAiQuota(quota: number, planCode: string): string {
  if (quota === 0) return "Không giới hạn";
  const unit = planCode === "trial" ? "lượt / kỳ" : "lượt / tháng";
  return `${quota.toLocaleString("vi-VN")} ${unit}`;
}

export function AdminPlansTab({ adminKey, onActionError }: AdminPlansTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [editingPlan, setEditingPlan] = useState<AdminPlanOut | null>(null);
  const [formName, setFormName] = useState("");
  const [formDescription, setFormDescription] = useState("");
  const [formPriceVnd, setFormPriceVnd] = useState("0");
  const [formAiQuota, setFormAiQuota] = useState("0");
  const [formFeaturesText, setFormFeaturesText] = useState("");
  const [formIsPublic, setFormIsPublic] = useState(true);
  const [formIsActive, setFormIsActive] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);

  const [resetTarget, setResetTarget] = useState<AdminPlanOut | null>(null);

  const plansQuery = useQuery<AdminPlanOut[], ApiError>({
    queryKey: ["admin-plans", adminKey],
    queryFn: () => adminFetch<AdminPlanOut[]>("/api/v1/admin/plans", adminKey),
  });

  const sortedPlans = useMemo(() => {
    const list = plansQuery.data ?? [];
    return [...list].sort((a, b) => a.sort_order - b.sort_order || a.plan_code.localeCompare(b.plan_code));
  }, [plansQuery.data]);

  const invalidatePlanCaches = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-plans"] });
    void queryClient.invalidateQueries({ queryKey: ["pricing"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-dashboard-analytics"] });
  };

  const updateMutation = useMutation<
    AdminPlanOut,
    ApiError,
    { planCode: string; payload: AdminPlanUpdateRequest; isReset?: boolean }
  >({
    mutationFn: ({ planCode, payload }) =>
      adminFetch<AdminPlanOut>(
        `/api/v1/admin/plans/${encodeURIComponent(planCode)}`,
        adminKey,
        "PATCH",
        payload
      ),
    onSuccess: (updated, vars) => {
      onActionError(null);
      if (vars.isReset) {
        notify.success(
          `Đã khôi phục gói ${updated.name} về cấu hình mặc định.`
        );
        setResetTarget(null);
        if (editingPlan && editingPlan.plan_code === updated.plan_code) {
          setEditingPlan(null);
        }
      } else {
        notify.success(`Đã cập nhật cấu hình gói ${updated.name}.`);
        setEditingPlan(null);
      }
      setFormError(null);
      invalidatePlanCaches();
    },
    onError: (err) => {
      const msg = err.detail || "Không thể cập nhật cấu hình gói dịch vụ.";
      setFormError(msg);
      onActionError(msg);
      notify.error(msg);
    },
  });

  const openEditModal = (plan: AdminPlanOut) => {
    setEditingPlan(plan);
    setFormName(plan.name);
    setFormDescription(plan.description || "");
    setFormPriceVnd(String(plan.price_vnd));
    setFormAiQuota(String(plan.ai_quota_monthly));
    setFormFeaturesText((plan.features ?? []).join("\n"));
    setFormIsPublic(plan.is_public);
    setFormIsActive(plan.is_active);
    setFormError(null);
  };

  const handleEditSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!editingPlan) return;

    const cleanName = formName.trim();
    if (!cleanName) {
      setFormError("Tên gói dịch vụ không được để trống.");
      return;
    }

    const parsedPrice = Number.parseInt(formPriceVnd.trim(), 10);
    if (!Number.isFinite(parsedPrice) || parsedPrice < 0 || parsedPrice > 1_000_000_000) {
      setFormError("Giá gói (VND) phải là số nguyên từ 0 đến 1.000.000.000đ.");
      return;
    }

    const parsedQuota = Number.parseInt(formAiQuota.trim(), 10);
    if (!Number.isFinite(parsedQuota) || parsedQuota < 0 || parsedQuota > 1_000_000) {
      setFormError("Hạn mức AI/tháng phải là số nguyên từ 0 đến 1.000.000 (0 = Không giới hạn).");
      return;
    }

    const features = formFeaturesText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
      .slice(0, 20);

    const isCoreLockedActive = CORE_NON_DISABLEABLE_PLANS.has(editingPlan.plan_code);
    const payload: AdminPlanUpdateRequest = {
      name: cleanName,
      description: formDescription.trim(),
      price_vnd: parsedPrice,
      ai_quota_monthly: parsedQuota,
      features,
      is_public: formIsPublic,
      ...(isCoreLockedActive ? {} : { is_active: formIsActive }),
    };

    setFormError(null);
    updateMutation.mutate({
      planCode: editingPlan.plan_code,
      payload,
    });
  };

  const isCorePlanLocked = editingPlan
    ? CORE_NON_DISABLEABLE_PLANS.has(editingPlan.plan_code)
    : false;

  return (
    <div className="space-y-5">
      {/* Header card */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
            <PackageCheck className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
          </span>
          <div className="space-y-1">
            <h2 className="text-base font-semibold text-[#111C16]">
              Quản trị danh mục 4 gói dịch vụ chuẩn
            </h2>
            <p className="text-xs text-[#526058] max-w-2xl leading-relaxed">
              Mọi thay đổi về giá niêm yết VND, hạn mức lượt hỏi AI và danh sách quyền lợi được đồng bộ trực tiếp tới trang Bảng giá, màn hình VietQR và giới hạn Trợ lý AI. Khi sửa giá hoặc hạn mức, gói sẽ được gắn nhãn Đã tùy chỉnh để giữ nguyên cấu hình khi khởi động lại máy chủ.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void plansQuery.refetch()}
          disabled={plansQuery.isFetching}
          className="min-h-[36px] px-3.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-60 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${plansQuery.isFetching ? "animate-spin" : ""}`}
            strokeWidth={1.7}
            aria-hidden="true"
          />
          <span>Làm mới</span>
        </button>
      </section>

      {plansQuery.isLoading ? (
        <ListRowsSkeleton rows={4} />
      ) : plansQuery.isError ? (
        <div className="bg-[#FEF2F2] border border-[#FECACA] rounded-[12px] p-5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-[#B42318]">
            {plansQuery.error?.detail || "Không tải được danh sách gói dịch vụ."}
          </p>
          <button
            type="button"
            onClick={() => void plansQuery.refetch()}
            className="min-h-[34px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] text-xs font-semibold text-[#C0362C] cursor-pointer"
          >
            Thử lại
          </button>
        </div>
      ) : sortedPlans.length === 0 ? (
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-8 text-center text-sm text-[#526058]">
          Chưa có cấu hình gói dịch vụ nào trong hệ thống.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {sortedPlans.map((plan) => {
            const isVip = plan.plan_code === "vip";
            const isResetBusy =
              updateMutation.isPending &&
              updateMutation.variables?.isReset === true &&
              updateMutation.variables?.planCode === plan.plan_code;

            return (
              <article
                key={plan.plan_code}
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4"
              >
                <div className="space-y-4">
                  {/* Top row: Title, codes, badges */}
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-base font-semibold text-[#111C16]">
                          {plan.name || formatAdminPlanLabel(plan.plan_code)}
                        </h3>
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#F1F3F1] border border-[#E3E7E4] font-mono text-[11px] font-medium text-[#526058]">
                          {plan.plan_code}
                        </span>
                        {plan.is_custom_price && (
                          <span className="px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#EFE0C4] text-[11px] font-semibold text-[#B45309]">
                            Đã tùy chỉnh
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-[#526058] leading-relaxed">
                        {plan.description || "Chưa có mô tả cho gói dịch vụ này."}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] text-[11px] font-semibold ${
                          plan.is_public
                            ? "bg-[#EBF4EF] text-[#0F7B4F]"
                            : "bg-[#F1F3F1] text-[#526058]"
                        }`}
                      >
                        {plan.is_public ? (
                          <Eye className="w-3 h-3" strokeWidth={1.8} aria-hidden="true" />
                        ) : (
                          <EyeOff className="w-3 h-3" strokeWidth={1.8} aria-hidden="true" />
                        )}
                        <span>{plan.is_public ? "Công khai" : "Ẩn bảng giá"}</span>
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-[6px] text-[11px] font-semibold ${
                          plan.is_active
                            ? "bg-[#EBF4EF] text-[#0F7B4F]"
                            : "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]"
                        }`}
                      >
                        {plan.is_active ? "Đang bật" : "Đã tắt"}
                      </span>
                    </div>
                  </div>

                  {/* Metrics grid */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                    <div className="rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] px-3 py-2.5">
                      <span className="block text-[11px] text-[#526058]">Giá gói</span>
                      <span className="block text-sm font-bold text-[#0F7B4F] tnum mt-0.5">
                        {plan.price_vnd === 0 && isVip ? "Miễn phí" : formatVnd(plan.price_vnd)}
                      </span>
                    </div>
                    <div className="rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] px-3 py-2.5">
                      <span className="block text-[11px] text-[#526058]">Chu kỳ / Thời hạn</span>
                      <span className="block text-xs font-semibold text-[#111C16] mt-0.5 tnum">
                        {formatBillingCycleLabel(plan.billing_cycle)} · {plan.period_days} ngày
                      </span>
                    </div>
                    <div className="rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] px-3 py-2.5">
                      <span className="block text-[11px] text-[#526058]">Hạn mức AI</span>
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#111C16] mt-0.5 tnum">
                        <Sparkles className="w-3 h-3 text-[#0F7B4F] shrink-0" aria-hidden="true" />
                        <span>{formatPlanAiQuota(plan.ai_quota_monthly, plan.plan_code)}</span>
                      </span>
                    </div>
                    <div className="rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] px-3 py-2.5">
                      <span className="block text-[11px] text-[#526058]">Cửa hàng đang dùng</span>
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#111C16] mt-0.5 tnum">
                        <Store className="w-3 h-3 text-[#526058] shrink-0" aria-hidden="true" />
                        <span>{plan.active_stores_count.toLocaleString("vi-VN")} cửa hàng</span>
                      </span>
                    </div>
                  </div>

                  {/* Features list */}
                  <div className="space-y-1.5">
                    <span className="block text-xs font-semibold text-[#526058]">
                      Quyền lợi hiển thị ({plan.features?.length ?? 0})
                    </span>
                    {!plan.features || plan.features.length === 0 ? (
                      <p className="text-xs text-[#6E7B73] italic">
                        Chưa cấu hình danh sách quyền lợi.
                      </p>
                    ) : (
                      <ul className="space-y-1">
                        {plan.features.map((feat, idx) => (
                          <li
                            key={`${plan.plan_code}-feat-${idx}`}
                            className="flex items-start gap-2 text-xs text-[#111C16]"
                          >
                            <Check
                              className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0 mt-0.5"
                              strokeWidth={2}
                              aria-hidden="true"
                            />
                            <span>{feat}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Footer actions */}
                <div className="pt-3 border-t border-[#E3E7E4] flex flex-wrap items-center justify-between gap-2.5">
                  <span className="text-[11px] text-[#6E7B73] tnum">
                    Cập nhật: {formatDateTimeVn(plan.updated_at)}
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={isResetBusy}
                      onClick={() => setResetTarget(plan)}
                      className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      <span>Khôi phục mặc định</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => openEditModal(plan)}
                      className="min-h-[34px] px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <Pencil className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      <span>Chỉnh sửa</span>
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Edit Plan Modal */}
      {editingPlan && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !updateMutation.isPending) {
              setEditingPlan(null);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Chỉnh sửa gói ${editingPlan.name}`}
            className="w-full max-w-[560px] max-h-[92vh] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] flex flex-col overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3 shrink-0">
              <div>
                <h3 className="text-base font-semibold text-[#111C16]">
                  Chỉnh sửa gói {editingPlan.name}
                </h3>
                <p className="text-xs text-[#526058] mt-0.5">
                  Mã gói: <span className="font-mono font-semibold">{editingPlan.plan_code}</span> ·{" "}
                  {formatBillingCycleLabel(editingPlan.billing_cycle)} ({editingPlan.period_days} ngày)
                </p>
              </div>
              <button
                type="button"
                disabled={updateMutation.isPending}
                onClick={() => setEditingPlan(null)}
                aria-label="Đóng hộp thoại chỉnh sửa gói"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleEditSubmit} className="p-5 space-y-4 overflow-y-auto">
              {formError && (
                <div className="rounded-[9px] bg-[#FEF2F2] border border-[#FECACA] px-3.5 py-2.5 text-xs text-[#B42318]">
                  {formError}
                </div>
              )}

              <div className="space-y-1">
                <label htmlFor="plan-edit-name" className="block text-xs font-semibold text-[#111C16]">
                  Tên hiển thị gói
                </label>
                <input
                  id="plan-edit-name"
                  type="text"
                  required
                  maxLength={128}
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm text-[#111C16] focus:outline-none focus:border-[#0F7B4F]"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="plan-edit-desc" className="block text-xs font-semibold text-[#111C16]">
                  Mô tả ngắn
                </label>
                <textarea
                  id="plan-edit-desc"
                  rows={2}
                  maxLength={1000}
                  value={formDescription}
                  onChange={(e) => setFormDescription(e.target.value)}
                  className="w-full px-3 py-2 rounded-[9px] border border-[#E3E7E4] text-sm text-[#111C16] focus:outline-none focus:border-[#0F7B4F]"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                <div className="space-y-1">
                  <label htmlFor="plan-edit-price" className="block text-xs font-semibold text-[#111C16]">
                    Giá niêm yết (VND)
                  </label>
                  <input
                    id="plan-edit-price"
                    type="number"
                    min={0}
                    max={1_000_000_000}
                    step={1000}
                    required
                    value={formPriceVnd}
                    onChange={(e) => setFormPriceVnd(e.target.value)}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm text-[#111C16] tnum focus:outline-none focus:border-[#0F7B4F]"
                  />
                  <p className="text-[11px] text-[#526058] tnum">
                    Hiển thị:{" "}
                    <span className="font-semibold text-[#0F7B4F]">
                      {formatVnd(Number.parseInt(formPriceVnd || "0", 10) || 0)}
                    </span>
                  </p>
                </div>

                <div className="space-y-1">
                  <label htmlFor="plan-edit-quota" className="block text-xs font-semibold text-[#111C16]">
                    Hạn mức lượt hỏi AI / tháng
                  </label>
                  <input
                    id="plan-edit-quota"
                    type="number"
                    min={0}
                    max={1_000_000}
                    step={1}
                    required
                    value={formAiQuota}
                    onChange={(e) => setFormAiQuota(e.target.value)}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm text-[#111C16] tnum focus:outline-none focus:border-[#0F7B4F]"
                  />
                  <p className="text-[11px] text-[#526058]">
                    Nhập <span className="font-mono font-semibold">0</span> để đặt{" "}
                    <span className="font-semibold text-[#0F7B4F]">Không giới hạn</span>.
                  </p>
                </div>
              </div>

              <div className="space-y-1">
                <label htmlFor="plan-edit-features" className="block text-xs font-semibold text-[#111C16]">
                  Danh sách quyền lợi (mỗi dòng 1 mục, tối đa 20 dòng)
                </label>
                <textarea
                  id="plan-edit-features"
                  rows={5}
                  value={formFeaturesText}
                  onChange={(e) => setFormFeaturesText(e.target.value)}
                  placeholder="Ví dụ:&#10;Đầy đủ tính năng cho 1 chi nhánh KiotViet&#10;1.000 lượt hỏi Trợ lý AI mỗi tháng"
                  className="w-full px-3 py-2 rounded-[9px] border border-[#E3E7E4] text-xs sm:text-sm text-[#111C16] leading-relaxed focus:outline-none focus:border-[#0F7B4F]"
                />
              </div>

              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-3.5 space-y-3">
                <label className="flex items-start gap-2.5 text-xs text-[#111C16] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={formIsPublic}
                    onChange={(e) => setFormIsPublic(e.target.checked)}
                    className="w-4 h-4 mt-0.5 accent-[#0F7B4F]"
                  />
                  <span>
                    <span className="font-semibold block">Hiển thị công khai trên trang Bảng giá</span>
                    <span className="text-[#526058]">
                      Bỏ chọn nếu muốn ẩn gói khỏi trang Bảng giá công khai (ví dụ gói VIP nội bộ).
                    </span>
                  </span>
                </label>

                <div className="border-t border-[#E3E7E4] pt-2.5">
                  <label
                    className={`flex items-start gap-2.5 text-xs ${
                      isCorePlanLocked ? "text-[#6E7B73] cursor-not-allowed" : "text-[#111C16] cursor-pointer"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={isCorePlanLocked ? true : formIsActive}
                      disabled={isCorePlanLocked}
                      onChange={(e) => setFormIsActive(e.target.checked)}
                      className="w-4 h-4 mt-0.5 accent-[#0F7B4F] disabled:opacity-60"
                    />
                    <span>
                      <span className="font-semibold block">Kích hoạt gói dịch vụ</span>
                      {isCorePlanLocked ? (
                        <span className="text-[#9A4A0B]">
                          Các gói cốt lõi (Dùng thử, Gói Tháng, Gói Năm) không thể tắt để đảm bảo luồng đăng ký và gia hạn cho khách hàng.
                        </span>
                      ) : (
                        <span className="text-[#526058]">
                          Tắt nếu muốn tạm ngừng cấp mới gói VIP đặc quyền (các cửa hàng đã cấp vẫn giữ trạng thái hiện tại).
                        </span>
                      )}
                    </span>
                  </label>
                </div>
              </div>

              <div className="pt-2 flex flex-wrap items-center justify-between gap-2.5 border-t border-[#E3E7E4]">
                <button
                  type="button"
                  disabled={updateMutation.isPending}
                  onClick={() => setResetTarget(editingPlan)}
                  className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                  <span>Khôi phục mặc định (.env)</span>
                </button>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={updateMutation.isPending}
                    onClick={() => setEditingPlan(null)}
                    className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] text-sm text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
                  >
                    Hủy
                  </button>
                  <button
                    type="submit"
                    disabled={updateMutation.isPending}
                    className="min-h-[38px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold cursor-pointer"
                  >
                    {updateMutation.isPending && !updateMutation.variables?.isReset
                      ? "Đang lưu..."
                      : "Lưu thay đổi"}
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Confirm Reset to System Default */}
      <ConfirmModal
        open={resetTarget !== null}
        tone="warning"
        title="Khôi phục cấu hình mặc định?"
        description="Hệ thống sẽ đặt lại giá VND, hạn mức AI/tháng, mô tả và danh sách quyền lợi về cấu hình mặc định của hệ thống, đồng thời bỏ trạng thái đã tùy chỉnh."
        details={
          resetTarget
            ? [
                {
                  label: "Gói dịch vụ",
                  value: `${resetTarget.name} (${resetTarget.plan_code})`,
                },
                {
                  label: "Giá hiện tại",
                  value: formatVnd(resetTarget.price_vnd),
                },
                {
                  label: "Hạn mức AI hiện tại",
                  value: formatPlanAiQuota(resetTarget.ai_quota_monthly, resetTarget.plan_code),
                },
              ]
            : undefined
        }
        confirmLabel="Khôi phục mặc định"
        loadingLabel="Đang khôi phục..."
        loading={updateMutation.isPending && updateMutation.variables?.isReset === true}
        onConfirm={() => {
          if (!resetTarget) return;
          updateMutation.mutate({
            planCode: resetTarget.plan_code,
            payload: { reset_to_env_default: true },
            isReset: true,
          });
        }}
        onCancel={() => {
          if (!updateMutation.isPending) setResetTarget(null);
        }}
      />
    </div>
  );
}

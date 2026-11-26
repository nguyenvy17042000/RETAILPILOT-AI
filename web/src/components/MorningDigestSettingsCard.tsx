import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Loader2, Mail, Send, ShoppingBag } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  ApiError,
  apiRequest,
  formatCompactVnd,
  type MorningDigestPreviewOut,
  type MorningDigestSendOut,
  type StoreOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";

const DIGEST_HOURS = [6, 7, 8, 9] as const;

interface MorningDigestSettingsCardProps {
  isStaff: boolean;
}

function formatDigestSentDateVn(raw: string | null | undefined): string {
  if (!raw) {
    return "";
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw.trim());
  if (match) {
    return `${match[3]}/${match[2]}/${match[1]}`;
  }
  return raw;
}

export function MorningDigestSettingsCard({ isStaff }: MorningDigestSettingsCardProps) {
  const { store, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [enabled, setEnabled] = useState<boolean>(Boolean(store?.morning_digest_enabled));
  const [sendHour, setSendHour] = useState<number>(store?.morning_digest_hour_vn ?? 7);
  const [previewOpen, setPreviewOpen] = useState<boolean>(false);

  useEffect(() => {
    if (!store) {
      return;
    }
    setEnabled(Boolean(store.morning_digest_enabled));
    setSendHour(store.morning_digest_hour_vn ?? 7);
  }, [store]);

  const previewQuery = useQuery<MorningDigestPreviewOut>({
    queryKey: ["morning-digest-preview"],
    queryFn: () =>
      apiRequest<MorningDigestPreviewOut>("/api/v1/store/morning-digest/preview", {
        method: "GET",
      }),
    retry: false,
  });

  const updatePrefMutation = useMutation<
    StoreOut,
    unknown,
    { morning_digest_enabled?: boolean; morning_digest_hour_vn?: number },
    { prevEnabled: boolean; prevHour: number }
  >({
    mutationFn: (payload) =>
      apiRequest<StoreOut>("/api/v1/store", {
        method: "PATCH",
        json: payload,
      }),
    onMutate: (payload) => {
      const prevEnabled = enabled;
      const prevHour = sendHour;
      if (payload.morning_digest_enabled !== undefined) {
        setEnabled(payload.morning_digest_enabled);
      }
      if (payload.morning_digest_hour_vn !== undefined) {
        setSendHour(payload.morning_digest_hour_vn);
      }
      return { prevEnabled, prevHour };
    },
    onSuccess: async (updated) => {
      setEnabled(Boolean(updated.morning_digest_enabled));
      setSendHour(updated.morning_digest_hour_vn ?? 7);
      await refreshMe();
      await queryClient.invalidateQueries({ queryKey: ["morning-digest-preview"] });
      notify.success(
        updated.morning_digest_enabled
          ? `Đã bật bản tin sáng lúc ${String(updated.morning_digest_hour_vn ?? 7).padStart(2, "0")}:00`
          : "Đã tắt bản tin nhập hàng buổi sáng"
      );
    },
    onError: (err, _variables, context) => {
      if (context) {
        setEnabled(context.prevEnabled);
        setSendHour(context.prevHour);
      } else if (store) {
        setEnabled(Boolean(store.morning_digest_enabled));
        setSendHour(store.morning_digest_hour_vn ?? 7);
      }
      const msg =
        err instanceof ApiError ? err.detail : "Không thể lưu cài đặt bản tin buổi sáng lúc này.";
      notify.error("Lưu cài đặt thất bại", msg);
    },
  });

  const sendTestMutation = useMutation({
    mutationFn: () =>
      apiRequest<MorningDigestSendOut>("/api/v1/store/morning-digest/send-test", {
        method: "POST",
      }),
    onSuccess: (res) => {
      if (res.sent) {
        notify.success("Đã gửi bản tin thử", res.message);
      } else {
        notify.warning("Chưa gửi được bản tin", res.message);
      }
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError ? err.detail : "Không thể gửi bản tin thử lúc này. Vui lòng thử lại.";
      notify.error("Gửi bản tin thất bại", msg);
    },
  });

  const rawPreview = previewQuery.data;
  const preview =
    rawPreview && typeof rawPreview.low_stock_count === "number" ? rawPreview : undefined;
  const hourLabel = `${String(sendHour).padStart(2, "0")}:00`;

  return (
    <section
      aria-label="Bản tin nhập hàng buổi sáng"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Bell className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.8} aria-hidden="true" />
            <h2 className="text-base font-semibold text-[#111C16]">
              Bản tin nhập hàng buổi sáng
            </h2>
          </div>
          <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
            Nhận email tóm tắt mỗi sáng khi có mặt hàng sắp hết hoặc vốn tồn kho đáng chú ý — hệ
            thống tự bỏ qua khi kho ổn định để tránh làm phiền.
          </p>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-label="Bật hoặc tắt bản tin nhập hàng buổi sáng"
          disabled={isStaff || updatePrefMutation.isPending}
          onClick={() => {
            const next = !enabled;
            updatePrefMutation.mutate({ morning_digest_enabled: next });
          }}
          className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
            enabled ? "bg-[#0F7B4F]" : "bg-[#CBD3CE]"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 transform rounded-full bg-[#FFFFFF] transition-transform ${
              enabled ? "translate-x-6" : "translate-x-1"
            }`}
          />
        </button>
      </div>

      {/* Hour selector + recipient */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="space-y-1.5">
          <span className="block text-xs font-semibold text-[#111C16]">
            Khung giờ gửi (giờ Việt Nam)
          </span>
          <div role="group" aria-label="Chọn giờ gửi bản tin buổi sáng" className="flex items-center gap-1.5">
            {DIGEST_HOURS.map((hour) => {
              const active = sendHour === hour;
              return (
                <button
                  key={hour}
                  type="button"
                  disabled={isStaff || updatePrefMutation.isPending}
                  aria-pressed={active}
                  onClick={() => {
                    updatePrefMutation.mutate({ morning_digest_hour_vn: hour });
                  }}
                  className={`min-h-[34px] px-3 rounded-[8px] border text-xs font-semibold tnum transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
                    active
                      ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                      : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                  }`}
                >
                  {String(hour).padStart(2, "0")}:00
                </button>
              );
            })}
          </div>
        </div>

        {preview?.recipient_email && (
          <div className="text-xs text-[#526058] inline-flex items-center gap-1.5">
            <Mail className="w-3.5 h-3.5 text-[#6E7B73] shrink-0" strokeWidth={1.7} aria-hidden="true" />
            <span>
              Gửi tới: <strong className="text-[#111C16]">{preview.recipient_email}</strong>
            </span>
          </div>
        )}
      </div>

      {/* Collapsible Live Preview Card mirroring proactive digest format */}
      {preview && (
        <div className="space-y-2.5">
          <button
            type="button"
            aria-expanded={previewOpen}
            onClick={() => setPreviewOpen((prev) => !prev)}
            className="text-xs font-semibold text-[#0F7B4F] hover:underline inline-flex items-center gap-1.5 cursor-pointer"
          >
            <span>{previewOpen ? "Ẩn mẫu bản tin buổi sáng" : "Xem thử mẫu bản tin buổi sáng"}</span>
          </button>

          {previewOpen && (
            <div className="rounded-[12px] border border-[#DCE4DF] bg-[#FAFBF9] p-4 space-y-3.5 max-w-[440px]">
              <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#E8ECEA]">
                <div className="flex items-center gap-2.5">
                  <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
                    <ShoppingBag className="w-4 h-4" strokeWidth={1.9} aria-hidden="true" />
                  </span>
                  <div>
                    <p className="text-xs font-bold text-[#111C16] leading-tight">RetailPilot AI</p>
                    <p className="text-[11px] text-[#526058] leading-tight">
                      Bản tin nhập hàng buổi sáng
                    </p>
                  </div>
                </div>
                <span className="text-xs font-medium text-[#6E7B73] tnum">{hourLabel}</span>
              </div>

              <p className="text-xs text-[#111C16] leading-relaxed">
                Chào chủ tiệm! Đây là tình hình cửa hàng hôm nay:
              </p>

              <dl className="space-y-2 text-xs tnum">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#526058]">Mặt hàng sắp hết</dt>
                  <dd className="font-bold text-[#C0362C]">{preview.low_stock_count} mặt hàng</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#526058]">Vốn trong hàng tồn nhiều</dt>
                  <dd className="font-bold text-[#111C16]">
                    {formatCompactVnd(preview.overstock_capital_vnd)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#526058]">Đề xuất vốn nhập</dt>
                  <dd className="font-bold text-[#0F7B4F]">
                    {formatCompactVnd(preview.recommended_budget_vnd)}
                  </dd>
                </div>
              </dl>

              <Link
                to="/app/orders"
                className="w-full min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center justify-center transition-colors"
              >
                Xem phương án nhập hàng
              </Link>
            </div>
          )}
        </div>
      )}

      {!isStaff && (
        <div className="flex flex-wrap items-center justify-between gap-3 pt-1 border-t border-[#EEF1EF]">
          <span className="text-[11px] text-[#6E7B73]">
            {preview?.last_sent_date
              ? `Lần gửi tự động gần nhất: ${formatDigestSentDateVn(preview.last_sent_date)}`
              : "Bản tin tóm tắt theo dữ liệu đồng bộ KiotViet mới nhất."}
          </span>
          <button
            type="button"
            disabled={sendTestMutation.isPending}
            onClick={() => sendTestMutation.mutate()}
            className="min-h-[38px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            {sendTestMutation.isPending ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            )}
            <span>
              {sendTestMutation.isPending ? "Đang gửi..." : "Gửi thử bản tin về email"}
            </span>
          </button>
        </div>
      )}
    </section>
  );
}

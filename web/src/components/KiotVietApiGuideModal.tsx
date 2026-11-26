import { ArrowLeft, ArrowRight, CheckCircle2, KeyRound, X } from "lucide-react";
import { useEffect, useId, useState } from "react";

export interface KiotVietApiGuideModalProps {
  open: boolean;
  onClose: () => void;
}

interface GuideStep {
  number: number;
  title: string;
  description: string;
  tip: string;
}

const GUIDE_STEPS: GuideStep[] = [
  {
    number: 1,
    title: "Mở mục Thiết lập cửa hàng trên KiotViet",
    description:
      "Đăng nhập trang quản lý KiotViet trên máy tính, bấm vào biểu tượng Thiết lập (bánh răng góc phải trên) rồi chọn Thiết lập cửa hàng.",
    tip: "Cần đăng nhập bằng tài khoản chủ gian hàng KiotViet để thấy mục này.",
  },
  {
    number: 2,
    title: "Chọn mục Thiết lập kết nối API ở cột bên trái",
    description:
      "Trong màn hình Thiết lập cửa hàng, nhìn sang menu bên trái và bấm vào mục Thiết lập kết nối API.",
    tip: "Nếu không thấy mục Thiết lập kết nối API, hãy liên hệ nhân viên KiotViet để bật quyền kết nối cho gian hàng.",
  },
  {
    number: 3,
    title: "Xem hoặc tạo Mã bảo mật kết nối",
    description:
      "Nếu gian hàng đã có sẵn Client ID và Mã bảo mật thì dùng luôn. Nếu ô Mã bảo mật còn trống, bấm Tạo mã bảo mật.",
    tip: "Không bấm tạo lại mã mới nếu cửa hàng đang kết nối KiotViet với phần mềm khác.",
  },
  {
    number: 4,
    title: "Copy đúng 3 thông tin dán vào RetailPilot AI",
    description:
      "Copy lần lượt Tên gian hàng (phần chữ trước .kiotviet.vn), Client ID và Mã bảo mật rồi dán sang màn hình kết nối.",
    tip: "Ví dụ địa chỉ KiotViet là taphoacolan.kiotviet.vn thì Tên gian hàng là taphoacolan.",
  },
];

function KiotVietStepVisual({ step }: { step: number }) {
  return (
    <div
      className="rounded-[12px] border border-[#D8E1DC] bg-[#F8FAF9] overflow-hidden select-none"
      aria-hidden="true"
    >
      {/* Realistic KiotViet Blue Top Navigation Mockup */}
      <div className="bg-[#0070F4] text-[#FFFFFF] px-3.5 py-2 flex items-center justify-between text-[11px]">
        <div className="flex items-center gap-3 font-medium">
          <span className="font-bold tracking-tight">KiotViet</span>
          <span className="opacity-80 hidden sm:inline">Tổng quan</span>
          <span className="opacity-80 hidden sm:inline">Hàng hóa</span>
          <span className="opacity-80 hidden sm:inline">Giao dịch</span>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`px-2 py-0.5 rounded-[5px] text-[10px] font-semibold ${
              step === 1
                ? "bg-[#FFFFFF] text-[#0070F4] ring-2 ring-[#EF4444] ring-offset-1 ring-offset-[#0070F4]"
                : "bg-[#FFFFFF]/15 text-[#FFFFFF]"
            }`}
          >
            Thiết lập ▾
          </span>
          <span className="opacity-85 hidden sm:inline text-[10px]">taphoacolan</span>
        </div>
      </div>

      {/* Step-specific clean visual body */}
      <div className="p-4 min-h-[168px] flex flex-col justify-center">
        {step === 1 && (
          <div className="flex justify-end">
            <div className="w-[240px] rounded-[10px] bg-[#FFFFFF] border border-[#D8E1DC] shadow-sm p-2 space-y-1 text-xs">
              <div className="px-2.5 py-1.5 rounded-[6px] text-[#526058]">Quản lý chi nhánh</div>
              <div className="px-2.5 py-1.5 rounded-[6px] text-[#526058]">Quản lý người dùng</div>
              <div className="px-2.5 py-1.5 rounded-[6px] bg-[#EFF6FF] text-[#0070F4] font-semibold border-2 border-[#EF4444] flex items-center justify-between">
                <span>Thiết lập cửa hàng</span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#EF4444] text-[#FFFFFF]">
                  Bấm chọn
                </span>
              </div>
              <div className="px-2.5 py-1.5 rounded-[6px] text-[#526058]">Mẫu in hóa đơn</div>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="grid grid-cols-12 gap-3">
            <div className="col-span-5 rounded-[10px] bg-[#FFFFFF] border border-[#D8E1DC] p-2 space-y-1 text-[11px]">
              <div className="px-2 py-1.5 text-[#526058]">Thông tin cửa hàng</div>
              <div className="px-2 py-1.5 text-[#526058]">Giao dịch &amp; Hóa đơn</div>
              <div className="px-2 py-1.5 rounded-[6px] bg-[#EFF6FF] text-[#0070F4] font-semibold border-2 border-[#EF4444]">
                Thiết lập kết nối API
              </div>
              <div className="px-2 py-1.5 text-[#526058]">Đối tác giao hàng</div>
            </div>
            <div className="col-span-7 rounded-[10px] bg-[#FFFFFF] border border-[#D8E1DC] p-3 flex flex-col justify-center space-y-2">
              <div className="h-3 w-32 rounded bg-[#E3E7E4]" />
              <div className="h-2.5 w-full rounded bg-[#EEF1EF]" />
              <div className="h-2.5 w-4/5 rounded bg-[#EEF1EF]" />
              <div className="pt-1 flex items-center gap-1.5 text-[11px] font-medium text-[#0070F4]">
                <KeyRound className="w-3.5 h-3.5" strokeWidth={1.8} />
                <span>Mở màn hình thông tin kết nối gian hàng</span>
              </div>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="rounded-[10px] bg-[#FFFFFF] border border-[#D8E1DC] p-3.5 space-y-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-[#111C16]">Thông tin kết nối KiotViet (minh họa)</span>
              <span className="px-2.5 py-1 rounded-[6px] bg-[#0070F4] text-[#FFFFFF] text-[11px] font-semibold border-2 border-[#EF4444]">
                Tạo mã bảo mật
              </span>
            </div>
            <div className="space-y-2 text-[11px]">
              <div className="flex items-center justify-between rounded-[6px] bg-[#F6F7F6] px-2.5 py-1.5">
                <span className="text-[#526058]">Client ID</span>
                <span className="font-mono text-[#111C16]">demo-client-id-xxxx</span>
              </div>
              <div className="flex items-center justify-between rounded-[6px] bg-[#F6F7F6] px-2.5 py-1.5">
                <span className="text-[#526058]">Mã bảo mật</span>
                <span className="font-mono text-[#111C16]">••••••••••••••••••••</span>
              </div>
            </div>
          </div>
        )}

        {step === 4 && (
          <div className="rounded-[10px] bg-[#FFFFFF] border border-[#D8E1DC] p-3.5 space-y-2 text-[11px]">
            <div className="flex items-center justify-between rounded-[7px] bg-[#EBF4EF] border border-[#0F7B4F]/40 px-3 py-1.5">
              <span className="font-semibold text-[#111C16]">1. Tên gian hàng</span>
              <span className="font-mono font-semibold text-[#0F7B4F]">taphoacolan</span>
            </div>
            <div className="flex items-center justify-between rounded-[7px] bg-[#EBF4EF] border border-[#0F7B4F]/40 px-3 py-1.5">
              <span className="font-semibold text-[#111C16]">2. Client ID</span>
              <span className="font-mono font-semibold text-[#0F7B4F]">demo-client-id-xxxx</span>
            </div>
            <div className="flex items-center justify-between rounded-[7px] bg-[#EBF4EF] border border-[#0F7B4F]/40 px-3 py-1.5">
              <span className="font-semibold text-[#111C16]">3. Mã bảo mật</span>
              <span className="font-mono font-semibold text-[#0F7B4F]">••••••••••••••••</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function KiotVietApiGuideModal({ open, onClose }: KiotVietApiGuideModalProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const titleId = useId();

  useEffect(() => {
    if (!open) {
      return;
    }
    setActiveIndex(0);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const current = GUIDE_STEPS[activeIndex] ?? GUIDE_STEPS[0];
  const isFirst = activeIndex === 0;
  const isLast = activeIndex === GUIDE_STEPS.length - 1;

  return (
    <div
      className="fixed inset-0 z-[65] bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="rp-modal-in w-full max-w-[560px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden"
      >
        <div className="px-5 py-4 sm:px-6 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
          <div className="space-y-0.5 min-w-0">
            <h2 id={titleId} className="text-base font-semibold text-[#111C16]">
              Hướng dẫn lấy thông tin kết nối KiotViet
            </h2>
            <p className="text-xs text-[#526058] tnum">
              Bước {current.number} / {GUIDE_STEPS.length} · Minh họa bằng gian hàng mẫu
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hướng dẫn kết nối KiotViet"
            className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors shrink-0 cursor-pointer"
          >
            <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
          </button>
        </div>

        <div className="p-5 sm:p-6 space-y-4">
          {/* Step switcher tabs */}
          <div role="tablist" aria-label="Các bước lấy thông tin kết nối" className="grid grid-cols-4 gap-1.5">
            {GUIDE_STEPS.map((item, idx) => {
              const active = idx === activeIndex;
              return (
                <button
                  key={item.number}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveIndex(idx)}
                  className={`min-h-[34px] px-2 rounded-[8px] text-xs font-medium tnum transition-colors cursor-pointer ${
                    active
                      ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold border border-[#C6DFD2]"
                      : "bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] border border-[#E3E7E4]"
                  }`}
                >
                  Bước {item.number}
                </button>
              );
            })}
          </div>

          <KiotVietStepVisual step={current.number} />

          <div className="space-y-1.5">
            <h3 className="text-[15px] font-semibold text-[#111C16]">
              {current.number}. {current.title}
            </h3>
            <p className="text-sm text-[#526058] leading-relaxed">{current.description}</p>
            <p className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 text-xs text-[#526058] leading-relaxed">
              <strong className="text-[#111C16]">Mẹo:</strong> {current.tip}
            </p>
          </div>
        </div>

        <div className="px-5 py-3.5 sm:px-6 bg-[#F6F7F6] border-t border-[#E3E7E4] flex items-center justify-between gap-3">
          <button
            type="button"
            disabled={isFirst}
            onClick={() => setActiveIndex((prev) => Math.max(0, prev - 1))}
            className="min-h-[38px] px-3.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-40 text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
            <span>Bước trước</span>
          </button>

          {isLast ? (
            <button
              type="button"
              onClick={onClose}
              className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>Đã hiểu, quay lại nhập</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setActiveIndex((prev) => Math.min(GUIDE_STEPS.length - 1, prev + 1))}
              className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <span>Bước tiếp theo</span>
              <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

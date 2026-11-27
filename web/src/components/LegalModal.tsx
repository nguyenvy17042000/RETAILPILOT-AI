import { X } from "lucide-react";
import { useEffect } from "react";

export type LegalDocKind = "terms" | "privacy" | null;

export interface LegalModalProps {
  doc: LegalDocKind;
  onClose: () => void;
}

export function LegalModal({ doc, onClose }: LegalModalProps) {
  useEffect(() => {
    if (!doc) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [doc, onClose]);

  if (!doc) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#111C16]/45 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="legal-modal-title"
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-[520px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_50px_rgba(17,28,22,0.18)] overflow-hidden"
      >
        <div className="px-6 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-4">
          <h2 id="legal-modal-title" className="text-base font-semibold text-[#111C16]">
            {doc === "terms" ? "Điều khoản sử dụng" : "Chính sách quyền riêng tư"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hộp thoại"
            className="min-w-[34px] min-h-[34px] rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] cursor-pointer"
          >
            <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
          </button>
        </div>

        <div className="p-6 space-y-3 text-sm text-[#526058] leading-relaxed max-h-[65vh] overflow-y-auto">
          {doc === "terms" ? (
            <>
              <p>
                <strong className="font-semibold text-[#111C16]">1. Dùng thử 14 ngày:</strong>{" "}
                Mỗi cửa hàng mới được dùng thử đầy đủ tính năng trong 14 ngày mà không yêu cầu thẻ
                thanh toán và không tự động gia hạn thu phí.
              </p>
              <p>
                <strong className="font-semibold text-[#111C16]">2. Quyền sở hữu dữ liệu:</strong>{" "}
                Toàn bộ dữ liệu bán hàng, tồn kho và đơn nhập hàng thuộc quyền sở hữu của chủ cửa
                hàng. RetailPilot AI chỉ sử dụng dữ liệu này để tính toán dự báo và đề xuất nhập
                hàng cho chính cửa hàng của bạn.
              </p>
              <p>
                <strong className="font-semibold text-[#111C16]">
                  3. Vai trò hỗ trợ quyết định:
                </strong>{" "}
                Các gợi ý số lượng nhập và dự báo mang tính hỗ trợ ra quyết định; chủ cửa hàng luôn
                là người rà soát, chỉnh sửa và xác nhận đơn cuối cùng trước khi gửi nhà cung cấp.
              </p>
            </>
          ) : (
            <>
              <p>
                <strong className="font-semibold text-[#111C16]">
                  1. Tách riêng dữ liệu cửa hàng:
                </strong>{" "}
                Dữ liệu của từng cửa hàng được lưu tách biệt theo mã cửa hàng và không bao giờ chia
                sẻ cho cửa hàng khác.
              </p>
              <p>
                <strong className="font-semibold text-[#111C16]">
                  2. Loại bỏ thông tin cá nhân không cần thiết:
                </strong>{" "}
                Khi đồng bộ KiotViet hoặc tải tệp hóa đơn Excel / CSV, hệ thống tự động bỏ qua các
                cột thông tin cá nhân khách mua (tên khách, số điện thoại, địa chỉ) trước khi phân
                tích.
              </p>
              <p>
                <strong className="font-semibold text-[#111C16]">
                  3. Kiểm soát Trợ lý AI và bảo mật giá vốn:
                </strong>{" "}
                Trợ lý AI thông minh được bật sẵn để hỗ trợ hỏi đáp tự nhiên, đồng thời chủ tiệm
                luôn có quyền bật chế độ ẩn giá vốn, chuyển về Chế độ cơ bản và xem nhật ký sử
                dụng ngay trong mục Cài đặt → Trợ lý AI.
              </p>
            </>
          )}
        </div>

        <div className="px-6 py-3.5 border-t border-[#E3E7E4] flex items-center justify-between gap-3">
          <a
            href={doc === "terms" ? "/terms" : "/privacy"}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs font-semibold text-[#0F7B4F] hover:underline inline-flex items-center gap-1"
          >
            Xem bản đầy đủ ↗
          </a>
          <button
            type="button"
            onClick={onClose}
            className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-medium cursor-pointer"
          >
            Đã hiểu
          </button>
        </div>
      </div>
    </div>
  );
}

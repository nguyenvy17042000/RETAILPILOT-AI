import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Clock,
  CreditCard,
  HelpCircle,
  KeyRound,
  LifeBuoy,
  Link2,
  Mail,
  MessageSquare,
  PackageCheck,
  Phone,
  Search,
  ShieldCheck,
  UserCheck,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState, type ComponentType, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { KiotVietApiGuideModal } from "../components/KiotVietApiGuideModal";
import { PublicFooter, PublicHeader } from "../components/PublicLayout";
import { fetchPublicSystemInfo, type PublicSystemInfoOut } from "../lib/api";
import { useOptionalAuth } from "../lib/auth";

const DEFAULT_PUBLIC_SYSTEM_INFO: PublicSystemInfoOut = {
  support_email: "hotro@retailpilot.vn",
  support_hours: "Thứ 2 – Thứ 7 (8:00 – 18:00)",
  support_hotline: null,
  support_zalo_url: null,
  company_legal_name: null,
  company_tax_code: null,
  company_address: null,
  refund_request_window_days: 14,
  payment_order_ttl_minutes: 30,
  ai_provider_label: "Trợ lý AI RetailPilot",
};

function normalizeVietnameseSearch(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[đĐ]/g, "d")
    .toLowerCase()
    .trim();
}

function cleanOptionalText(value: string | null | undefined): string {
  return (value || "").trim();
}

function isSafeHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url.trim());
}

function resolvePublicSystemInfo(data?: PublicSystemInfoOut): PublicSystemInfoOut {
  if (!data) {
    return DEFAULT_PUBLIC_SYSTEM_INFO;
  }
  return {
    support_email: cleanOptionalText(data.support_email) || DEFAULT_PUBLIC_SYSTEM_INFO.support_email,
    support_hours: cleanOptionalText(data.support_hours) || DEFAULT_PUBLIC_SYSTEM_INFO.support_hours,
    support_hotline: cleanOptionalText(data.support_hotline) || null,
    support_zalo_url: cleanOptionalText(data.support_zalo_url) || null,
    company_legal_name: cleanOptionalText(data.company_legal_name) || null,
    company_tax_code: cleanOptionalText(data.company_tax_code) || null,
    company_address: cleanOptionalText(data.company_address) || null,
    refund_request_window_days:
      Number.isFinite(data.refund_request_window_days) && data.refund_request_window_days > 0
        ? data.refund_request_window_days
        : DEFAULT_PUBLIC_SYSTEM_INFO.refund_request_window_days,
    payment_order_ttl_minutes:
      Number.isFinite(data.payment_order_ttl_minutes) && data.payment_order_ttl_minutes > 0
        ? data.payment_order_ttl_minutes
        : DEFAULT_PUBLIC_SYSTEM_INFO.payment_order_ttl_minutes,
    ai_provider_label:
      cleanOptionalText(data.ai_provider_label) || DEFAULT_PUBLIC_SYSTEM_INFO.ai_provider_label,
  };
}

interface FaqItem {
  id: string;
  question: string;
  searchText: string;
  renderAnswer: () => ReactNode;
}

interface FaqSection {
  id: "kiotviet-api" | "orders" | "ai-security" | "billing" | "account";
  tabLabel: string;
  title: string;
  subtitle: string;
  icon: ComponentType<{ className?: string; strokeWidth?: number; "aria-hidden"?: boolean | "true" | "false" }>;
  items: FaqItem[];
}

export function HelpCenterPage() {
  const location = useLocation();
  const auth = useOptionalAuth();
  const [searchQuery, setSearchQuery] = useState("");
  const [guideOpen, setGuideOpen] = useState(false);
  const [openMap, setOpenMap] = useState<Record<string, boolean>>({
    "kv-credentials": true,
  });

  const publicInfoQuery = useQuery<PublicSystemInfoOut>({
    queryKey: ["public-system-info"],
    queryFn: fetchPublicSystemInfo,
    staleTime: 5 * 60_000,
    retry: false,
  });

  const info = useMemo(
    () => resolvePublicSystemInfo(publicInfoQuery.data),
    [publicInfoQuery.data]
  );

  const isAuthenticated = Boolean(auth && !auth.loading && auth.user);
  const isCustomer = Boolean(
    isAuthenticated && (auth?.user?.role || "owner").toLowerCase() !== "admin"
  );
  const supportCtaTo = isCustomer ? "/app/settings?section=support" : "/login";

  const sections: FaqSection[] = useMemo(
    () => [
      {
        id: "kiotviet-api",
        tabLabel: "Dữ liệu cửa hàng",
        title: "Thêm dữ liệu cửa hàng (KiotViet & Excel / CSV)",
        subtitle: "Nhập tệp từ Sapo, MISA, Excel, kết nối KiotViet và dùng thử cửa hàng mẫu",
        icon: Link2,
        items: [
          {
            id: "excel-csv-upload",
            question: "Không dùng KiotViet thì nhập dữ liệu từ Sapo, MISA hoặc Excel như thế nào?",
            searchText:
              "khong dung kiotviet nhap du lieu excel csv sapo misa eshop so ban hang ipos file mau ghep cot",
            renderAnswer: () => (
              <div className="space-y-2">
                <p>
                  Vào mục{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Dữ liệu cửa hàng
                  </strong>{" "}
                  (hoặc màn hình thêm dữ liệu sau khi đăng nhập), chọn nguồn dữ liệu (Sapo, MISA
                  eShop, Sổ Bán Hàng, iPOS hoặc Excel / phần mềm khác) rồi tải lên tệp hóa đơn bán
                  hàng và tệp danh mục tồn kho.
                </p>
                <p>
                  Hệ thống tự nhận diện tên cột phổ biến, hỗ trợ ghép cột thủ công, kiểm tra trước
                  khi cập nhật và gộp lịch sử bán hàng an toàn mà không ghi trùng hóa đơn cũ.
                </p>
              </div>
            ),
          },
          {
            id: "kv-credentials",
            question: "Cách lấy Tên gian hàng, Client ID và Mã bảo mật trên KiotViet?",
            searchText:
              "lay ten gian hang client id ma bao mat secret kiotviet thiet lap ket noi api 4 buoc",
            renderAnswer: () => (
              <div className="space-y-3">
                <p>
                  Đăng nhập KiotViet bằng tài khoản chủ gian hàng trên máy tính, vào{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Thiết lập → Thiết lập cửa hàng → Thiết lập kết nối API
                  </strong>
                  . Copy đủ 3 thông tin: Tên gian hàng (phần chữ trước{" "}
                  <span className="font-mono text-xs bg-[#F6F7F6] px-1.5 py-0.5 rounded border border-[#E3E7E4]">
                    .kiotviet.vn
                  </span>
                  ), Client ID và Mã bảo mật.
                </p>
                <p className="text-xs text-[#526058]">
                  Lưu ý: Không bấm tạo lại Mã bảo mật mới nếu cửa hàng đang dùng kết nối KiotViet
                  cho một phần mềm khác.
                </p>
                <button
                  type="button"
                  onClick={() => setGuideOpen(true)}
                  className="inline-flex items-center gap-1.5 min-h-[36px] px-3 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCECE3] text-xs font-semibold text-[#0F7B4F] transition-colors cursor-pointer"
                >
                  <KeyRound className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Mở hướng dẫn 4 bước có hình minh họa</span>
                </button>
              </div>
            ),
          },
          {
            id: "kv-401-403",
            question: "Khắc phục lỗi không xác thực được quyền kết nối KiotViet",
            searchText:
              "loi 401 403 unauthorized forbidden quyen api nhap nham email client id ma bao mat sai",
            renderAnswer: () => (
              <div className="space-y-2">
                <p>Lỗi không xác thực xảy ra khi KiotViet từ chối quyền kết nối. Hãy kiểm tra 3 điểm sau:</p>
                <ul className="list-disc pl-5 space-y-1">
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Nhập nhầm email vào ô Client ID:
                    </strong>{" "}
                    Client ID là chuỗi mã trong mục Thiết lập kết nối API trên KiotViet, không phải
                    email đăng nhập KiotViet.
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Chưa bật quyền kết nối trên KiotViet:
                    </strong>{" "}
                    Nếu không thấy mục Thiết lập kết nối API hoặc bị từ chối quyền, hãy liên hệ nhân
                    viên KiotViet hỗ trợ bật quyền kết nối cho gian hàng.
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Copy thừa khoảng trắng hoặc đổi Mã bảo mật:
                    </strong>{" "}
                    Dán lại chính xác Client ID &amp; Mã bảo mật mới nhất rồi bấm kiểm tra kết nối.
                  </li>
                </ul>
              </div>
            ),
          },
          {
            id: "kv-timeout-504",
            question: "Xử lý khi KiotViet phản hồi chậm hoặc gián đoạn đồng bộ",
            searchText:
              "loi timeout 504 cham gian doan dong bo kiotviet qua tai",
            renderAnswer: () => (
              <p>
                Tình trạng quá thời gian chờ xảy ra khi hệ thống KiotViet phản hồi chậm hoặc số
                lượng hóa đơn đồng bộ lần đầu quá lớn. RetailPilot AI tự động chia nhỏ dữ liệu theo
                từng đợt; nếu gặp tình trạng này, bạn hãy vào{" "}
                <strong className="font-semibold text-[#111C16]">
                  Cài đặt → Kết nối &amp; dữ liệu KiotViet
                </strong>
                , kiểm tra đã chọn đúng 1 chi nhánh đang hoạt động rồi thử đồng bộ lại sau 2–5 phút.
                Các đêm tiếp theo hệ thống sẽ tự đồng bộ bổ sung nhẹ nhàng hơn.
              </p>
            ),
          },
          {
            id: "kv-no-invoices",
            question: "Khắc phục lỗi chưa có hóa đơn bán hàng hoặc mặt hàng bị bỏ qua",
            searchText:
              "chua co hoa don ban hang thieu gia von bo qua sku chan doan dong bo",
            renderAnswer: () => (
              <p>
                Để tính tốc độ bán và dự báo nhu cầu, gian hàng KiotViet cần có hóa đơn bán hàng ở
                trạng thái hoàn thành (hóa đơn đã hủy sẽ tự động được loại trừ). Những mặt hàng chưa
                cập nhật giá vốn hoặc chưa từng phát sinh lượt bán sẽ được liệt kê rõ trong mục{" "}
                <strong className="font-semibold text-[#111C16]">Chất lượng dữ liệu</strong> để bạn
                bổ sung trên KiotViet và đồng bộ lại.
              </p>
            ),
          },
          {
            id: "kv-demo-mode",
            question: "Cách dùng thử Chế độ dữ liệu mẫu 7,5 tháng mà không tốn 14 ngày dùng thử?",
            searchText:
              "che do du lieu mau 7,5 thang 7.5 thang dung thu khong ton 14 ngay demo",
            renderAnswer: () => (
              <p>
                Sau khi đăng nhập, tại màn hình{" "}
                <strong className="font-semibold text-[#111C16]">Chào mừng</strong> hoặc trang{" "}
                <strong className="font-semibold text-[#111C16]">Dự báo</strong>, bấm{" "}
                <strong className="font-semibold text-[#111C16]">Dùng thử</strong>. Hệ thống nạp sẵn
                dữ liệu cửa hàng tạp hóa mẫu trong 7,5 tháng để bạn thử xem dự báo, lập đơn nhập
                hàng theo vốn và hỏi Trợ lý AI ngay. Thời gian dùng thử 14 ngày chỉ bắt đầu tính khi
                bạn thêm dữ liệu thật (KiotViet hoặc Excel / CSV) hoặc thoát chế độ mẫu.
              </p>
            ),
          },
        ],
      },
      {
        id: "orders",
        tabLabel: "Dự báo & Nhập hàng",
        title: "Dự báo bán hàng & Lập đơn nhập hàng",
        subtitle: "Khung ngày dự báo, nhập số vốn dự chi, quy cách kiện và xuất đơn nhà cung cấp",
        icon: PackageCheck,
        items: [
          {
            id: "orders-horizon-budgets",
            question: "Cách chọn khung 7 / 14 / 30 ngày và nhập số vốn muốn chi?",
            searchText:
              "khung 7 14 30 ngay ngan sach von muon chi so sanh phuong an tiet kiem can bang mo rong du bao nhu cau",
            renderAnswer: () => (
              <div className="space-y-2">
                <p>
                  Chọn khung ngày theo vòng nhập hàng thực tế của cửa hàng:{" "}
                  <strong className="font-semibold text-[#111C16]">7 ngày</strong> cho hàng quay vòng
                  nhanh, <strong className="font-semibold text-[#111C16]">14 ngày</strong> cho hàng
                  tiêu dùng ổn định, và{" "}
                  <strong className="font-semibold text-[#111C16]">30 ngày</strong> cho hàng khô
                  hoặc mặt hàng lấy kiện lớn.
                </p>
                <p>
                  Tại trang <strong className="font-semibold text-[#111C16]">Nhập hàng</strong>, bạn
                  chỉ cần nhập số tiền dự định chi (hoặc chọn nhanh{" "}
                  <strong className="font-semibold text-[#111C16]">3 triệu / 5 triệu / 10 triệu</strong>
                  ) rồi bấm{" "}
                  <strong className="font-semibold text-[#111C16]">Gợi ý hàng cần nhập</strong>. Nếu
                  muốn đối chiếu thêm các mức vốn khác nhau, bạn có thể bấm{" "}
                  <strong className="font-semibold text-[#111C16]">
                    So sánh với phương án khác
                  </strong>
                  .
                </p>
              </div>
            ),
          },
          {
            id: "orders-skipped-skus",
            question: "Vì sao một số mặt hàng không được đề xuất nhập hàng?",
            searchText:
              "tai sao vi sao khong de xuat sku gia nhap lon hon gia ban moq quy cach kien dang co hang ve",
            renderAnswer: () => (
              <div className="space-y-2">
                <p>
                  Trong tab các mặt hàng bị bỏ qua hoặc hoãn nhập, nguyên nhân thường thuộc 1 trong
                  3 nhóm sau:
                </p>
                <ul className="list-disc pl-5 space-y-1">
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Giá nhập &gt;= giá bán:
                    </strong>{" "}
                    Hệ thống tự chặn mặt hàng có biên lợi nhuận bằng 0 hoặc âm để tránh nhập lỗ
                    (thường do nhập nhầm giá vốn trên KiotViet).
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Chưa đạt số lượng đặt tối thiểu / quy cách đóng kiện:
                    </strong>{" "}
                    Khi làm tròn theo bội số thùng/kiện tối thiểu, giá trị lô vượt quá ngân sách còn
                    lại nên mặt hàng được tạm hoãn.
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">Đang có hàng về:</strong> Tồn
                    kho hiện tại cộng với số lượng đang trên phiếu tạm/đơn đang về từ KiotViet đã đủ
                    bán trong khung ngày bạn chọn.
                  </li>
                </ul>
              </div>
            ),
          },
          {
            id: "orders-export-pn",
            question: "Cách xuất Excel hoặc đẩy phiếu tạm trên KiotViet?",
            searchText:
              "xuat excel kiotviet day phieu tam pnxxxxxx phieu nhap hang zalo pdf",
            renderAnswer: () => (
              <p>
                Sau khi kiểm tra số lượng và bấm chốt đơn nhập hàng trên RetailPilot AI, bạn có thể
                tải tệp <strong className="font-semibold text-[#111C16]">Excel chuẩn KiotViet</strong>
                , tải PDF hoặc sao chép tin nhắn gửi nhà cung cấp qua Zalo. Với gian hàng đã bật
                quyền tạo phiếu nhập trên KiotViet, bấm{" "}
                <strong className="font-semibold text-[#111C16]">Đẩy phiếu tạm</strong> để tạo ngay
                phiếu tạm trên KiotViet theo từng nhà cung cấp.
              </p>
            ),
          },
          {
            id: "orders-receive-stock",
            question: "Xác nhận nhận hàng để cộng tồn kho thực tế như thế nào?",
            searchText: "xac nhan nhan hang cong ton kho hoan tat phieu nhap doi soat",
            renderAnswer: () => (
              <p>
                Khi hàng về kho, bạn kiểm đếm số lượng thực tế và bấm hoàn tất phiếu nhập trên
                KiotViet (hoặc thực hiện đối soát / xác nhận nhận hàng ngay tại chi tiết đơn trên
                RetailPilot AI). Tồn kho khả dụng sẽ được cộng chính xác và trạng thái &ldquo;đang
                có hàng về&rdquo; sẽ được cập nhật cho chu kỳ đặt hàng kế tiếp.
              </p>
            ),
          },
        ],
      },
      {
        id: "ai-security",
        tabLabel: "Trợ lý AI & Bảo mật",
        title: "Trợ lý AI & Bảo mật dữ liệu",
        subtitle: "Chế độ cơ bản, Ẩn giá vốn, hạn mức lượt hỏi và minh bạch xử lý dữ liệu",
        icon: ShieldCheck,
        items: [
          {
            id: "ai-modes",
            question: "Phân biệt Chế độ cơ bản và Trợ lý AI thông minh",
            searchText:
              "che do co ban tro ly ai thong minh khac nhau noi bo",
            renderAnswer: () => (
              <p>
                <strong className="font-semibold text-[#111C16]">Chế độ cơ bản</strong> trả lời
                nhanh theo các mẫu phân tích sẵn có trong phần mềm dựa trên số liệu và quy tắc cửa
                hàng của bạn.{" "}
                <strong className="font-semibold text-[#111C16]">Trợ lý AI thông minh</strong> được
                bật sẵn để giải thích nguyên nhân biến động, so sánh phương án chia vốn và trả lời
                câu hỏi tiếng Việt tự nhiên theo dữ liệu thực tế của cửa hàng.
              </p>
            ),
          },
          {
            id: "ai-mask-cost",
            question: "Cách bật/tắt Ẩn giá vốn và kiểm soát quyền riêng tư với Trợ lý AI",
            searchText:
              "an gia von bao mat du lieu minh bach ai privacy",
            renderAnswer: () => (
              <div className="space-y-2.5">
                <p>
                  Bạn có thể bật hoặc tắt nhanh{" "}
                  <strong className="font-semibold text-[#111C16]">Ẩn giá vốn</strong> ngay trên
                  thanh công cụ của Trợ lý AI hoặc tại{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Trợ lý AI &amp; bảo mật
                  </strong>
                  . Khi bật, hệ thống tự động che giá vốn, lợi nhuận gộp và các con số tiền nhạy cảm
                  khi Trợ lý AI phân tích.
                </p>
                <Link
                  to="/privacy#ai-transparency"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F7B4F] hover:underline"
                >
                  <span>Xem chi tiết Minh bạch dữ liệu &amp; Trợ lý AI</span>
                  <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                </Link>
              </div>
            ),
          },
          {
            id: "ai-quota",
            question: "Hạn mức lượt hỏi Trợ lý AI mỗi tháng được tính ra sao?",
            searchText: "han muc luot hoi quota thang 100 1000 het luot",
            renderAnswer: () => (
              <p>
                Tài khoản dùng thử có sẵn <span className="font-semibold tnum">100</span> lượt hỏi
                Trợ lý AI trong kỳ dùng thử; gói trả phí tiêu chuẩn có{" "}
                <span className="font-semibold tnum">1.000</span> lượt hỏi mỗi tháng (chi tiết hiển
                thị trên Bảng giá và mục Cài đặt). Khi hết lượt hỏi Trợ lý AI thông minh trong tháng,
                bạn vẫn xem trang Tổng quan, lập đơn nhập hàng và dùng Chế độ cơ bản bình thường.
              </p>
            ),
          },
        ],
      },
      {
        id: "billing",
        tabLabel: "Gói cước & Hoàn tiền",
        title: "Gói cước, VietQR & Hoàn tiền",
        subtitle: "Dùng thử không thẻ, thanh toán VietQR theo đơn và chính sách hoàn tiền",
        icon: CreditCard,
        items: [
          {
            id: "billing-trial-no-card",
            question: "Dùng thử 14 ngày có cần thẻ thanh toán không? Hết hạn có tự trừ tiền không?",
            searchText: "dung thu 14 ngay khong the thanh toan tu dong gia han tru tien",
            renderAnswer: () => (
              <p>
                Không. RetailPilot AI không yêu cầu nhập thẻ khi đăng ký dùng thử{" "}
                <span className="tnum">14</span> ngày và không tự động thu phí khi hết hạn. Sau khi
                hết hạn, bạn vẫn xem và tải lại được toàn bộ các phiếu nhập hàng đã lập trước đó.
              </p>
            ),
          },
          {
            id: "billing-vietqr",
            question:
              "Quy trình tạo mã đơn VietQR, thời hạn hiệu lực và tự động kích hoạt sau chuyển khoản",
            searchText:
              "vietqr ma don 30 phut noi dung rp tu dong kich hoat chuyen khoan ngan hang",
            renderAnswer: () => (
              <p>
                Tại{" "}
                <strong className="font-semibold text-[#111C16]">
                  Cài đặt → Gói cước &amp; thanh toán
                </strong>
                , bạn chọn Gói tháng hoặc Gói năm để tạo mã đơn VietQR có hiệu lực trong{" "}
                <strong className="font-semibold text-[#111C16] tnum">
                  {info.payment_order_ttl_minutes} phút
                </strong>
                . Hãy giữ nguyên số tiền và nội dung chuyển khoản dạng{" "}
                <span className="font-mono text-xs bg-[#F6F7F6] px-1.5 py-0.5 rounded border border-[#E3E7E4]">
                  RP ...
                </span>{" "}
                khi quét QR — hệ thống đối soát giao dịch ngân hàng sẽ tự động kích hoạt gói cho cửa
                hàng ngay khi nhận được khoản thanh toán hợp lệ.
              </p>
            ),
          },
          {
            id: "billing-receipt-refund",
            question: `Cách tải biên nhận PDF và gửi yêu cầu hoàn tiền trong ${info.refund_request_window_days} ngày`,
            searchText:
              "bien nhan pdf hoa don hoan tien 14 ngay refund policy lich su thanh toan",
            renderAnswer: () => (
              <div className="space-y-2.5">
                <p>
                  Mọi giao dịch thanh toán thành công đều hiển thị trong{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Gói cước &amp; thanh toán → Lịch sử thanh toán
                  </strong>{" "}
                  kèm nút tải <strong className="font-semibold text-[#111C16]">Biên nhận PDF</strong>
                  . Trong vòng{" "}
                  <strong className="font-semibold text-[#111C16] tnum">
                    {info.refund_request_window_days} ngày
                  </strong>{" "}
                  kể từ thời điểm thanh toán thành công, bạn có thể bấm{" "}
                  <strong className="font-semibold text-[#111C16]">Yêu cầu hoàn tiền</strong> ngay
                  trên giao dịch đó và nhập thông tin ngân hàng nhận lại.
                </p>
                <Link
                  to="/refund-policy"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F7B4F] hover:underline"
                >
                  <span>Đọc đầy đủ Chính sách thanh toán &amp; Hoàn tiền</span>
                  <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                </Link>
              </div>
            ),
          },
        ],
      },
      {
        id: "account",
        tabLabel: "Tài khoản & Bảo mật",
        title: "Tài khoản, Phiên đăng nhập & Xóa dữ liệu",
        subtitle: "Xác minh email, bảo mật thiết bị đăng nhập và quyền tự xóa dữ liệu",
        icon: UserCheck,
        items: [
          {
            id: "account-otp",
            question: "Mã xác minh email có hiệu lực 5 phút hoạt động như thế nào?",
            searchText: "xac minh email otp 5 phut ma xac thuc dang ky doi email chua xac minh",
            renderAnswer: () => (
              <p>
                Khi đăng ký tài khoản mới, hệ thống gửi mã xác minh gồm 6 chữ số có hiệu lực{" "}
                <strong className="font-semibold text-[#111C16] tnum">5 phút</strong> tới email bạn
                đã nhập. Nếu lỡ gõ sai địa chỉ email trước khi xác minh xong, bạn có thể bấm đổi sang
                email đúng ngay tại màn hình xác minh để nhận mã mới.
              </p>
            ),
          },
          {
            id: "account-sessions-email",
            question: "Cách quản lý từng thiết bị đang đăng nhập và thay đổi email tài khoản",
            searchText:
              "phien dang nhap thiet bi thu hoi dang xuat tat ca thay doi email doi mat khau",
            renderAnswer: () => (
              <p>
                Vào{" "}
                <strong className="font-semibold text-[#111C16]">
                  Cài đặt → Thiết bị đăng nhập
                </strong>{" "}
                để xem danh sách thiết bị đang đăng nhập, địa chỉ IP và thời điểm hoạt động gần nhất.
                Bạn có thể đăng xuất từng thiết bị riêng lẻ hoặc bấm đăng xuất tất cả thiết bị khác.
                Khi muốn thay đổi email đăng nhập, thực hiện tại mục Thông tin cá nhân kèm bước xác
                minh email mới.
              </p>
            ),
          },
          {
            id: "account-delete",
            question: "Cách tự xóa tài khoản và toàn bộ dữ liệu cửa hàng vĩnh viễn",
            searchText: "xoa tai khoan xoa du lieu cua hang tu phuc vu vinh vien danger",
            renderAnswer: () => (
              <p>
                Chủ cửa hàng có quyền tự phục vụ xóa tài khoản và toàn bộ dữ liệu cửa hàng tại{" "}
                <strong className="font-semibold text-[#111C16]">
                  Cài đặt → Xóa tài khoản
                </strong>
                . Sau khi xác nhận mật khẩu, tài khoản và dữ liệu vận hành cửa hàng sẽ được xóa vĩnh
                viễn khỏi hệ thống.
              </p>
            ),
          },
        ],
      },
    ],
    [info.payment_order_ttl_minutes, info.refund_request_window_days]
  );

  const normalizedQuery = useMemo(() => normalizeVietnameseSearch(searchQuery), [searchQuery]);

  const filteredSections = useMemo(() => {
    if (!normalizedQuery) {
      return sections;
    }
    return sections
      .map((section) => {
        const sectionMatches = normalizeVietnameseSearch(
          `${section.title} ${section.subtitle}`
        ).includes(normalizedQuery);
        if (sectionMatches) {
          return section;
        }
        const matchedItems = section.items.filter((item) => {
          const haystack = normalizeVietnameseSearch(`${item.question} ${item.searchText}`);
          return haystack.includes(normalizedQuery);
        });
        return { ...section, items: matchedItems };
      })
      .filter((section) => section.items.length > 0);
  }, [normalizedQuery, sections]);

  const totalMatches = useMemo(
    () => filteredSections.reduce((sum, sec) => sum + sec.items.length, 0),
    [filteredSections]
  );

  useEffect(() => {
    if (!normalizedQuery) {
      return;
    }
    const nextOpen: Record<string, boolean> = {};
    for (const sec of filteredSections) {
      for (const item of sec.items) {
        nextOpen[item.id] = true;
      }
    }
    setOpenMap(nextOpen);
  }, [filteredSections, normalizedQuery]);

  useEffect(() => {
    if (location.hash) {
      const targetId = location.hash.replace(/^#/, "");
      const element = document.getElementById(targetId);
      if (element) {
        element.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [location.hash]);

  const toggleItem = (id: string) => {
    setOpenMap((prev) => ({
      ...prev,
      [id]: !prev[id],
    }));
  };

  const supportHotline = cleanOptionalText(info.support_hotline);
  const supportZaloUrl = cleanOptionalText(info.support_zalo_url);
  const showZalo = Boolean(supportZaloUrl && isSafeHttpUrl(supportZaloUrl));

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col overflow-x-clip">
      <PublicHeader activePage="help" />

      <main className="flex-1 max-w-[1200px] w-full mx-auto px-4 lg:px-6 py-8 lg:py-12 space-y-10">
        {/* Hero Header + Instant Vietnamese Search */}
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 sm:p-8 space-y-6">
          <div className="max-w-[740px] space-y-2.5">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[#EBF4EF] border border-[#C6DFD2] text-xs font-semibold text-[#0F7B4F]">
              <HelpCircle className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>Trung tâm trợ giúp RetailPilot AI</span>
            </span>
            <h1 className="text-[26px] sm:text-[34px] font-semibold tracking-[-0.02em] text-[#111C16] leading-tight">
              Hướng dẫn sử dụng &amp; Xử lý sự cố nhanh
            </h1>
            <p className="text-sm sm:text-base text-[#526058] leading-relaxed">
              Tìm nhanh hướng dẫn kết nối KiotViet, lập đơn nhập hàng theo ngân sách, bảo mật Trợ lý
              AI và chính sách thanh toán VietQR.
            </p>
          </div>

          <div className="relative max-w-[600px]">
            <Search
              className="w-4 h-4 text-[#6E7B73] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Tìm câu hỏi: KiotViet, đơn nhập, VietQR..."
              aria-label="Tìm kiếm câu hỏi thường gặp"
              className="w-full min-h-[44px] pl-10 pr-10 rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] text-sm text-[#111C16] placeholder:text-[#6E7B73] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] transition-colors"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                aria-label="Xóa từ khóa tìm kiếm"
                className="w-7 h-7 rounded-[6px] absolute right-2 top-1/2 -translate-y-1/2 inline-flex items-center justify-center text-[#526058] hover:bg-[#E3E7E4]/60 hover:text-[#111C16] cursor-pointer"
              >
                <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              </button>
            )}
          </div>

          {normalizedQuery && (
            <p className="text-xs text-[#526058] tnum">
              Tìm thấy <strong className="font-semibold text-[#111C16]">{totalMatches}</strong> câu
              hỏi phù hợp với &ldquo;{searchQuery.trim()}&rdquo;.
            </p>
          )}
        </section>

        {/* 3 Quick Action Cards */}
        <section aria-label="Tác vụ hỗ trợ nhanh" className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-5 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center">
                <KeyRound className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              </span>
              <h2 className="text-base font-semibold text-[#111C16]">
                Hướng dẫn kết nối KiotViet (4 bước trực quan)
              </h2>
              <p className="text-sm text-[#526058] leading-relaxed">
                Xem mô phỏng từng bước lấy Tên gian hàng, Client ID và Mã bảo mật ngay trên màn hình
                KiotViet.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setGuideOpen(true)}
              className="min-h-[40px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCECE3] text-sm font-semibold text-[#0F7B4F] inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              <span>Xem hướng dẫn 4 bước</span>
              <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            </button>
          </article>

          <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-5 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center">
                <MessageSquare className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              </span>
              <h2 className="text-base font-semibold text-[#111C16]">
                Gửi yêu cầu hỗ trợ trực tiếp
              </h2>
              <p className="text-sm text-[#526058] leading-relaxed">
                {isCustomer
                  ? "Mở phiếu hỗ trợ ngay trong khu vực Cài đặt để đội kỹ thuật kiểm tra cấu hình cửa hàng."
                  : "Đăng nhập tài khoản để gửi phiếu hỗ trợ trực tiếp hoặc gửi email cho đội kỹ thuật."}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Link
                to={supportCtaTo}
                className="flex-1 min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap"
              >
                <span>Gửi yêu cầu hỗ trợ</span>
                <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              </Link>
              {!isCustomer && (
                <a
                  href={`mailto:${info.support_email}`}
                  className="min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#111C16] inline-flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Mail className="w-4 h-4 text-[#526058]" strokeWidth={1.6} aria-hidden="true" />
                  <span>Email</span>
                </a>
              )}
            </div>
          </article>

          <article className="bg-[#FFFBF2] border border-[#EFE0C4] rounded-[14px] p-5 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <span className="w-9 h-9 rounded-[9px] bg-[#FFFFFF] border border-[#EFE0C4] text-[#B45309] inline-flex items-center justify-center">
                <CreditCard className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              </span>
              <h2 className="text-base font-semibold text-[#111C16] tnum">
                Thanh toán VietQR &amp; Hoàn tiền {info.refund_request_window_days} ngày
              </h2>
              <p className="text-sm text-[#526058] leading-relaxed">
                Xem quy định đối soát chuyển khoản VietQR, biên nhận điện tử và điều kiện hoàn tiền
                trong {info.refund_request_window_days} ngày.
              </p>
            </div>
            <Link
              to="/refund-policy"
              className="min-h-[40px] px-4 rounded-[9px] border border-[#EFE0C4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-semibold text-[#111C16] inline-flex items-center justify-center gap-1.5 transition-colors"
            >
              <span>Xem chính sách hoàn tiền</span>
              <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            </Link>
          </article>
        </section>

        {/* Quick Section Anchor Bar — Clean 5-Column Row / Even Grid */}
        {!normalizedQuery && (
          <nav
            aria-label="Chủ đề hướng dẫn"
            className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2"
          >
            {sections.map((section, idx) => {
              const TabIcon = section.icon;
              return (
                <a
                  key={section.id}
                  href={`#${section.id}`}
                  className={`min-h-[40px] px-3 rounded-[9px] bg-[#FFFFFF] border border-[#E3E7E4] hover:border-[#0F7B4F] hover:text-[#0F7B4F] text-xs sm:text-[13px] font-medium text-[#526058] inline-flex items-center justify-center gap-1.5 text-center transition-colors ${
                    idx === sections.length - 1 ? "col-span-2 sm:col-span-1" : ""
                  }`}
                >
                  <TabIcon className="w-3.5 h-3.5 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span className="truncate">{section.tabLabel}</span>
                </a>
              );
            })}
          </nav>
        )}

        {/* 5 Structured FAQ & Troubleshooting Sections */}
        {filteredSections.length === 0 ? (
          <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-8 text-center space-y-4">
            <p className="text-base font-semibold text-[#111C16]">
              Không tìm thấy câu hỏi phù hợp với &ldquo;{searchQuery.trim()}&rdquo;
            </p>
            <p className="text-sm text-[#526058] max-w-[520px] mx-auto">
              Bạn có thể thử từ khóa ngắn hơn (ví dụ: kết nối KiotViet, đồng bộ chậm, dữ liệu mẫu, phiếu tạm, VietQR)
              hoặc liên hệ đội ngũ hỗ trợ ở bên dưới.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#111C16] cursor-pointer"
              >
                Xóa bộ lọc tìm kiếm
              </button>
            </div>
          </section>
        ) : (
          <div className="space-y-8">
            {filteredSections.map((section) => {
              const Icon = section.icon;
              return (
                <section
                  key={section.id}
                  id={section.id}
                  className="scroll-mt-20 space-y-3.5"
                >
                  <div className="flex items-start gap-3">
                    <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0 mt-0.5">
                      <Icon className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                    </span>
                    <div className="space-y-0.5">
                      <h2 className="text-lg sm:text-xl font-semibold text-[#111C16]">
                        {section.title}
                      </h2>
                      <p className="text-sm text-[#526058]">{section.subtitle}</p>
                    </div>
                  </div>

                  <div className="space-y-2.5">
                    {section.items.map((item) => {
                      const isOpen = Boolean(openMap[item.id]);
                      const panelId = `faq-panel-${item.id}`;
                      return (
                        <article
                          key={item.id}
                          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
                        >
                          <button
                            type="button"
                            aria-expanded={isOpen}
                            aria-controls={panelId}
                            onClick={() => toggleItem(item.id)}
                            className="w-full px-5 py-4 text-left flex items-center justify-between gap-4 hover:bg-[#F6F7F6]/70 transition-colors cursor-pointer"
                          >
                            <span className="text-[15px] font-semibold text-[#111C16] leading-snug">
                              {item.question}
                            </span>
                            {isOpen ? (
                              <ChevronUp
                                className="w-4 h-4 text-[#0F7B4F] shrink-0"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                            ) : (
                              <ChevronDown
                                className="w-4 h-4 text-[#526058] shrink-0"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                            )}
                          </button>

                          {isOpen && (
                            <div
                              id={panelId}
                              className="px-5 pb-4 pt-1 border-t border-[#E3E7E4]/70 text-sm text-[#526058] leading-relaxed"
                            >
                              {item.renderAnswer()}
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </section>
              );
            })}
          </div>
        )}

        {/* Bottom Contact Card */}
        <section
          aria-label="Kênh liên hệ hỗ trợ"
          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 sm:p-8 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6"
        >
          <div className="space-y-3 max-w-[660px]">
            <h2 className="text-lg sm:text-xl font-semibold text-[#111C16]">
              Vẫn cần hỗ trợ kiểm tra trực tiếp cho cửa hàng của bạn?
            </h2>
            <p className="text-sm text-[#526058] leading-relaxed">
              Đội ngũ kỹ thuật RetailPilot AI hỗ trợ thiết lập KiotViet, đối soát giao dịch VietQR và
              giải đáp thắc mắc về đơn nhập hàng trong giờ làm việc.
            </p>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-sm text-[#111C16]">
              <a
                href={`mailto:${info.support_email}`}
                className="inline-flex items-center gap-2 font-medium text-[#0F7B4F] hover:underline"
              >
                <Mail className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>{info.support_email}</span>
              </a>

              <span className="inline-flex items-center gap-2 text-[#526058]">
                <Clock className="w-4 h-4 text-[#6E7B73] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>{info.support_hours}</span>
              </span>

              {supportHotline && (
                <a
                  href={`tel:${supportHotline.replace(/\s+/g, "")}`}
                  className="inline-flex items-center gap-2 font-medium text-[#111C16] hover:text-[#0F7B4F] tnum"
                >
                  <Phone className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>{supportHotline}</span>
                </a>
              )}

              {showZalo && (
                <a
                  href={supportZaloUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 font-medium text-[#0F7B4F] hover:underline"
                >
                  <MessageSquare className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Hỗ trợ qua Zalo OA</span>
                </a>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 shrink-0">
            <Link
              to={supportCtaTo}
              className="min-h-[42px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors whitespace-nowrap"
            >
              <LifeBuoy className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>Gửi yêu cầu hỗ trợ</span>
            </Link>
            {!isCustomer && (
              <a
                href={`mailto:${info.support_email}`}
                className="min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#111C16] inline-flex items-center justify-center gap-2 transition-colors whitespace-nowrap"
              >
                <Mail className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.6} aria-hidden="true" />
                <span>Gửi email hỗ trợ</span>
              </a>
            )}
          </div>
        </section>
      </main>

      <PublicFooter />

      <KiotVietApiGuideModal open={guideOpen} onClose={() => setGuideOpen(false)} />
    </div>
  );
}

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Building2,
  Clock,
  CreditCard,
  FileText,
  HelpCircle,
  Lock,
  Mail,
  MessageSquare,
  Phone,
  RefreshCw,
  Scale,
} from "lucide-react";
import { useEffect, useMemo } from "react";
import { Link, useLocation } from "react-router-dom";

import { PublicFooter, PublicHeader } from "../components/PublicLayout";
import { fetchPublicSystemInfo, type PublicSystemInfoOut } from "../lib/api";

export interface LegalPageProps {
  kind: "terms" | "privacy" | "refund";
}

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

const LEGAL_TABS: readonly {
  kind: LegalPageProps["kind"];
  to: string;
  label: string;
  icon: typeof FileText;
}[] = [
  { kind: "terms", to: "/terms", label: "Điều khoản sử dụng", icon: Scale },
  { kind: "privacy", to: "/privacy", label: "Chính sách bảo mật", icon: Lock },
  { kind: "refund", to: "/refund-policy", label: "Thanh toán & Hoàn tiền", icon: CreditCard },
];

export function LegalPage({ kind }: LegalPageProps) {
  const { hash, pathname } = useLocation();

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

  useEffect(() => {
    if (hash) {
      const targetId = hash.replace(/^#/, "");
      const element = document.getElementById(targetId);
      if (element) {
        element.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [hash, pathname, kind]);

  const companyLegalName = cleanOptionalText(info.company_legal_name);
  const companyTaxCode = cleanOptionalText(info.company_tax_code);
  const companyAddress = cleanOptionalText(info.company_address);
  const hasLegalEntity = Boolean(companyLegalName || companyTaxCode || companyAddress);

  const supportHotline = cleanOptionalText(info.support_hotline);
  const supportZaloUrl = cleanOptionalText(info.support_zalo_url);
  const showZalo = Boolean(supportZaloUrl && isSafeHttpUrl(supportZaloUrl));

  const documentMeta =
    kind === "terms"
      ? {
          badge: "Tài liệu pháp lý",
          title: "Điều khoản sử dụng dịch vụ RetailPilot AI",
          subtitle:
            "Quy định về quyền dùng thử 14 ngày không thẻ, phạm vi hỗ trợ dự báo bán hàng & quyết định nhập hàng, quyền sở hữu dữ liệu và nguồn dữ liệu cửa hàng.",
        }
      : kind === "privacy"
        ? {
            badge: "Bảo mật & Quyền riêng tư",
            title: "Chính sách bảo mật & Quyền riêng tư",
            subtitle:
              "Cam kết thu thập tối thiểu dữ liệu, tách biệt hoàn toàn dữ liệu giữa từng cửa hàng, bảo mật dữ liệu nhập và minh bạch xử lý Trợ lý AI.",
          }
        : {
            badge: "Chính sách thương mại",
            title: "Chính sách thanh toán, gia hạn & hoàn tiền",
            subtitle: `Quy trình thanh toán chuyển khoản VietQR theo mã đơn ${info.payment_order_ttl_minutes} phút, không tự động trừ thẻ và hoàn tiền trong ${info.refund_request_window_days} ngày.`,
          };

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col overflow-x-clip">
      <PublicHeader activePage="legal" />

      <main className="flex-1 max-w-[1000px] w-full mx-auto px-4 lg:px-6 py-8 lg:py-12 space-y-6">
        {/* Top Switcher Tabs */}
        <nav
          aria-label="Chuyển tài liệu pháp lý"
          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-2 flex flex-wrap items-center gap-2"
        >
          {LEGAL_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = tab.kind === kind;
            return (
              <Link
                key={tab.kind}
                to={tab.to}
                aria-current={active ? "page" : undefined}
                className={`min-h-[40px] px-4 rounded-[10px] inline-flex items-center gap-2 text-sm transition-colors ${
                  active
                    ? "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2] font-semibold"
                    : "text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] font-medium border border-transparent"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>{tab.label}</span>
              </Link>
            );
          })}

          <Link
            to="/help"
            className="sm:ml-auto min-h-[40px] px-3.5 rounded-[10px] inline-flex items-center gap-1.5 text-xs sm:text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#0F7B4F] transition-colors"
          >
            <HelpCircle className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            <span>Trung tâm trợ giúp</span>
          </Link>
        </nav>

        {/* Document Header */}
        <header className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 sm:p-8 space-y-3">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[#EBF4EF] border border-[#C6DFD2] text-xs font-semibold text-[#0F7B4F]">
            <FileText className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            <span>{documentMeta.badge}</span>
          </span>
          <h1 className="text-[24px] sm:text-[32px] font-semibold tracking-[-0.02em] text-[#111C16] leading-tight">
            {documentMeta.title}
          </h1>
          <p className="text-sm sm:text-base text-[#526058] leading-relaxed">
            {documentMeta.subtitle}
          </p>
        </header>

        {/* Document Body */}
        <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 sm:p-8 space-y-7 text-sm sm:text-[15px] text-[#526058] leading-relaxed">
          {kind === "terms" && (
            <>
              <section id="terms-scope" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  1. Giới thiệu &amp; phạm vi dịch vụ
                </h2>
                <p>
                  RetailPilot AI là trợ lý dự báo bán hàng và hỗ trợ quyết định nhập hàng theo vốn
                  dành cho cửa hàng bán lẻ (tiệm tạp hóa, siêu thị mini, cửa hàng tiện lợi), hỗ trợ
                  kết nối tự động KiotViet hoặc nhập tệp Excel / CSV từ các phần mềm bán hàng như
                  Sapo, MISA eShop, Sổ Bán Hàng, iPOS hay bảng tính của cửa hàng.
                </p>
                <p>
                  Khi đăng ký tài khoản hoặc sử dụng dịch vụ, bạn xác nhận mình là chủ cửa hàng hoặc
                  người được ủy quyền hợp pháp của cửa hàng sử dụng dịch vụ.
                </p>
              </section>

              <section id="terms-trial" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  2. Dùng thử 14 ngày không thẻ &amp; nguyên tắc chống lạm dụng mỗi cửa hàng/email
                </h2>
                <p>
                  Mỗi cửa hàng mới được trải nghiệm đầy đủ tính năng cốt lõi trong{" "}
                  <strong className="font-semibold text-[#111C16] tnum">14 ngày</strong> miễn phí mà
                  không cần nhập thông tin thẻ thanh toán và không tự động gia hạn thu phí khi hết
                  hạn. Nếu bạn bật <strong className="font-semibold text-[#111C16]">Chế độ cửa hàng mẫu</strong>{" "}
                  để tham khảo giao diện trước khi thêm dữ liệu thực, thời hạn dùng thử 14 ngày chưa
                  bắt đầu tính cho tới khi bạn thêm dữ liệu cửa hàng thật (kết nối KiotViet hoặc tải
                  tệp Excel / CSV) hoặc thoát chế độ mẫu.
                </p>
                <p>
                  Để bảo đảm công bằng tài nguyên hệ thống, mỗi địa chỉ email và mỗi cửa hàng chỉ
                  được áp dụng 01 kỳ dùng thử miễn phí. RetailPilot AI có quyền từ chối hoặc chấm
                  dứt quyền dùng thử đối với các trường hợp đăng ký trùng lặp nhiều tài khoản cho
                  cùng một cửa hàng nhằm kéo dài thời gian miễn phí.
                </p>
              </section>

              <section id="terms-decision-support" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  3. Vai trò hỗ trợ quyết định nhập hàng — chủ cửa hàng kiểm tra và phê duyệt cuối cùng
                </h2>
                <p>
                  Các con số dự báo nhu cầu (7 / 14 / 30 ngày), cảnh báo tồn kho và gợi ý số lượng
                  nhập theo số vốn bạn chọn được tính toán dựa trên dữ liệu lịch sử và cấu hình cửa
                  hàng do bạn cung cấp.
                </p>
                <p>
                  RetailPilot AI đóng vai trò công cụ hỗ trợ ra quyết định; chủ cửa hàng luôn là người
                  rà soát, điều chỉnh số lượng, kiểm tra lại giá nhập, hạn sử dụng, điều kiện nhà
                  cung cấp và chịu trách nhiệm phê duyệt cuối cùng trước khi xuất tệp đặt hàng, gửi
                  Zalo nhà cung cấp hoặc đẩy phiếu tạm lên KiotViet.
                </p>
              </section>

              <section id="terms-ownership" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  4. Quyền sở hữu dữ liệu cửa hàng
                </h2>
                <p>
                  Toàn bộ dữ liệu danh mục hàng hóa, giá vốn, giá bán, tồn kho, lịch sử hóa đơn và
                  đơn nhập hàng thuộc toàn quyền sở hữu của chủ cửa hàng. RetailPilot AI chỉ xử lý
                  dữ liệu này để cung cấp tính năng phân tích, dự báo và Trợ lý AI cho chính cửa
                  hàng của bạn; tuyệt đối không bán, cho thuê hoặc chia sẻ số liệu kinh doanh cho
                  bên thứ ba hay cửa hàng khác.
                </p>
              </section>

              <section id="terms-kiotviet" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  5. Nguồn dữ liệu cửa hàng &amp; tích hợp phần mềm bán hàng bên thứ ba
                </h2>
                <p>
                  Bạn có thể đưa dữ liệu vào RetailPilot AI bằng cách tải tệp Excel / CSV định kỳ
                  hoặc kết nối trực tiếp với gian hàng KiotViet thông qua quyền truy cập do chính
                  cửa hàng cấp. Với kết nối KiotViet, quá trình đồng bộ hoặc đẩy phiếu tạm có thể
                  tạm thời gián đoạn khi hệ thống KiotViet bảo trì, thay đổi giới hạn lưu lượng,
                  hoặc khi chủ cửa hàng thay đổi/thu hồi thông tin kết nối.
                </p>
                <p>
                  RetailPilot AI nỗ lực kiểm tra chất lượng dữ liệu đầu vào và cảnh báo minh bạch,
                  nhưng không chịu trách nhiệm đối với sự cố gián đoạn từ hệ thống bên thứ ba hoặc
                  sai lệch do dữ liệu gốc chưa được cập nhật đầy đủ.
                </p>
              </section>

              <section id="terms-termination" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  6. Thanh toán, chấm dứt sử dụng &amp; xóa tài khoản
                </h2>
                <p>
                  Gói dịch vụ trả phí được kích hoạt theo hình thức thanh toán chủ động qua VietQR
                  theo{" "}
                  <Link to="/refund-policy" className="font-semibold text-[#0F7B4F] hover:underline">
                    Chính sách thanh toán &amp; hoàn tiền
                  </Link>
                  . Khi hết hạn dùng thử hoặc gói trả phí, cửa hàng vẫn giữ quyền xem lại và tải tệp
                  các đơn nhập hàng đã chốt mà không bị mất dữ liệu.
                </p>
                <p>
                  Bạn có quyền ngừng sử dụng, quản lý thu hồi phiên đăng nhập hoặc tự thực hiện xóa
                  vĩnh viễn tài khoản và toàn bộ dữ liệu cửa hàng bất kỳ lúc nào tại mục{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Tài khoản &amp; bảo mật
                  </strong>
                  .
                </p>
              </section>

              <section id="terms-general" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  7. Điều khoản chung &amp; liên hệ
                </h2>
                <p>
                  Điều khoản sử dụng có thể được cập nhật để phản ánh tính năng mới hoặc yêu cầu pháp
                  lý; mọi thay đổi quan trọng sẽ được thông báo trên hệ thống hoặc qua email đã xác
                  minh. Mọi thắc mắc hoặc yêu cầu hỗ trợ, vui lòng liên hệ{" "}
                  <a
                    href={`mailto:${info.support_email}`}
                    className="font-semibold text-[#0F7B4F] hover:underline"
                  >
                    {info.support_email}
                  </a>{" "}
                  ({info.support_hours}).
                </p>
              </section>
            </>
          )}

          {kind === "privacy" && (
            <>
              <section id="privacy-minimization" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  1. Dữ liệu thu thập tối thiểu &amp; loại bỏ tự động thông tin cá nhân khách mua lẻ
                </h2>
                <p>
                  RetailPilot AI chỉ thu thập dữ liệu tối thiểu cần thiết để vận hành tài khoản và
                  tính toán nhập hàng, bao gồm: email đăng nhập, tên hiển thị, thông tin cửa hàng,
                  danh mục hàng hóa, giá nhập/giá bán, tồn kho, nhà cung cấp và tổng hợp số lượng
                  bán theo hóa đơn.
                </p>
                <p>
                  Khi bạn tải tệp Excel / CSV hoặc đồng bộ hóa đơn từ KiotViet, hệ thống{" "}
                  <strong className="font-semibold text-[#111C16]">
                    tự động loại bỏ thông tin cá nhân của khách mua lẻ
                  </strong>{" "}
                  như tên khách hàng, số điện thoại hay địa chỉ giao hàng — chúng tôi không lưu trữ
                  hồ sơ người mua cuối.
                </p>
              </section>

              <section id="privacy-isolation" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  2. Tách biệt hoàn toàn dữ liệu giữa từng cửa hàng
                </h2>
                <p>
                  Mỗi cửa hàng có một kho dữ liệu tách biệt hoàn toàn. Mọi số liệu trang Dự báo,
                  hàng hóa, tồn kho, đơn nhập hàng, quy tắc ghi nhớ và hội thoại Trợ lý AI đều được
                  lưu riêng cho từng cửa hàng, bảo đảm không bao giờ rò rỉ hoặc trộn lẫn giữa các
                  cửa hàng.
                </p>
              </section>

              <section id="privacy-kiotviet-encryption" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  3. Mã hóa thông tin kết nối — bảo vệ Mã bảo mật
                </h2>
                <p>
                  Nếu bạn sử dụng kết nối KiotViet, thông tin kết nối (đặc biệt là{" "}
                  <strong className="font-semibold text-[#111C16]">Mã bảo mật</strong>) được mã hóa
                  trước khi lưu trữ trong hệ thống. Sau khi lưu, Mã bảo mật được ẩn hoàn toàn và
                  không bao giờ hiển thị lại trên màn hình.
                </p>
              </section>

              <section id="ai-transparency" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  4. Minh bạch Trợ lý AI &amp; bảo mật dữ liệu
                </h2>

                <p>
                  Để giúp chủ tiệm hỏi đáp số liệu và tính phương án chia vốn nhập hàng bằng tiếng
                  Việt tự nhiên ngay từ lần đầu sử dụng, cửa hàng mới được bật sẵn{" "}
                  <strong className="font-semibold text-[#111C16]">Trợ lý AI thông minh</strong> với
                  khả năng phân tích đầy đủ tồn kho, doanh thu và lợi nhuận.
                </p>

                <ul className="list-disc pl-5 space-y-1.5">
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Nút 1 chạm Ẩn giá vốn:
                    </strong>{" "}
                    Tại{" "}
                    <strong className="font-semibold text-[#111C16]">
                      Cài đặt → Trợ lý AI
                    </strong>{" "}
                    (hoặc ngay trong bảng Trợ lý AI), bạn có thể bật{" "}
                    <strong className="font-semibold text-[#111C16]">Ẩn giá vốn</strong> để hệ
                    thống tự động che giá nhập, lợi nhuận gộp và các con số tiền nhạy cảm khi trò
                    chuyện với Trợ lý AI.
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Chuyển về Chế độ cơ bản bất kỳ lúc nào:
                    </strong>{" "}
                    Nếu chỉ muốn tra cứu nhanh theo các mẫu có sẵn mà không dùng Trợ lý AI thông
                    minh, bạn có thể chuyển sang{" "}
                    <strong className="font-semibold text-[#111C16]">Chế độ cơ bản</strong> chỉ với
                    1 chạm ngay trong phần cài đặt.
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Dữ liệu cửa hàng chỉ phục vụ riêng cho bạn:
                    </strong>{" "}
                    Số liệu tồn kho, doanh thu và nội dung hội thoại của bạn chỉ phục vụ cho câu trả
                    lời tại thời điểm hỏi, tuyệt đối không chia sẻ cho đối thủ cạnh tranh hay sử
                    dụng cho mục đích bên ngoài.
                  </li>
                </ul>
              </section>

              <section id="privacy-retention" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  5. Thời hạn lưu trữ, sao lưu &amp; quyền xóa tài khoản/dữ liệu vĩnh viễn
                </h2>
                <p>
                  Dữ liệu cửa hàng được lưu trữ và sao lưu an toàn trong thời gian tài khoản còn hoạt
                  động (hoặc giữ ở chế độ chỉ xem lịch sử đơn sau khi hết hạn gói). Chủ cửa hàng có
                  toàn quyền tự phục vụ xóa tài khoản và toàn bộ dữ liệu cửa hàng vĩnh viễn tại{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Tài khoản &amp; bảo mật
                  </strong>
                  ; dữ liệu sẽ bị xóa khỏi hệ thống vận hành (ngoại trừ chứng từ thanh toán bắt buộc
                  lưu đối soát kế toán theo quy định nếu có giao dịch trả phí).
                </p>
              </section>

              <section id="privacy-cookies" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  6. Bảo mật phiên đăng nhập &amp; liên hệ hỗ trợ
                </h2>
                <p>
                  RetailPilot AI sử dụng phiên đăng nhập được mã hóa bảo vệ an toàn trên trình duyệt
                  để ngăn truy cập trái phép và không theo dõi quảng cáo bên thứ ba. Bạn có thể kiểm
                  tra và đăng xuất từng thiết bị đang dùng trong mục{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Tài khoản &amp; bảo mật
                  </strong>
                  . Mọi báo cáo về an toàn thông tin vui lòng gửi tới{" "}
                  <a
                    href={`mailto:${info.support_email}`}
                    className="font-semibold text-[#0F7B4F] hover:underline"
                  >
                    {info.support_email}
                  </a>
                  .
                </p>
              </section>
            </>
          )}

          {kind === "refund" && (
            <>
              <section id="refund-no-autopay" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  1. Nguyên tắc minh bạch &amp; không tự động trừ thẻ
                </h2>
                <p>
                  RetailPilot AI không thu thập thẻ tín dụng/ghi nợ khi đăng ký dùng thử 14 ngày và
                  không thực hiện tự động gia hạn trừ tiền. Mọi khoản nâng cấp hoặc gia hạn đều do
                  chủ cửa hàng chủ động khởi tạo khi có nhu cầu tiếp tục sử dụng.
                </p>
              </section>

              <section id="refund-vietqr" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  2. Thanh toán qua chuyển khoản VietQR theo từng mã đơn có hiệu lực{" "}
                  <span className="tnum">{info.payment_order_ttl_minutes}</span> phút
                </h2>
                <p>
                  Khi bạn chọn Gói tháng hoặc Gói năm tại{" "}
                  <strong className="font-semibold text-[#111C16]">
                    Cài đặt → Gói dịch vụ
                  </strong>{" "}
                  (hoặc màn hình thanh toán), hệ thống tạo một mã đơn thanh toán riêng kèm mã
                  VietQR, số tiền chính xác và nội dung chuyển khoản định danh dạng{" "}
                  <span className="font-mono text-xs bg-[#F6F7F6] px-1.5 py-0.5 rounded border border-[#E3E7E4]">
                    RP ...
                  </span>
                  . Mỗi mã đơn có hiệu lực trong{" "}
                  <strong className="font-semibold text-[#111C16] tnum">
                    {info.payment_order_ttl_minutes} phút
                  </strong>{" "}
                  để bảo đảm đối soát đúng gói và đúng cửa hàng.
                </p>
              </section>

              <section id="refund-activation" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  3. Kích hoạt gói tự động qua đối soát ngân hàng &amp; kênh duyệt thủ công
                </h2>
                <p>
                  Sau khi bạn chuyển khoản đúng số tiền và đúng nội dung{" "}
                  <span className="font-mono text-xs">RP ...</span> trong thời gian hiệu lực, hệ
                  thống đối soát ngân hàng sẽ tự động kích hoạt gói, gia hạn ngày sử dụng và phát
                  hành biên nhận PDF ngay trong lịch sử thanh toán. Trong trường hợp ngân hàng chậm
                  cập nhật hoặc phát sinh cần kiểm tra thủ công, đội ngũ hỗ trợ có kênh xác minh
                  biên lai và kích hoạt trực tiếp cho cửa hàng.
                </p>
              </section>

              <section id="refund-window" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  4. Chính sách hoàn tiền trong{" "}
                  <span className="tnum">{info.refund_request_window_days}</span> ngày
                </h2>
                <p>
                  Chủ cửa hàng có quyền gửi yêu cầu hoàn tiền trong vòng{" "}
                  <strong className="font-semibold text-[#111C16] tnum">
                    {info.refund_request_window_days} ngày
                  </strong>{" "}
                  kể từ thời điểm giao dịch thanh toán thành công được ghi nhận cho Gói tháng hoặc
                  Gói năm nếu dịch vụ không đáp ứng nhu cầu sử dụng của cửa hàng hoặc phát sinh sự
                  cố kỹ thuật không thể khắc phục.
                </p>
              </section>

              <section id="refund-process" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  5. Quy trình gửi yêu cầu hoàn tiền
                </h2>
                <ol className="list-decimal pl-5 space-y-1.5">
                  <li>
                    Đăng nhập và vào{" "}
                    <strong className="font-semibold text-[#111C16]">
                      Cài đặt → Gói dịch vụ → Lịch sử thanh toán
                    </strong>
                    .
                  </li>
                  <li>
                    Chọn giao dịch hợp lệ trong vòng{" "}
                    <span className="tnum">{info.refund_request_window_days}</span> ngày và bấm{" "}
                    <strong className="font-semibold text-[#111C16]">Yêu cầu hoàn tiền</strong>.
                  </li>
                  <li>
                    Điền lý do hoàn tiền cùng thông tin ngân hàng nhận lại (Tên ngân hàng, Số tài
                    khoản và Tên chủ tài khoản chính xác).
                  </li>
                  <li>
                    Đội ngũ hỗ trợ đối soát giao dịch gốc, cập nhật trạng thái xử lý và chuyển khoản
                    hoàn tiền trực tiếp về tài khoản ngân hàng bạn đã đăng ký; gói trả phí gắn với
                    giao dịch đó sẽ được thu hồi khi hoàn tiền hoàn tất.
                  </li>
                </ol>
              </section>

              <section id="refund-exceptions" className="scroll-mt-20 space-y-2">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  6. Các trường hợp không đủ điều kiện hoàn tiền &amp; hỗ trợ đối soát sai số tiền/thiếu nội dung
                </h2>
                <ul className="list-disc pl-5 space-y-1.5">
                  <li>
                    Các yêu cầu gửi sau thời hạn{" "}
                    <span className="tnum">{info.refund_request_window_days}</span> ngày kể từ thời
                    điểm thanh toán thành công, giao dịch chưa từng ghi có vào tài khoản nhận thanh
                    toán, hoặc tài khoản có dấu hiệu lạm dụng chính sách hoàn tiền lặp lại nhiều
                    lần sẽ không đủ điều kiện hoàn tiền.
                  </li>
                  <li>
                    <strong className="font-semibold text-[#111C16]">
                      Chuyển khoản sai số tiền, thiếu nội dung hoặc quá hạn{" "}
                      <span className="tnum">{info.payment_order_ttl_minutes}</span> phút:
                    </strong>{" "}
                    Nếu hệ thống chưa tự kích hoạt do thiếu nội dung{" "}
                    <span className="font-mono text-xs">RP ...</span>, chuyển nhầm số tiền hoặc
                    chuyển sau khi đơn VietQR hết hạn, vui lòng lưu lại biên lai giao dịch và
                    gửi phiếu hỗ trợ tại{" "}
                    <strong className="font-semibold text-[#111C16]">
                      Cài đặt → Trợ giúp
                    </strong>{" "}
                    hoặc email{" "}
                    <a
                      href={`mailto:${info.support_email}`}
                      className="font-semibold text-[#0F7B4F] hover:underline"
                    >
                      {info.support_email}
                    </a>{" "}
                    để được đối soát kích hoạt gói hoặc hoàn trả phần tiền chênh lệch.
                  </li>
                </ul>
              </section>
            </>
          )}
        </article>

        {/* Legal Entity & Support Footer */}
        <footer className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 space-y-5">
          {hasLegalEntity && (
            <div className="pb-5 border-b border-[#E3E7E4] space-y-2">
              <h2 className="text-sm font-semibold text-[#111C16] inline-flex items-center gap-2">
                <Building2 className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Thông tin đơn vị vận hành</span>
              </h2>
              <div className="text-sm text-[#526058] space-y-1">
                {companyLegalName && (
                  <p>
                    <strong className="font-medium text-[#111C16]">Tên đơn vị:</strong>{" "}
                    {companyLegalName}
                  </p>
                )}
                {companyTaxCode && (
                  <p className="tnum">
                    <strong className="font-medium text-[#111C16]">Mã số thuế:</strong>{" "}
                    {companyTaxCode}
                  </p>
                )}
                {companyAddress && (
                  <p>
                    <strong className="font-medium text-[#111C16]">Địa chỉ:</strong>{" "}
                    {companyAddress}
                  </p>
                )}
              </div>
            </div>
          )}

          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="space-y-1.5">
              <p className="text-sm font-semibold text-[#111C16]">Kênh hỗ trợ &amp; Giải đáp pháp lý</p>
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-[#526058]">
                <a
                  href={`mailto:${info.support_email}`}
                  className="inline-flex items-center gap-2 font-medium text-[#0F7B4F] hover:underline"
                >
                  <Mail className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>{info.support_email}</span>
                </a>
                <span className="inline-flex items-center gap-2">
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
                    <span>Zalo OA</span>
                  </a>
                )}
              </div>
            </div>

            <Link
              to="/help"
              className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-semibold text-[#111C16] inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-colors shrink-0"
            >
              <RefreshCw className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>Xem Trung tâm trợ giúp</span>
              <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            </Link>
          </div>
        </footer>
      </main>

      <PublicFooter />
    </div>
  );
}

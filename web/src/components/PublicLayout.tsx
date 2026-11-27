import { ArrowRight, Mail, Menu, MessageCircle, Phone, ShoppingBag, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { fetchPublicSystemInfo, type PublicSystemInfoOut } from "../lib/api";
import { useOptionalAuth } from "../lib/auth";
import { SystemAnnouncementBanner } from "./SystemAnnouncementBanner";

export interface PublicHeaderProps {
  activePage: "landing" | "pricing" | "help" | "legal";
}

export function PublicHeader({ activePage }: PublicHeaderProps) {
  const auth = useOptionalAuth();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const isLoggedIn = Boolean(auth && !auth.loading && auth.user);
  const appTarget =
    auth?.user?.role?.toLowerCase() === "admin" ? "/admin" : "/app";
  const howItWorksHref = activePage === "landing" ? "#cach-hoat-dong" : "/#cach-hoat-dong";

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [location.pathname, location.hash]);

  useEffect(() => {
    if (!mobileMenuOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileMenuOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileMenuOpen]);

  return (
    <>
      <header className="sticky top-0 z-30 w-full max-w-full overflow-x-clip bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#E3E7E4]">
        <div className="max-w-[1200px] h-14 mx-auto px-3 sm:px-4 lg:px-6 flex items-center justify-between gap-2 sm:gap-4 min-w-0">
          <Link to="/" className="inline-flex items-center gap-2 sm:gap-2.5 min-h-[40px] shrink-0">
            <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
              <ShoppingBag className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            </span>
            <span className="text-[14px] sm:text-[15px] font-semibold tracking-[-0.01em] text-[#111C16] whitespace-nowrap">
              RetailPilot AI
            </span>
          </Link>

          {/* Desktop Navigation (>= 640px) */}
          <nav aria-label="Liên kết công khai" className="hidden sm:flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            {activePage === "landing" ? (
              <a
                href={howItWorksHref}
                className="hidden md:inline-flex min-h-[36px] px-3 rounded-[8px] items-center text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] whitespace-nowrap transition-colors duration-150"
              >
                Cách hoạt động
              </a>
            ) : (
              <Link
                to="/"
                className="hidden md:inline-flex min-h-[36px] px-3 rounded-[8px] items-center text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] whitespace-nowrap transition-colors duration-150"
              >
                Giới thiệu
              </Link>
            )}

            <Link
              to="/pricing"
              aria-current={activePage === "pricing" ? "page" : undefined}
              className={`min-h-[36px] px-2.5 sm:px-3 rounded-[8px] inline-flex items-center text-sm whitespace-nowrap transition-colors duration-150 ${
                activePage === "pricing"
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] font-medium"
              }`}
            >
              Bảng giá
            </Link>

            <Link
              to="/help"
              aria-current={activePage === "help" ? "page" : undefined}
              className={`min-h-[36px] px-2.5 sm:px-3 rounded-[8px] inline-flex items-center text-sm whitespace-nowrap transition-colors duration-150 ${
                activePage === "help"
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] font-medium"
              }`}
            >
              Trợ giúp
            </Link>

            {isLoggedIn ? (
              <Link
                to={appTarget}
                className="inline-flex items-center justify-center gap-1.5 min-h-[38px] px-3.5 sm:px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-medium whitespace-nowrap transition-colors duration-150"
              >
                <span>Vào cửa hàng</span>
                <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="min-h-[36px] px-2.5 sm:px-3 rounded-[8px] inline-flex items-center text-sm font-medium text-[#111C16] hover:bg-[#F1F3F1] whitespace-nowrap transition-colors duration-150"
                >
                  Đăng nhập
                </Link>
                <Link
                  to="/register"
                  className="inline-flex items-center justify-center min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-medium whitespace-nowrap transition-colors duration-150"
                >
                  Dùng thử miễn phí 14 ngày
                </Link>
              </>
            )}
          </nav>

          {/* Compact Mobile Header Actions (< 640px): Primary CTA + Menu Toggle */}
          <div className="flex sm:hidden items-center gap-1.5 shrink-0">
            {isLoggedIn ? (
              <Link
                to={appTarget}
                className="inline-flex items-center justify-center gap-1 min-h-[36px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-[13px] font-medium whitespace-nowrap transition-colors duration-150"
              >
                <span>Vào cửa hàng</span>
                <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.6} aria-hidden="true" />
              </Link>
            ) : (
              <Link
                to="/register"
                className="inline-flex items-center justify-center min-h-[36px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-[13px] font-medium whitespace-nowrap transition-colors duration-150"
              >
                Dùng thử 14 ngày
              </Link>
            )}

            <button
              type="button"
              aria-expanded={mobileMenuOpen}
              aria-controls="public-mobile-nav"
              aria-label={mobileMenuOpen ? "Đóng menu điều hướng" : "Mở menu điều hướng"}
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              className="min-h-[36px] min-w-[36px] rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] inline-flex items-center justify-center transition-colors cursor-pointer"
            >
              {mobileMenuOpen ? (
                <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              ) : (
                <Menu className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              )}
            </button>
          </div>
        </div>

        {/* Collapsible Mobile Nav Drawer (< 640px) */}
        {mobileMenuOpen && (
          <nav
            id="public-mobile-nav"
            aria-label="Menu điều hướng di động"
            className="sm:hidden border-t border-[#E3E7E4] bg-[#FFFFFF] px-3 py-2.5 space-y-1"
          >
            {activePage === "landing" ? (
              <a
                href={howItWorksHref}
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[42px] px-3 rounded-[8px] flex items-center text-sm font-medium text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16]"
              >
                Cách hoạt động
              </a>
            ) : (
              <Link
                to="/"
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[42px] px-3 rounded-[8px] flex items-center text-sm font-medium text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16]"
              >
                Giới thiệu
              </Link>
            )}
            <Link
              to="/pricing"
              aria-current={activePage === "pricing" ? "page" : undefined}
              onClick={() => setMobileMenuOpen(false)}
              className={`min-h-[42px] px-3 rounded-[8px] flex items-center text-sm ${
                activePage === "pricing"
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] font-medium"
              }`}
            >
              Bảng giá
            </Link>
            <Link
              to="/help"
              aria-current={activePage === "help" ? "page" : undefined}
              onClick={() => setMobileMenuOpen(false)}
              className={`min-h-[42px] px-3 rounded-[8px] flex items-center text-sm ${
                activePage === "help"
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] font-medium"
              }`}
            >
              Trợ giúp
            </Link>
            {!isLoggedIn && (
              <Link
                to="/login"
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[42px] px-3 rounded-[8px] flex items-center text-sm font-semibold text-[#111C16] hover:bg-[#F6F7F6] border-t border-[#EEF1EF] mt-1 pt-1"
              >
                Đăng nhập
              </Link>
            )}
          </nav>
        )}
      </header>
      <SystemAnnouncementBanner />
    </>
  );
}

const DEFAULT_SUPPORT_EMAIL = "hotro@retailpilot.vn";
const DEFAULT_SUPPORT_HOURS = "Thứ 2 – Thứ 7 (8:00 – 18:00)";

function resolveSafeExternalUrl(raw: string | null | undefined): string | null {
  const trimmed = raw?.trim();
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

export function PublicFooter() {
  const [info, setInfo] = useState<PublicSystemInfoOut | null>(null);

  useEffect(() => {
    let active = true;
    fetchPublicSystemInfo()
      .then((data) => {
        if (active && data) {
          setInfo(data);
        }
      })
      .catch(() => {
        // Keep graceful defaults when public system info endpoint is unavailable.
      });
    return () => {
      active = false;
    };
  }, []);

  const supportEmail = info?.support_email?.trim() || DEFAULT_SUPPORT_EMAIL;
  const supportHours = info?.support_hours?.trim() || DEFAULT_SUPPORT_HOURS;
  const supportHotline = info?.support_hotline?.trim() || null;
  const hotlineDigits = supportHotline ? supportHotline.replace(/[^+\d]/g, "") : "";
  const hotlineHref = /\d/.test(hotlineDigits) ? `tel:${hotlineDigits}` : null;
  const supportZaloUrl = resolveSafeExternalUrl(info?.support_zalo_url);
  const companyLegalName = info?.company_legal_name?.trim() || null;
  const companyTaxCode = info?.company_tax_code?.trim() || null;
  const companyAddress = info?.company_address?.trim() || null;
  const hasCompanyInfo = Boolean(companyLegalName || companyTaxCode || companyAddress);

  return (
    <footer className="bg-[#FFFFFF] border-t border-[#E3E7E4]">
      <div className="max-w-[1200px] mx-auto px-4 lg:px-6 py-10 space-y-8">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-8">
          <div className="md:col-span-5 space-y-2.5">
            <div className="inline-flex items-center gap-2.5">
              <span className="w-7 h-7 rounded-[7px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center">
                <ShoppingBag className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
              </span>
              <span className="text-[15px] font-semibold tracking-[-0.01em] text-[#111C16]">
                RetailPilot AI
              </span>
            </div>
            <p className="text-sm text-[#526058] leading-relaxed max-w-[360px]">
              Trợ lý dự báo bán hàng và hỗ trợ quyết định nhập hàng theo vốn cho tiệm tạp hóa, siêu
              thị mini — hỗ trợ KiotViet và tệp Excel / CSV.
            </p>
            {hasCompanyInfo && (
              <div className="pt-1 space-y-1 text-xs text-[#526058] leading-relaxed max-w-[360px]">
                {companyLegalName && (
                  <p className="font-medium text-[#111C16]">{companyLegalName}</p>
                )}
                {companyTaxCode && <p>Mã số thuế: {companyTaxCode}</p>}
                {companyAddress && <p>Địa chỉ: {companyAddress}</p>}
              </div>
            )}
          </div>

          <div className="md:col-span-3 space-y-2.5">
            <p className="text-[13px] font-semibold text-[#111C16]">Sản phẩm</p>
            <ul className="space-y-2 text-sm text-[#526058]">
              <li>
                <Link to="/" className="hover:text-[#0F7B4F] transition-colors">
                  Giới thiệu
                </Link>
              </li>
              <li>
                <Link to="/pricing" className="hover:text-[#0F7B4F] transition-colors">
                  Bảng giá
                </Link>
              </li>
              <li>
                <Link to="/login" className="hover:text-[#0F7B4F] transition-colors">
                  Đăng nhập
                </Link>
              </li>
              <li>
                <Link to="/register" className="hover:text-[#0F7B4F] transition-colors">
                  Dùng thử miễn phí 14 ngày
                </Link>
              </li>
            </ul>
          </div>

          <div className="md:col-span-4 space-y-2.5">
            <p className="text-[13px] font-semibold text-[#111C16]">Hỗ trợ &amp; Pháp lý</p>
            <ul className="space-y-2 text-sm text-[#526058]">
              <li>
                <a
                  href={`mailto:${supportEmail}`}
                  className="inline-flex items-center gap-2 hover:text-[#0F7B4F] transition-colors"
                >
                  <Mail className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.5} aria-hidden="true" />
                  <span>{supportEmail}</span>
                </a>
              </li>
              {supportHotline && (
                <li>
                  {hotlineHref ? (
                    <a
                      href={hotlineHref}
                      className="inline-flex items-center gap-2 hover:text-[#0F7B4F] transition-colors tnum"
                    >
                      <Phone className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.5} aria-hidden="true" />
                      <span>{supportHotline}</span>
                    </a>
                  ) : (
                    <span className="inline-flex items-center gap-2 tnum">
                      <Phone className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.5} aria-hidden="true" />
                      <span>{supportHotline}</span>
                    </span>
                  )}
                </li>
              )}
              {supportZaloUrl && (
                <li>
                  <a
                    href={supportZaloUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 hover:text-[#0F7B4F] transition-colors"
                  >
                    <MessageCircle
                      className="w-4 h-4 text-[#526058] shrink-0"
                      strokeWidth={1.5}
                      aria-hidden="true"
                    />
                    <span>Hỗ trợ qua Zalo</span>
                  </a>
                </li>
              )}
              <li className="text-xs text-[#526058]">
                Hỗ trợ kỹ thuật: {supportHours}
              </li>
              <li className="flex flex-wrap items-center gap-x-4 gap-y-1.5 pt-1">
                <Link to="/help" className="hover:text-[#0F7B4F] hover:underline transition-colors">
                  Trung tâm trợ giúp
                </Link>
                <Link to="/terms" className="hover:text-[#0F7B4F] hover:underline transition-colors">
                  Điều khoản sử dụng
                </Link>
                <Link to="/privacy" className="hover:text-[#0F7B4F] hover:underline transition-colors">
                  Chính sách bảo mật
                </Link>
                <Link
                  to="/refund-policy"
                  className="hover:text-[#0F7B4F] hover:underline transition-colors"
                >
                  Chính sách hoàn tiền
                </Link>
              </li>
            </ul>
          </div>
        </div>

        <div className="pt-6 border-t border-[#E3E7E4] flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-[#526058]">
          <p>
            © {new Date().getFullYear()} RetailPilot AI. Hỗ trợ ra quyết định nhập hàng cho cửa
            hàng bán lẻ.
          </p>
          <p>Không yêu cầu thẻ thanh toán khi dùng thử 14 ngày.</p>
        </div>
      </div>
    </footer>
  );
}

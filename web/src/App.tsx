import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthProvider, useAuth } from "./lib/auth";
import { CopilotProvider } from "./lib/copilot";
import { NotificationProvider } from "./lib/notifications";
import { WorkspaceProvider } from "./lib/workspace";
import { AccountPage } from "./pages/AccountPage";
import { AdminPage } from "./pages/AdminPage";
import { AuthPage } from "./pages/AuthPage";
import { CheckoutPage } from "./pages/CheckoutPage";
import { ConnectKiotVietPage } from "./pages/ConnectKiotVietPage";
import { CopilotPage } from "./pages/CopilotPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { HelpCenterPage } from "./pages/HelpCenterPage";
import { HomePage } from "./pages/HomePage";
import { InventoryPage } from "./pages/InventoryPage";
import { LandingPage } from "./pages/LandingPage";
import { LegalPage } from "./pages/LegalPage";
import { OrdersPage } from "./pages/OrdersPage";
import { PaymentResultPage } from "./pages/PaymentResultPage";
import { PricingPage } from "./pages/PricingPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { VerifyEmailPage } from "./pages/VerifyEmailPage";

export function createAppQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}

const defaultQueryClient = createAppQueryClient();

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-[#F6F7F6] flex items-center justify-center p-6">
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] px-5 py-4 text-sm font-medium text-[#526058] inline-flex items-center gap-2.5">
          <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F] shrink-0" strokeWidth={1.8} aria-hidden="true" />
          <span>Đang tải dữ liệu cửa hàng...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if ((user.role || "owner").toLowerCase() === "admin") {
    return <Navigate to="/admin" replace />;
  }

  if (user.email_verified === false) {
    return <Navigate to="/verify-email" replace />;
  }

  return <>{children}</>;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-[#F6F7F6] flex items-center justify-center p-6">
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] px-5 py-4 text-sm font-medium text-[#526058] inline-flex items-center gap-2.5">
          <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F] shrink-0" strokeWidth={1.8} aria-hidden="true" />
          <span>Đang tải...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/" replace />;
  }

  if ((user.role || "owner").toLowerCase() !== "admin") {
    return <Navigate to="/app" replace />;
  }

  return <>{children}</>;
}

function LegacyRedirect({ to, defaultSearch = "" }: { to: string; defaultSearch?: string }) {
  const location = useLocation();
  const search = location.search || defaultSearch;
  return <Navigate to={`${to}${search}${location.hash || ""}`} replace />;
}

function PublicDemoEntry() {
  const { user, loading, isPublicSandbox, enterPublicDemo } = useAuth();
  const navigate = useNavigate();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (loading) {
      return;
    }
    if (user && !isPublicSandbox) {
      navigate((user.role || "").toLowerCase() === "admin" ? "/admin" : "/app", { replace: true });
      return;
    }
    if (user && isPublicSandbox) {
      navigate("/app", { replace: true });
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        await enterPublicDemo();
        if (!cancelled) {
          navigate("/app", { replace: true });
        }
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : "Chưa thể mở cửa hàng mẫu lúc này. Vui lòng thử lại."
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user, loading, isPublicSandbox, enterPublicDemo, navigate]);

  if (errorMsg) {
    return (
      <div className="min-h-screen bg-[#F6F7F6] flex items-center justify-center p-6">
        <div className="max-w-[420px] w-full bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 text-center space-y-4">
          <p className="text-sm font-semibold text-[#111C16]">Chưa mở được cửa hàng mẫu</p>
          <p className="text-xs text-[#526058] leading-relaxed">{errorMsg}</p>
          <div className="flex items-center justify-center gap-2">
            <Link
              to="/"
              className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] text-xs font-semibold text-[#111C16] inline-flex items-center"
            >
              Về trang chủ
            </Link>
            <Link
              to="/register"
              className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] text-[#FFFFFF] text-xs font-semibold inline-flex items-center"
            >
              Dùng thử 14 ngày
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F6F7F6] flex items-center justify-center p-6">
      <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] px-5 py-4 text-sm font-medium text-[#526058] inline-flex items-center gap-2.5">
        <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F] shrink-0" strokeWidth={1.8} aria-hidden="true" />
        <span>Đang mở cửa hàng mẫu (7,5 tháng dữ liệu thực tế)...</span>
      </div>
    </div>
  );
}

export function AppRoutes() {
  return (
    <NotificationProvider>
      <CopilotProvider>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/demo" element={<PublicDemoEntry />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/login" element={<AuthPage mode="login" />} />
          <Route path="/register" element={<AuthPage mode="register" />} />
          <Route path="/verify-email" element={<VerifyEmailPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route
            path="/admin"
            element={
              <RequireAdmin>
                <AdminPage />
              </RequireAdmin>
            }
          />

          <Route
            path="/app/connect"
            element={
              <RequireAuth>
                <ConnectKiotVietPage />
              </RequireAuth>
            }
          />

          <Route
            path="/app"
            element={
              <RequireAuth>
                <AppShell />
              </RequireAuth>
            }
          >
            {/* Canonical simplified IA routes */}
            <Route index element={<HomePage />} />
            <Route path="orders" element={<OrdersPage />} />
            <Route path="products" element={<InventoryPage />} />
            <Route path="assistant" element={<CopilotPage />} />
            <Route path="settings" element={<AccountPage />} />
            <Route path="checkout" element={<CheckoutPage />} />
            <Route path="payment/result" element={<PaymentResultPage />} />

            {/* Backward-compatible legacy redirects preserving query strings */}
            <Route path="inventory" element={<LegacyRedirect to="/app/products" />} />
            <Route path="forecast" element={<LegacyRedirect to="/app" />} />
            <Route path="copilot" element={<LegacyRedirect to="/app/assistant" />} />
            <Route path="account" element={<LegacyRedirect to="/app/settings" />} />
            <Route
              path="account/data"
              element={<LegacyRedirect to="/app/settings" defaultSearch="?section=kiotviet" />}
            />
          </Route>

          <Route path="/help" element={<HelpCenterPage />} />
          <Route path="/terms" element={<LegalPage kind="terms" />} />
          <Route path="/privacy" element={<LegalPage kind="privacy" />} />
          <Route path="/refund-policy" element={<LegalPage kind="refund" />} />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </CopilotProvider>
    </NotificationProvider>
  );
}

export function App({ queryClient = defaultQueryClient }: { queryClient?: QueryClient }) {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <WorkspaceProvider>
            <AppRoutes />
          </WorkspaceProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;

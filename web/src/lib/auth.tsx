import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  ApiError,
  apiRequest,
  clearAccessToken,
  setAccessToken,
  type AuthMeResponse,
  type AuthResponse,
  type LoginRequest,
  type LogoutResponse,
  type RegisterRequest,
  type StoreOut,
  type SubscriptionOut,
  type UserOut,
} from "./api";
import { clearPreferredPlan } from "./planIntent";

export interface AuthContextValue {
  user: UserOut | null;
  store: StoreOut | null;
  subscription: SubscriptionOut | null;
  loading: boolean;
  isExpired: boolean;
  isPendingActivation: boolean;
  isPublicSandbox: boolean;
  login: (payload: LoginRequest) => Promise<AuthResponse>;
  register: (payload: RegisterRequest) => Promise<AuthResponse>;
  enterPublicDemo: () => Promise<AuthResponse>;
  logout: () => Promise<void>;
  refreshMe: () => Promise<AuthMeResponse | null>;
  updateUser: (nextUser: UserOut) => void;
  applyAuthResponse: (data: AuthMeResponse & { access_token?: string | null }) => void;
  setSessionTokenAndRefresh: (token: string | null) => Promise<AuthMeResponse | null>;
  clearLocalSession: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<UserOut | null>(null);
  const [store, setStore] = useState<StoreOut | null>(null);
  const [subscription, setSubscription] = useState<SubscriptionOut | null>(null);
  const [loading, setLoading] = useState(true);

  const requestGenRef = useRef(0);
  const mountAbortRef = useRef<AbortController | null>(null);

  const applySession = useCallback((data: AuthMeResponse) => {
    setUser(data.user);
    setStore(data.store);
    setSubscription(data.subscription);
  }, []);

  const clearSessionState = useCallback(() => {
    clearAccessToken();
    clearPreferredPlan();
    setUser(null);
    setStore(null);
    setSubscription(null);
  }, []);

  const refreshMe = useCallback(async (): Promise<AuthMeResponse | null> => {
    mountAbortRef.current?.abort();
    const gen = ++requestGenRef.current;
    try {
      const data = await apiRequest<AuthMeResponse>("/api/v1/auth/me", {
        method: "GET",
      });
      if (gen !== requestGenRef.current) {
        return null;
      }
      applySession(data);
      setLoading(false);
      return data;
    } catch (err) {
      if (gen !== requestGenRef.current) {
        return null;
      }
      if (err instanceof ApiError && err.status === 401) {
        clearSessionState();
        queryClient.clear();
      }
      setLoading(false);
      return null;
    }
  }, [applySession, clearSessionState, queryClient]);

  useEffect(() => {
    const controller = new AbortController();
    mountAbortRef.current = controller;
    const gen = ++requestGenRef.current;
    setLoading(true);

    void (async () => {
      try {
        const data = await apiRequest<AuthMeResponse>("/api/v1/auth/me", {
          method: "GET",
          signal: controller.signal,
        });
        if (gen !== requestGenRef.current) {
          return;
        }
        applySession(data);
      } catch (err) {
        if (gen !== requestGenRef.current) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          clearSessionState();
          queryClient.clear();
        }
      } finally {
        if (gen === requestGenRef.current) {
          setLoading(false);
        }
      }
    })();

    return () => {
      requestGenRef.current += 1;
      controller.abort();
      if (mountAbortRef.current === controller) {
        mountAbortRef.current = null;
      }
    };
  }, [applySession, clearSessionState, queryClient]);

  const login = useCallback(
    async (payload: LoginRequest): Promise<AuthResponse> => {
      mountAbortRef.current?.abort();
      const gen = ++requestGenRef.current;
      try {
        const data = await apiRequest<AuthResponse>("/api/v1/auth/login", {
          method: "POST",
          json: payload,
        });
        if (gen === requestGenRef.current) {
          setAccessToken(data.access_token);
          queryClient.clear();
          applySession(data);
          setLoading(false);
        }
        return data;
      } catch (err) {
        if (gen === requestGenRef.current) {
          setLoading(false);
        }
        throw err;
      }
    },
    [applySession, queryClient]
  );

  const register = useCallback(
    async (payload: RegisterRequest): Promise<AuthResponse> => {
      mountAbortRef.current?.abort();
      const gen = ++requestGenRef.current;
      try {
        const data = await apiRequest<AuthResponse>("/api/v1/auth/register", {
          method: "POST",
          json: payload,
        });
        if (gen === requestGenRef.current) {
          setAccessToken(data.access_token);
          queryClient.clear();
          applySession(data);
          setLoading(false);
        }
        return data;
      } catch (err) {
        if (gen === requestGenRef.current) {
          setLoading(false);
        }
        throw err;
      }
    },
    [applySession, queryClient]
  );

  const enterPublicDemo = useCallback(async (): Promise<AuthResponse> => {
    mountAbortRef.current?.abort();
    const gen = ++requestGenRef.current;
    try {
      const data = await apiRequest<AuthResponse>("/api/v1/auth/public-demo", {
        method: "POST",
      });
      if (gen === requestGenRef.current) {
        setAccessToken(data.access_token);
        queryClient.clear();
        applySession(data);
        setLoading(false);
      }
      return data;
    } catch (err) {
      if (gen === requestGenRef.current) {
        setLoading(false);
      }
      throw err;
    }
  }, [applySession, queryClient]);

  const logout = useCallback(async (): Promise<void> => {
    mountAbortRef.current?.abort();
    const gen = ++requestGenRef.current;
    try {
      await apiRequest<LogoutResponse>("/api/v1/auth/logout", {
        method: "POST",
      });
    } catch {
      // Always clear local session and query cache even if network call fails.
    } finally {
      if (gen === requestGenRef.current) {
        clearSessionState();
        queryClient.clear();
        setLoading(false);
      }
    }
  }, [clearSessionState, queryClient]);

  const updateUser = useCallback((nextUser: UserOut) => {
    setUser(nextUser);
  }, []);

  const applyAuthResponse = useCallback(
    (data: AuthMeResponse & { access_token?: string | null }) => {
      mountAbortRef.current?.abort();
      requestGenRef.current += 1;
      if (data.access_token) {
        setAccessToken(data.access_token);
      }
      applySession(data);
      setLoading(false);
    },
    [applySession]
  );

  const setSessionTokenAndRefresh = useCallback(
    async (token: string | null): Promise<AuthMeResponse | null> => {
      if (token) {
        setAccessToken(token);
      }
      return refreshMe();
    },
    [refreshMe]
  );

  const clearLocalSession = useCallback(() => {
    mountAbortRef.current?.abort();
    requestGenRef.current += 1;
    clearSessionState();
    queryClient.clear();
    setLoading(false);
  }, [clearSessionState, queryClient]);

  const isPublicSandbox = useMemo(
    () => (user?.role || "").trim().toLowerCase() === "demo_guest",
    [user?.role]
  );

  const isPendingActivation = useMemo(
    () => Boolean(subscription && subscription.status === "pending_activation"),
    [subscription]
  );

  const isExpired = useMemo(() => {
    if (isPublicSandbox) {
      return false;
    }
    return Boolean(
      subscription &&
        subscription.status !== "trialing" &&
        subscription.status !== "active" &&
        subscription.status !== "pending_activation"
    );
  }, [subscription, isPublicSandbox]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      store,
      subscription,
      loading,
      isExpired,
      isPendingActivation,
      isPublicSandbox,
      login,
      register,
      enterPublicDemo,
      logout,
      refreshMe,
      updateUser,
      applyAuthResponse,
      setSessionTokenAndRefresh,
      clearLocalSession,
    }),
    [
      user,
      store,
      subscription,
      loading,
      isExpired,
      isPendingActivation,
      isPublicSandbox,
      login,
      register,
      enterPublicDemo,
      logout,
      refreshMe,
      updateUser,
      applyAuthResponse,
      setSessionTokenAndRefresh,
      clearLocalSession,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}

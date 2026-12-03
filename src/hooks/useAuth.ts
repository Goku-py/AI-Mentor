import { useState, useEffect, useCallback } from "react";
import type { User, AuthForm, AuthTab } from "../types";
import {
  fetchCsrfToken,
  authFetch,
  tryRefreshToken as apiTryRefresh,
  fetchUser,
  hasRefreshSession,
  logout as apiLogout,
} from "../services/api";

// ponytail: mutex so concurrent 401s share one in-flight refresh call.
let _refreshPromise: Promise<string | null> | null = null;

export interface UseAuthReturn {
  user: User | null;
  accessToken: string | null;
  csrfToken: string;
  showAuthModal: boolean;
  authTab: AuthTab;
  authForm: AuthForm;
  authError: string;
  authLoading: boolean;
  setShowAuthModal: (v: boolean) => void;
  setAuthTab: (v: AuthTab) => void;
  setAuthForm: (v: AuthForm) => void;
  setAuthError: (err: string) => void;
  handleAuthSubmit: (e: React.FormEvent) => Promise<void>;
  handleLogout: () => Promise<void>;
  tryRefreshToken: () => Promise<string | null>;
  handleUnauthenticated: () => void;
}

export function useAuth(): UseAuthReturn {
  const [user, setUser] = useState<User | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [csrfToken, setCsrfToken] = useState<string>("");
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [authTab, setAuthTab] = useState<AuthTab>("login");
  const [authForm, setAuthForm] = useState<AuthForm>({ email: "", password: "" });
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetchCsrfToken(controller.signal).then(setCsrfToken).catch(() => {});
    return () => controller.abort();
  }, []);

  const tryRefreshToken = useCallback(async (): Promise<string | null> => {
    if (_refreshPromise) return _refreshPromise;
    _refreshPromise = apiTryRefresh()
      .then((token) => {
        if (token) setAccessToken(token);
        _refreshPromise = null;
        return token;
      })
      .catch(() => {
        _refreshPromise = null;
        return null;
      });
    return _refreshPromise;
  }, []);

  // Session restore goes through the same mutex as 401 retries: StrictMode
  // runs this effect twice, and two concurrent refreshes would rotate the
  // cookie twice and make the second call race a revoked token.
  useEffect(() => {
    // Anonymous visitors have no refresh cookie; skip the request entirely
    // instead of burning the refresh rate limit on a guaranteed 401.
    if (!hasRefreshSession()) return;
    let cancelled = false;
    tryRefreshToken()
      .then(async (token) => {
        if (!token || cancelled) return;
        const u = await fetchUser(token);
        if (!cancelled && u) setUser(u);
      })
      .catch(() => { /* No valid session */ });
    return () => { cancelled = true; };
  }, [tryRefreshToken]);

  const handleUnauthenticated = useCallback(() => {
    setUser(null);
    setAccessToken(null);
  }, []);

  const handleAuthSubmit = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      setAuthError("");

      if (!authForm.email || !authForm.password) {
        setAuthError("Please fill in all fields.");
        return;
      }
      if (authForm.email.length > 254) {
        setAuthError("Email must be at most 254 characters.");
        return;
      }
      if (!/^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/.test(authForm.email)) {
        setAuthError("Email address is not valid.");
        return;
      }
      // Strength rules are a registration policy only. Enforcing them on login
      // locks out legacy and OAuth accounts (password_hash = None) and turns
      // the differing messages into a credential oracle.
      if (authTab === "register") {
        if (authForm.password.length < 8) {
          setAuthError("Password must be at least 8 characters.");
          return;
        }
        if (authForm.password.length > 128) {
          setAuthError("Password must be at most 128 characters.");
          return;
        }
        const hasDigit = /\d/.test(authForm.password);
        const hasSpecial = /[^a-zA-Z0-9]/.test(authForm.password);
        if (!hasDigit && !hasSpecial) {
          setAuthError("Password must contain at least one digit or special character.");
          return;
        }
      }

      setAuthLoading(true);
      try {
        const path = authTab === "login" ? "/api/v1/auth/login" : "/api/v1/auth/register";
        // CSRF tokens expire after an hour. Refresh one per submit so a tab
        // left open past the window does not fail with a confusing 400.
        const freshToken = await fetchCsrfToken();
        if (freshToken) setCsrfToken(freshToken);
        const result = await authFetch(path, authForm, freshToken || csrfToken);
        if (!result.ok) {
          setAuthError((result.data?.error as string) || "Something went wrong. Please try again.");
          return;
        }
        const resultData = result.data as { user: User; access_token: string };
        setUser(resultData.user);
        setAccessToken(resultData.access_token);
        setShowAuthModal(false);
        setAuthForm({ email: "", password: "" });
      } catch {
        setAuthError("Could not reach the server. Check your connection and try again.");
      } finally {
        setAuthLoading(false);
      }
    },
    [authForm, authTab, csrfToken],
  );

  const handleLogout = useCallback(async () => {
    await apiLogout(accessToken);
    setUser(null);
    setAccessToken(null);
  }, [accessToken]);

  return {
    user,
    accessToken,
    csrfToken,
    showAuthModal,
    authTab,
    authForm,
    authError,
    authLoading,
    setShowAuthModal,
    setAuthTab,
    setAuthForm,
    setAuthError,
    handleAuthSubmit,
    handleLogout,
    tryRefreshToken,
    handleUnauthenticated,
  };
}

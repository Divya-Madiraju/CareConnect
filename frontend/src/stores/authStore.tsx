import React, { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { TokenPair, UserProfile } from "../types/auth";
import { apiRequest } from "../services/apiClient";

interface AuthContextValue {
  accessToken: string | null;
  profile: UserProfile | null;
  isAuthenticated: boolean;
  login: (organizationId: string, email: string, password: string, mfaCode?: string) => Promise<void>;
  logout: () => void;
  setSessionDirect: (token: string, profile: UserProfile) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const TOKEN_STORAGE_KEY = "careconnect_access_token";
const REFRESH_STORAGE_KEY = "careconnect_refresh_token";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [accessToken, setAccessToken] = useState<string | null>(() =>
    typeof window !== "undefined" ? window.sessionStorage.getItem(TOKEN_STORAGE_KEY) : null
  );
  const [profile, setProfile] = useState<UserProfile | null>(null);

  const login = useCallback(
    async (organizationId: string, email: string, password: string, mfaCode?: string) => {
      const tokens = await apiRequest<TokenPair>("/auth/login", {
        method: "POST",
        body: JSON.stringify({
          organization_id: organizationId,
          email,
          password,
          ...(mfaCode ? { mfa_code: mfaCode } : {}),
        }),
      });
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, tokens.access_token);
      window.sessionStorage.setItem(REFRESH_STORAGE_KEY, tokens.refresh_token);
      setAccessToken(tokens.access_token);

      const me = await apiRequest<UserProfile>("/auth/me", { token: tokens.access_token });
      setProfile(me);
    },
    []
  );

  const logout = useCallback(() => {
    const refreshToken = window.sessionStorage.getItem(REFRESH_STORAGE_KEY);
    if (refreshToken && accessToken) {
      void apiRequest("/auth/logout", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ refresh_token: refreshToken }),
      }).catch(() => undefined);
    }
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    window.sessionStorage.removeItem(REFRESH_STORAGE_KEY);
    setAccessToken(null);
    setProfile(null);
  }, [accessToken]);

  const setSessionDirect = useCallback((token: string, userProfile: UserProfile) => {
    setAccessToken(token);
    setProfile(userProfile);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      accessToken,
      profile,
      isAuthenticated: Boolean(accessToken && profile),
      login,
      logout,
      setSessionDirect,
    }),
    [accessToken, profile, login, logout, setSessionDirect]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}

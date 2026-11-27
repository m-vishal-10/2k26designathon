import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, getToken, setToken } from "@/services/api";
import type { Reviewer } from "@/types";

interface AuthState {
  reviewer: Reviewer | null;
  loading: boolean;
  login: (token: string) => Promise<void>;
  logout: () => void;
  canDecide: boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [reviewer, setReviewer] = useState<Reviewer | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!getToken()) {
      setLoading(false);
      return;
    }
    api
      .me()
      .then(setReviewer)
      .catch(() => setToken(null))
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (token: string) => {
    setToken(token.trim());
    try {
      setReviewer(await api.me());
    } catch (e) {
      setToken(null);
      throw e;
    }
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setReviewer(null);
  }, []);

  const value = useMemo(
    () => ({ reviewer, loading, login, logout, canDecide: reviewer?.role === "reviewer" || reviewer?.role === "senior_reviewer" }),
    [reviewer, loading, login, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

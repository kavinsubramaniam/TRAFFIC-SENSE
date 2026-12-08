import { createContext, useContext, useEffect, useMemo, useState } from "react";

import { parseToken } from "../lib/jwt";
import type { AuthUser } from "../types";

type AuthContextValue = {
  user: AuthUser | null;
  signIn: (token: string) => void;
  signOut: () => void;
};

const STORAGE_KEY = "traffic_sense_auth";

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);

  useEffect(() => {
    const storedToken = localStorage.getItem(STORAGE_KEY);
    if (!storedToken) {
      return;
    }

    const parsedUser = parseToken(storedToken);
    if (!parsedUser) {
      localStorage.removeItem(STORAGE_KEY);
      return;
    }

    setUser(parsedUser);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      signIn: (token: string) => {
        const parsedUser = parseToken(token);
        if (!parsedUser) {
          throw new Error("Invalid token returned from server");
        }
        localStorage.setItem(STORAGE_KEY, token);
        setUser(parsedUser);
      },
      signOut: () => {
        localStorage.removeItem(STORAGE_KEY);
        setUser(null);
      }
    }),
    [user]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}

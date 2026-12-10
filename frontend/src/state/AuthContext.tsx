/**
 * MODULE: AuthContext.tsx
 *
 * Purpose:
 *     Authentication state shared by every page (React context).
 *
 * Responsibilities:
 *     - Restore the session on load and hold the signed-in user (AuthProvider).
 *     - Give components the user, the loading flag, signIn and signOut
 *       (useAuth).
 */

import { createContext, useContext, useEffect, useMemo, useState } from "react";

import { fetchProfile, logout } from "../lib/api";
import type { AuthUser } from "../types";

/**
 * Purpose:
 *     What useAuth() returns.
 *
 * Attributes:
 *     user:
 *         The signed-in user, or null.
 *     isLoading:
 *         True until the session check finishes.
 *     signIn:
 *         Store the user returned by a login call.
 *     signOut:
 *         Clear the user and the server cookie.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Rebuilt by AuthProvider (useMemo) whenever the user or loading flag
 *     changes, and read by every component that calls useAuth().
 */
type AuthContextValue = {
  user: AuthUser | null;
  isLoading: boolean;
  signIn: (user: AuthUser) => void;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

/**
 * Purpose:
 *     Hold the signed-in user for the whole app.
 *
 * Inputs:
 *     children:
 *         The app.
 *
 * Process:
 *     1. Start with no user and isLoading true.
 *     2. On mount, ask the backend who the cookie belongs to (fetchProfile);
 *        store the user, or null on 401.
 *     3. Set isLoading false once the answer arrives.
 *     4. Provide user, isLoading, signIn and signOut (which clears the user
 *        first, then the cookie).
 *
 * Output:
 *     The context provider wrapping the children.
 *
 * Why:
 *     The JWT lives in an HTTP-only cookie that JavaScript cannot read, so the
 *     session is restored by asking the backend. isLoading keeps protected
 *     pages from redirecting to login before the session is known.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    fetchProfile()
      .then(setUser)
      .catch(() => setUser(null)) // 401: not signed in or session expired
      .finally(() => setIsLoading(false));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      signIn: (signedInUser: AuthUser) => setUser(signedInUser),
      signOut: async () => {
        setUser(null); // clear first so the login page doesn't bounce back
        await logout().catch(() => undefined);
      }
    }),
    [user, isLoading]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/**
 * Purpose:
 *     Read the auth state from any component under AuthProvider.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Read the context.
 *     2. Throw if there is none (the component is outside AuthProvider).
 *
 * Output:
 *     The AuthContextValue.
 *
 *     Errors:
 *         throws Error when used outside AuthProvider (a wiring mistake).
 */
export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}

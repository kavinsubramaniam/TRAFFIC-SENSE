/**
 * MODULE: ProtectedRoute.tsx
 *
 * Purpose:
 *     Route guard: redirects users who may not see a page.
 *
 * Responsibilities:
 *     - Wait for the session check, then show the page or redirect
 *       (ProtectedRoute).
 */

import { Navigate } from "react-router-dom";

import { useAuth } from "../state/AuthContext";
import type { UserRole } from "../types";

/**
 * Purpose:
 *     Props of ProtectedRoute.
 *
 * Attributes:
 *     allow:
 *         Roles allowed to see the page.
 *     children:
 *         The page.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Created by React from the JSX attributes on every render of the parent,
 *     and replaced on the next render.
 */
type ProtectedRouteProps = {
  allow: UserRole[];
  children: React.ReactNode;
};

/**
 * Purpose:
 *     Show the page only to signed-in users with an allowed role.
 *
 * Inputs:
 *     allow:
 *         Roles allowed to see the page.
 *     children:
 *         The page.
 *
 * Process:
 *     1. Render nothing while the session check is running.
 *     2. Redirect to /login if nobody is signed in.
 *     3. Redirect to the user's own home page if the role is not allowed.
 *     4. Otherwise render the page.
 *
 * Output:
 *     The page, a <Navigate> redirect, or null.
 *
 * Why:
 *     It only decides which pages to show; it is not security, since anyone can
 *     change browser code. Every API route checks the role again on the server
 *     (gateway + require_roles).
 */
export function ProtectedRoute({ allow, children }: ProtectedRouteProps) {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return null; // wait for the session check before redirecting
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (!allow.includes(user.role)) {
    return <Navigate to={user.role === "citizen" ? "/citizen" : "/staff"} replace />;
  }

  return <>{children}</>;
}

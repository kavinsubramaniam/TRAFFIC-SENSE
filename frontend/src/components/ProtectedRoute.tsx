import { Navigate } from "react-router-dom";

import { useAuth } from "../state/AuthContext";
import type { UserRole } from "../types";

type ProtectedRouteProps = {
  allow: UserRole[];
  children: React.ReactNode;
};

export function ProtectedRoute({ allow, children }: ProtectedRouteProps) {
  const { user } = useAuth();

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (!allow.includes(user.role)) {
    return <Navigate to={user.role === "citizen" ? "/citizen" : "/staff"} replace />;
  }

  return <>{children}</>;
}

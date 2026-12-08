import type { AuthUser, UserRole } from "../types";

type JwtPayload = {
  user_id?: string;
  login_id?: string;
  driving_license_number?: string;
  role?: UserRole;
  exp?: number;
};

export function parseToken(token: string): AuthUser | null {
  try {
    const [, payload] = token.split(".");
    const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as JwtPayload;
    const role = json.role;
    const userId = json.user_id;
    const loginId = json.login_id ?? json.driving_license_number;

    if (!role || !userId || !loginId) {
      return null;
    }

    return {
      role,
      userId,
      loginId,
      token
    };
  } catch {
    return null;
  }
}

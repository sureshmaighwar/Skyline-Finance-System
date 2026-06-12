import type { AppRole } from "./utils";

/** Admin is super-user: passes every role gate in the UI. */
export function roleCanAccess(userRole: AppRole, required: AppRole): boolean {
  if (userRole === "admin") return true;
  return userRole === required;
}

export function readSessionRole(): AppRole | null {
  try {
    const raw = sessionStorage.getItem("skyline_user");
    if (!raw) return null;
    const user = JSON.parse(raw) as { role?: string };
    const role = (user.role || "").toLowerCase();
    if (
      role === "receptionist" ||
      role === "accounting_team" ||
      role === "accounting_head" ||
      role === "ceo" ||
      role === "admin"
    ) {
      return role;
    }
    return null;
  } catch {
    return null;
  }
}

export function effectiveNavRole(pageRole: AppRole): AppRole {
  const sessionRole = readSessionRole();
  return sessionRole === "admin" ? "admin" : pageRole;
}

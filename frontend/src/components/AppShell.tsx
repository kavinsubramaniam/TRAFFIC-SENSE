import { NavLink } from "react-router-dom";

import { useAuth } from "../state/AuthContext";

type AppShellProps = {
  title: string;
  subtitle: string;
  children: React.ReactNode;
};

export function AppShell({ title, subtitle, children }: AppShellProps) {
  const { user, signOut } = useAuth();

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div>
          <div className="brand-badge">Traffic Sense</div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>

        <div className="sidebar-meta">
          <div className="meta-card">
            <span className="meta-label">Signed in as</span>
            <strong>{user?.role}</strong>
            <span className="meta-value">{user?.loginId}</span>
          </div>

          <nav className="nav-links">
            {user?.role === "citizen" ? (
              <NavLink to="/citizen">Citizen Dashboard</NavLink>
            ) : (
              <>
                <NavLink to="/staff">Staff Dashboard</NavLink>
                <NavLink to="/staff/vehicles">Vehicles</NavLink>
                <NavLink to="/staff/uploads">Video Uploads</NavLink>
              </>
            )}
            <NavLink to="/login" onClick={signOut}>
              Sign Out
            </NavLink>
          </nav>
        </div>
      </aside>

      <main className="content">{children}</main>
    </div>
  );
}

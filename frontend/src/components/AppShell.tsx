/**
 * MODULE: AppShell.tsx
 *
 * Purpose:
 *     Shared layout for every signed-in page.
 *
 * Responsibilities:
 *     - Show the sidebar: title, the user's role and ID, role-specific
 *       navigation and sign out (AppShell).
 *     - Show the page content next to it.
 */

import { NavLink } from "react-router-dom";

import { useAuth } from "../state/AuthContext";

/**
 * Purpose:
 *     Props of AppShell.
 *
 * Attributes:
 *     title:
 *         Heading shown in the sidebar.
 *     subtitle:
 *         Short description under the heading.
 *     children:
 *         The page content.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Created by React from the JSX attributes on every render of the parent,
 *     and replaced on the next render.
 */
type AppShellProps = {
  title: string;
  subtitle: string;
  children: React.ReactNode;
};

/**
 * Purpose:
 *     Page frame: sidebar plus the page content.
 *
 * Inputs:
 *     title:
 *         Heading shown in the sidebar.
 *     subtitle:
 *         Short description under the heading.
 *     children:
 *         The page content.
 *
 * Process:
 *     1. Read the user and signOut from AuthContext.
 *     2. Show the title, role and user ID.
 *     3. Show citizen links for citizens and staff links otherwise, plus Sign
 *        Out (which clears the user before going to /login).
 *     4. Render the children in the main area.
 *
 * Output:
 *     The layout element.
 */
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
            <span className="meta-value">{user?.userId}</span>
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
            {/* signOut clears the user first, so /login doesn't bounce back. */}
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

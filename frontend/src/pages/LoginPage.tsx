/**
 * MODULE: LoginPage.tsx
 *
 * Purpose:
 *     Login page for citizens and staff.
 *
 * Responsibilities:
 *     - Switch between the citizen and staff forms (LoginMode).
 *     - Sign in and redirect to the user's home page (LoginPage).
 */

import { FormEvent, useMemo, useState } from "react";
import { Navigate } from "react-router-dom";

import { citizenLogin, staffLogin } from "../lib/api";
import { useAuth } from "../state/AuthContext";

/**
 * Purpose:
 *     Which login form is shown.
 *
 * Attributes:
 *     "citizen" | "staff":
 *         The allowed values.
 *
 * Main operations:
 *     None: it is a type only.
 *
 * Lifecycle:
 *     Held in LoginPage's state; starts as "citizen" and changes when the user
 *     picks the other tab.
 */
type LoginMode = "citizen" | "staff";

/**
 * Purpose:
 *     Citizen login (licence number) and staff login (email + password).
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. If a user is already signed in (e.g. the session was restored),
 *        redirect to their home page.
 *     2. Show the form for the chosen mode.
 *     3. On submit, sign in (handleSubmit); the redirect then happens on the
 *        next render.
 *
 * Output:
 *     The page element, or a <Navigate> redirect.
 *
 * Why:
 *     The server sets the HTTP-only auth cookie; the page only keeps the
 *     returned ID and role in AuthContext.
 */
export default function LoginPage() {
  const { user, signIn } = useAuth();
  const [mode, setMode] = useState<LoginMode>("citizen");
  const [citizenDl, setCitizenDl] = useState("");
  const [staffEmail, setStaffEmail] = useState("");
  const [staffPassword, setStaffPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const redirectPath = useMemo(() => {
    if (!user) {
      return null;
    }
    return user.role === "citizen" ? "/citizen" : "/staff";
  }, [user]);

  // Already signed in (e.g. the session was restored): skip the form.
  if (redirectPath) {
    return <Navigate to={redirectPath} replace />;
  }

  /**
   * Purpose:
   *     Send the active form's credentials and sign in, or show the error.
   *
   * Inputs:
   *     event:
   *         The form's submit event.
   *
   * Process:
   *     1. Stop the browser's full-page form submit.
   *     2. Clear the error and disable the button.
   *     3. Call citizenLogin or staffLogin (inputs trimmed, password as typed).
   *     4. Store the user with signIn, or show the server's error message.
   *     5. Re-enable the button.
   *
   * Output:
   *     Nothing.
   */
  async function handleSubmit(event: FormEvent) {
    event.preventDefault(); // handle it here instead of a full page reload
    setError("");
    setIsSubmitting(true);

    try {
      const response =
        mode === "citizen"
          ? await citizenLogin(citizenDl.trim())
          : await staffLogin(staffEmail.trim(), staffPassword);

      signIn(response);
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : "Unable to sign in");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-hero">
        <div className="brand-badge">Traffic Sense</div>
        <h1>Enforcement, review, and citizen access in one cockpit.</h1>
        <p>
          Sign in with your driving license if you are a citizen, or use staff credentials
          if you review violations and manage challans.
        </p>
      </div>

      <form className="login-card" onSubmit={handleSubmit}>
        <div className="segmented-control">
          <button
            className={mode === "citizen" ? "active" : ""}
            onClick={() => setMode("citizen")}
            type="button"
          >
            Citizen
          </button>
          <button
            className={mode === "staff" ? "active" : ""}
            onClick={() => setMode("staff")}
            type="button"
          >
            Staff
          </button>
        </div>

        {mode === "citizen" ? (
          <>
            <div className="field">
              <label htmlFor="citizenDl">Driving License Number</label>
              <input
                id="citizenDl"
                value={citizenDl}
                onChange={(event) => setCitizenDl(event.target.value)}
                placeholder="Enter your DL number"
                required
              />
            </div>
          </>
        ) : (
          <>
            <div className="field">
              <label htmlFor="staffEmail">Email</label>
              <input
                id="staffEmail"
                type="email"
                value={staffEmail}
                onChange={(event) => setStaffEmail(event.target.value)}
                placeholder="staff@traffic-sense.local"
                required
              />
            </div>
            <div className="field">
              <label htmlFor="staffPassword">Password</label>
              <input
                id="staffPassword"
                type="password"
                value={staffPassword}
                onChange={(event) => setStaffPassword(event.target.value)}
                placeholder="Enter your password"
                required
              />
            </div>
          </>
        )}

        {error ? <div className="error-banner">{error}</div> : null}

        <button className="primary-button" disabled={isSubmitting} type="submit">
          {isSubmitting ? "Signing In..." : "Sign In"}
        </button>
      </form>
    </div>
  );
}

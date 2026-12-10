/**
 * MODULE: App.tsx
 *
 * Purpose:
 *     Top-level routes of the frontend. ProtectedRoute only decides which pages
 *     are shown; every API route also checks the role on the server, so hiding
 *     a
 *     page is never the protection.
 *
 * Responsibilities:
 *     - Send "/" to the right home page for the signed-in user (HomeRedirect).
 *     - Map each path to its page and the roles allowed to see it (App).
 */

import { Navigate, Route, Routes } from "react-router-dom";

import { ProtectedRoute } from "./components/ProtectedRoute";
import LoginPage from "./pages/LoginPage";
import CitizenDashboard from "./pages/CitizenDashboard";
import StaffDashboard from "./pages/StaffDashboard";
import StaffVehiclesPage from "./pages/StaffVehiclesPage";
import VideoUploadPage from "./pages/VideoUploadPage";
import { useAuth } from "./state/AuthContext";

/**
 * Purpose:
 *     Send "/" to the right home page for the signed-in user, or to login.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Read the user from AuthContext.
 *     2. Redirect to /login if nobody is signed in.
 *     3. Otherwise redirect citizens to /citizen and staff to /staff.
 *
 * Output:
 *     A <Navigate> element.
 */
function HomeRedirect() {
  const { user } = useAuth();

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={user.role === "citizen" ? "/citizen" : "/staff"} replace />;
}

/**
 * Purpose:
 *     The route table of the app.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Show "/" through HomeRedirect and /login without a guard.
 *     2. Wrap /citizen in ProtectedRoute for citizens only.
 *     3. Wrap the staff pages (/staff, /staff/uploads, /staff/vehicles) in
 *        ProtectedRoute for admin and validator.
 *     4. Send unknown paths back to "/".
 *
 * Output:
 *     The <Routes> element.
 */
export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/citizen"
        element={
          <ProtectedRoute allow={["citizen"]}>
            <CitizenDashboard />
          </ProtectedRoute>
        }
      />
      <Route
        path="/staff"
        element={
          <ProtectedRoute allow={["admin", "validator"]}>
            <StaffDashboard />
          </ProtectedRoute>
        }
      />
      <Route
        path="/staff/uploads"
        element={
          <ProtectedRoute allow={["admin", "validator"]}>
            <VideoUploadPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/staff/vehicles"
        element={
          <ProtectedRoute allow={["admin", "validator"]}>
            <StaffVehiclesPage />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

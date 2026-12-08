import { Navigate, Route, Routes } from "react-router-dom";

import { ProtectedRoute } from "./components/ProtectedRoute";
import LoginPage from "./pages/LoginPage";
import CitizenDashboard from "./pages/CitizenDashboard";
import StaffDashboard from "./pages/StaffDashboard";
import StaffVehiclesPage from "./pages/StaffVehiclesPage";
import VideoUploadPage from "./pages/VideoUploadPage";
import { useAuth } from "./state/AuthContext";

function HomeRedirect() {
  const { user } = useAuth();

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={user.role === "citizen" ? "/citizen" : "/staff"} replace />;
}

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

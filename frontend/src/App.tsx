import { Portfolio } from "@/features/demo/Portfolio";
import { lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";

import { Workforce } from "@/features/workforce/Workforce";
import { AppShell } from "@/components/layout/AppShell";
import { AdminRoute } from "@/routes/AdminRoute";
import { HomeRoute } from "@/routes/HomeRoute";
import { ProtectedRoute } from "@/routes/ProtectedRoute";
import { LoginPage } from "@/features/auth/LoginPage";
import { RegisterPage } from "@/features/auth/RegisterPage";
const AnalyticsPage = lazy(() =>
  import("@/features/analytics/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage })),
);
const DoctorsPage = lazy(() =>
  import("@/features/doctors/DoctorsPage").then((m) => ({ default: m.DoctorsPage })),
);
const LeavesPage = lazy(() =>
  import("@/features/leaves/LeavesPage").then((m) => ({ default: m.LeavesPage })),
);
const RosterPage = lazy(() =>
  import("@/features/roster/RosterPage").then((m) => ({ default: m.RosterPage })),
);

export function App() {
  return (
    <>
      <Routes>
        <Route
          path="/login"
          element={import.meta.env.VITE_DEMO_MODE === "true" ? <Portfolio /> : <LoginPage />}
        />
        <Route
          path="/register"
          element={
            import.meta.env.VITE_DEMO_MODE === "true" ? <Navigate to="/login" replace /> : <RegisterPage />
          }
        />
        <Route
          path="/accept-invitation"
          element={
            import.meta.env.VITE_DEMO_MODE === "true" ? <Navigate to="/login" replace /> : <RegisterPage />
          }
        />
        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route index element={<HomeRoute />} />
            <Route path="my-leave" element={<Workforce view="leave" />} />
            <Route path="swaps" element={<Workforce view="swaps" />} />
            <Route path="inbox" element={<Workforce view="inbox" />} />
            <Route path="roster" element={<RosterPage />} />
            <Route element={<AdminRoute />}>
              <Route path="doctors" element={<DoctorsPage />} />
              <Route path="leaves" element={<LeavesPage />} />
              <Route path="analytics" element={<AnalyticsPage />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <Toaster richColors theme="system" position="top-right" />
    </>
  );
}

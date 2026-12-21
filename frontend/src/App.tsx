import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";

import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Spinner } from "./components/ui";
import { LoginPage, SignupPage } from "./pages/AuthPages";
import { DashboardPage } from "./pages/DashboardPage";

const ProvidersPage = lazy(() => import("./pages/ProvidersPage"));
const ProviderDetailPage = lazy(() => import("./pages/ProviderDetailPage"));
const EnrollmentsPage = lazy(() => import("./pages/EnrollmentsPage"));
const EnrollmentDetailPage = lazy(() => import("./pages/EnrollmentDetailPage"));
const CallsPage = lazy(() => import("./pages/CallsPage"));
const CallDetailPage = lazy(() => import("./pages/CallDetailPage"));
const WorkflowsPage = lazy(() => import("./pages/WorkflowsPage"));
const ReviewsPage = lazy(() => import("./pages/ReviewsPage"));
const AuditPage = lazy(() => import("./pages/AuditPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner label="Signing in" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}

export function App() {
  return (
    <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route index element={<DashboardPage />} />
          <Route path="providers" element={<ProvidersPage />} />
          <Route path="providers/:id" element={<ProviderDetailPage />} />
          <Route path="enrollments" element={<EnrollmentsPage />} />
          <Route path="enrollments/:id" element={<EnrollmentDetailPage />} />
          <Route path="calls" element={<CallsPage />} />
          <Route path="calls/:id" element={<CallDetailPage />} />
          <Route path="workflows" element={<WorkflowsPage />} />
          <Route path="workflows/:name" element={<WorkflowsPage />} />
          <Route path="reviews" element={<ReviewsPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

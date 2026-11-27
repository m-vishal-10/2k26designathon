import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { AuthProvider, useAuth } from "@/hooks/useAuth";
import { AppLayout } from "@/layouts/AppLayout";
import Login from "@/pages/Login";

const Dashboard = lazy(() => import("@/pages/Dashboard"));
const NewVerification = lazy(() => import("@/pages/NewVerification"));
const Results = lazy(() => import("@/pages/Results"));
const ReviewQueue = lazy(() => import("@/pages/ReviewQueue"));
const Investigation = lazy(() => import("@/pages/Investigation"));
const FraudGraph = lazy(() => import("@/pages/FraudGraph"));
const Analytics = lazy(() => import("@/pages/Analytics"));
const SystemPage = lazy(() => import("@/pages/System"));

function Spinner() {
  return (
    <div className="grid min-h-[50vh] place-items-center text-fg-subtle">
      <Loader2 className="size-6 animate-spin" />
    </div>
  );
}

function RequireAuth() {
  const { reviewer, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!reviewer) return <Navigate to="/login" replace />;
  return <Outlet />;
}

export function AppRoutes() {
  return (
    <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<RequireAuth />}>
          <Route element={<AppLayout />}>
            <Route index element={<Dashboard />} />
            <Route path="verify" element={<NewVerification />} />
            <Route path="sessions/:id" element={<Results />} />
            <Route path="review" element={<ReviewQueue />} />
            <Route path="review/:id" element={<Investigation />} />
            <Route path="graph" element={<FraudGraph />} />
            <Route path="analytics" element={<Analytics />} />
            <Route path="system" element={<SystemPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}

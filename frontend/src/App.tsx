import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Loader2 } from "lucide-react";

import Index from "./pages/Index";
import Login from "./pages/Login";
import SalesPortal from "./pages/SalesPortal";
import NotFound from "./pages/NotFound";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { Button } from "@/components/ui/button";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
      staleTime: 5 * 60 * 1000, // 5 minutes – prevents re-fetching on every component mount
    },
  },
});

const AuthLoadingScreen = () => (
  <div className="min-h-screen flex flex-col items-center justify-center gap-3 bg-background text-foreground">
    <Loader2 className="w-8 h-8 animate-spin text-primary" />
    <p className="text-sm text-muted-foreground">Verifying session...</p>
  </div>
);

const AuthErrorScreen = ({ message, onRetry }: { message: string | null; onRetry: () => void }) => (
  <div className="min-h-screen flex flex-col items-center justify-center gap-4 p-6 bg-background text-foreground text-center">
    <p className="text-base font-medium">{message || "Unable to reach authentication service."}</p>
    <Button onClick={onRetry}>Retry</Button>
  </div>
);

const ProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { status, errorMessage, refreshSession } = useAuth();
  if (status === "initializing") return <AuthLoadingScreen />;
  if (status === "error") return <AuthErrorScreen message={errorMessage} onRetry={refreshSession} />;
  return status === "authenticated" ? <>{children}</> : <Navigate to="/login" replace />;
};

const SalesProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { status, user, errorMessage, refreshSession } = useAuth();
  if (status === "initializing") return <AuthLoadingScreen />;
  if (status === "error") return <AuthErrorScreen message={errorMessage} onRetry={refreshSession} />;
  if (status !== "authenticated" || !user) return <Navigate to="/login" replace />;
  const isSales = (user.roleCode || "").toLowerCase() === "sales";
  return isSales ? <>{children}</> : <Navigate to="/" replace />;
};

const PublicLoginRoute = () => {
  const { status } = useAuth();
  if (status === "initializing") return <AuthLoadingScreen />;
  if (status === "authenticated") return <Navigate to="/" replace />;
  return <Login />;
};

const App = () => (
  <QueryClientProvider client={queryClient}>
    <AuthProvider>
      <TooltipProvider>
        <Toaster />
        <Sonner />
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <Routes>
            <Route path="/login" element={<PublicLoginRoute />} />

            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Index />
                </ProtectedRoute>
              }
            />

            <Route
              path="/sales-portal"
              element={
                <SalesProtectedRoute>
                  <SalesPortal />
                </SalesProtectedRoute>
              }
            />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </TooltipProvider>
    </AuthProvider>
  </QueryClientProvider>
);

export default App;

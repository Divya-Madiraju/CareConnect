import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "./stores/authStore";
import { AppShell } from "./layouts/AppShell";
import { LoginPage } from "./pages/LoginPage";
import { PortalHomePage } from "./pages/PortalHomePage";
import { PatientsPage } from "./pages/PatientsPage";
import { AppointmentsPage } from "./pages/AppointmentsPage";
import { ClinicalWorkspacePage } from "./pages/ClinicalWorkspacePage";
import { IntelligencePage } from "./pages/IntelligencePage";
import { BillingPage, OperationsPage } from "./pages/OperationsAndBillingPages";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function ProtectedRoutes() {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) {
    return <LoginPage />;
  }

  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<PortalHomePage />} />
        <Route path="/patients" element={<PatientsPage />} />
        <Route path="/appointments" element={<AppointmentsPage />} />
        <Route path="/clinical" element={<ClinicalWorkspacePage />} />
        <Route path="/nursing" element={<OperationsPage />} />
        <Route path="/laboratory" element={<PortalHomePage sectionTitle="Laboratory Management" />} />
        <Route path="/pharmacy" element={<PortalHomePage sectionTitle="Pharmacy & Inventory" />} />
        <Route path="/billing" element={<BillingPage />} />
        <Route path="/admin" element={<PortalHomePage sectionTitle="Hospital Administration" />} />
        <Route path="/analytics" element={<IntelligencePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <ProtectedRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;

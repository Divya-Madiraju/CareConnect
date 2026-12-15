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
import { LabPortalPage, PharmacyPortalPage } from "./pages/LabAndPharmacyPages";
import { ProgramsAndContinuityPage } from "./pages/ProgramsAndContinuityPage";
import { CommandCenterPage } from "./pages/CommandCenterPage";
import { FinanceIntelligencePage } from "./pages/FinanceIntelligencePage";
import { AssetsAndSupplyPage } from "./pages/AssetsAndSupplyPage";
import {
  AdminPortalPage,
  RadiologyPortalPage,
  ReceptionPortalPage,
  SpecialtyCarePage,
} from "./pages/ExpandedRolePortals";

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
        <Route path="/reception" element={<ReceptionPortalPage />} />
        <Route path="/patients" element={<PatientsPage />} />
        <Route path="/appointments" element={<AppointmentsPage />} />
        <Route path="/clinical" element={<ClinicalWorkspacePage />} />
        <Route path="/nursing" element={<OperationsPage />} />
        <Route path="/command-center" element={<CommandCenterPage />} />
        <Route path="/specialty" element={<SpecialtyCarePage />} />
        <Route path="/programs" element={<ProgramsAndContinuityPage />} />
        <Route path="/laboratory" element={<LabPortalPage />} />
        <Route path="/radiology" element={<RadiologyPortalPage />} />
        <Route path="/pharmacy" element={<PharmacyPortalPage />} />
        <Route path="/billing" element={<BillingPage />} />
        <Route path="/finance-intel" element={<FinanceIntelligencePage />} />
        <Route path="/assets" element={<AssetsAndSupplyPage />} />
        <Route path="/admin" element={<AdminPortalPage />} />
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

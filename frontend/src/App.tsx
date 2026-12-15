import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "./stores/authStore";
import { AppShell } from "./layouts/AppShell";
import { LoginPage } from "./pages/LoginPage";
import { PortalHomePage } from "./pages/PortalHomePage";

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
        <Route path="/patients" element={<PortalHomePage sectionTitle="Patient Registry" />} />
        <Route path="/appointments" element={<PortalHomePage sectionTitle="Appointment Scheduling" />} />
        <Route path="/clinical" element={<PortalHomePage sectionTitle="Doctor Consultation & EHR" />} />
        <Route path="/nursing" element={<PortalHomePage sectionTitle="Nursing & Ward Operations" />} />
        <Route path="/laboratory" element={<PortalHomePage sectionTitle="Laboratory Management" />} />
        <Route path="/pharmacy" element={<PortalHomePage sectionTitle="Pharmacy & Inventory" />} />
        <Route path="/billing" element={<PortalHomePage sectionTitle="Billing & Insurance Claims" />} />
        <Route path="/admin" element={<PortalHomePage sectionTitle="Hospital Administration" />} />
        <Route path="/analytics" element={<PortalHomePage sectionTitle="Hospital Intelligence & AI" />} />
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

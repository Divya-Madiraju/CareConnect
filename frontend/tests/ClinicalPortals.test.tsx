import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { PatientsPage } from "../src/pages/PatientsPage";
import { AppointmentsPage } from "../src/pages/AppointmentsPage";
import { BillingPage, OperationsPage } from "../src/pages/OperationsAndBillingPages";
import { ClinicalWorkspacePage } from "../src/pages/ClinicalWorkspacePage";
import { IntelligencePage } from "../src/pages/IntelligencePage";

function Wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter>{children}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

function WithDoctorAuth({ children }: { children: React.ReactNode }) {
  const { setSessionDirect, profile } = useAuth();
  React.useEffect(() => {
    if (!profile) {
      setSessionDirect("tok", {
        id: "u1",
        organization_id: "o1",
        email: "doc@cc.org",
        full_name: "Dr. Test",
        role: "doctor",
        is_active: true,
        mfa_enabled: false,
        permissions: ["patient:read", "patient:write", "ehr:read"],
      });
    }
  }, [profile, setSessionDirect]);
  return <>{children}</>;
}

describe("CareConnect Clinical Portals", () => {
  it("renders Patient Registry form and search bar", () => {
    render(
      <Wrapper>
        <WithDoctorAuth>
          <PatientsPage />
        </WithDoctorAuth>
      </Wrapper>
    );
    expect(screen.getByText("Patient Registry")).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Search MRN/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Check Duplicates/i })).toBeInTheDocument();
  });

  it("renders Doctor Consultation EHR workspace prompt", () => {
    render(
      <Wrapper>
        <WithDoctorAuth>
          <ClinicalWorkspacePage />
        </WithDoctorAuth>
      </Wrapper>
    );
    expect(screen.getByText(/Doctor Consultation & EHR Workspace/i)).toBeInTheDocument();
    const input = screen.getByPlaceholderText(/Enter Patient UUID to load EHR/i);
    fireEvent.change(input, { target: { value: "12345678-1234-1234-1234-123456789012" } });
    expect(screen.getByRole("button", { name: /Preview Safety/i })).toBeInTheDocument();
  });

  it("renders Intelligence page with advisory governance badge", () => {
    render(
      <Wrapper>
        <WithDoctorAuth>
          <IntelligencePage />
        </WithDoctorAuth>
      </Wrapper>
    );
    expect(screen.getByText(/Advisory Decision Support Only/i)).toBeInTheDocument();
    expect(screen.getByText(/Clinical Oversight Requirement/i)).toBeInTheDocument();
    expect(screen.getByText(/Model Governance Registry/i)).toBeInTheDocument();
  });

  it("renders AppointmentsPage availability matrix and waitlist queue", () => {
    render(
      <Wrapper>
        <WithDoctorAuth>
          <AppointmentsPage />
        </WithDoctorAuth>
      </Wrapper>
    );
    expect(screen.getByText("Provider Availability Matrix")).toBeInTheDocument();
    expect(screen.getByText("Priority Waitlist Queue")).toBeInTheDocument();
  });

  it("renders OperationsPage occupancy KPIs and BillingPage claims summary", () => {
    render(
      <Wrapper>
        <WithDoctorAuth>
          <OperationsPage />
          <BillingPage />
        </WithDoctorAuth>
      </Wrapper>
    );
    expect(screen.getByText("ED SLA Breaches")).toBeInTheDocument();
    expect(screen.getByText("Sandbox Insurance Claims Summary")).toBeInTheDocument();
  });
});

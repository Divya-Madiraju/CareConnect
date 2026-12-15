import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { AppShell } from "../src/layouts/AppShell";
import type { UserRole } from "../src/types/auth";
import { LabPortalPage, PharmacyPortalPage } from "../src/pages/LabAndPharmacyPages";
import { AdminPortalPage, RadiologyPortalPage, ReceptionPortalPage } from "../src/pages/ExpandedRolePortals";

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

function RoleShell({ role }: { role: UserRole }) {
  const { setSessionDirect, profile } = useAuth();
  React.useEffect(() => {
    if (!profile || profile.role !== role) {
      setSessionDirect("tok", {
        id: "u1",
        organization_id: "o1",
        email: `${role}@careconnect.org`,
        full_name: `User ${role}`,
        role,
        is_active: true,
        mfa_enabled: false,
        permissions: ["*"],
      });
    }
  }, [profile, role, setSessionDirect]);

  return (
    <AppShell>
      <div>Active Portal</div>
    </AppShell>
  );
}

describe("Expanded Role-Scoped Portals", () => {
  it("scopes navigation for radiologist, receptionist, and insurance_admin", () => {
    const { rerender } = render(
      <Wrapper>
        <RoleShell role="radiologist" />
      </Wrapper>
    );
    expect(screen.getByText("Radiology")).toBeInTheDocument();
    expect(screen.queryByText("Pharmacy")).not.toBeInTheDocument();

    rerender(
      <Wrapper>
        <RoleShell role="receptionist" />
      </Wrapper>
    );
    expect(screen.getByText("Front Desk")).toBeInTheDocument();
    expect(screen.queryByText("Doctor & EHR")).not.toBeInTheDocument();

    rerender(
      <Wrapper>
        <RoleShell role="insurance_admin" />
      </Wrapper>
    );
    expect(screen.getByText("Billing & Claims")).toBeInTheDocument();
    expect(screen.queryByText("Laboratory")).not.toBeInTheDocument();
  });

  it("renders Lab, Pharmacy, Radiology, Reception, and Admin portal headings", () => {
    render(
      <Wrapper>
        <LabPortalPage />
        <PharmacyPortalPage />
        <RadiologyPortalPage />
        <ReceptionPortalPage />
        <AdminPortalPage />
      </Wrapper>
    );
    expect(screen.getByText(/Laboratory Information Management/i)).toBeInTheDocument();
    expect(screen.getByText(/Pharmacy Operations & FEFO Dispensing/i)).toBeInTheDocument();
    expect(screen.getByText(/Radiology & Medical Imaging Workbench/i)).toBeInTheDocument();
    expect(screen.getByText(/Reception & Front-Desk Operations/i)).toBeInTheDocument();
    expect(screen.getByText(/Hospital Administration & Governance/i)).toBeInTheDocument();
  });
});

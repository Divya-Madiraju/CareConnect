import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { RadiologyPortalPage } from "../src/pages/ExpandedRolePortals";
import type { UserRole } from "../src/types/auth";

function RadiologyHarness({ role }: { role: UserRole }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter>
          <RoleBind role={role} />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

function RoleBind({ role }: { role: UserRole }) {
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
  return <RadiologyPortalPage />;
}

describe("Phase 13 Radiology RIS Expansion UI", () => {
  it("renders dashboard KPIs, worklist filters, reporting controls, and radiologist sign-off button", () => {
    render(<RadiologyHarness role="radiologist" />);
    expect(screen.getByRole("heading", { name: /Radiology & Medical Imaging Workbench/i })).toBeInTheDocument();
    expect(screen.getByText("Total Imaging Orders")).toBeInTheDocument();
    expect(screen.getByText("Awaiting Verification")).toBeInTheDocument();
    expect(screen.getByText("Critical Findings Pending")).toBeInTheDocument();
    expect(screen.getByLabelText("Search radiology worklist")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter radiology modality")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter radiology status")).toBeInTheDocument();
    expect(screen.getByLabelText("Radiology Order ID")).toBeInTheDocument();
    expect(screen.getByLabelText("Diagnostic Findings")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save Preliminary Report" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Sign & Verify Final Report" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Issue Addendum" })).toBeDisabled();
    expect(screen.getByLabelText("Modality Code")).toBeInTheDocument();
    expect(screen.getByLabelText("Available modalities only")).toBeInTheDocument();
    expect(screen.getByText(/Ack Rate:/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Register Imaging Modality" })).toBeDisabled();
  });

  it("hides radiologist final verification and addendum actions from non-radiologist clinicians", () => {
    render(<RadiologyHarness role="doctor" />);
    expect(screen.getByRole("button", { name: "Save Preliminary Report" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign & Verify Final Report" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Issue Addendum" })).not.toBeInTheDocument();
  });
});

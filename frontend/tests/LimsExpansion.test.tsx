import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { LabPortalPage, PharmacyPortalPage } from "../src/pages/LabAndPharmacyPages";
import type { UserRole } from "../src/types/auth";

function LabHarness({ role }: { role: UserRole }) {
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
        full_name: `Lab ${role}`,
        role,
        is_active: true,
        mfa_enabled: false,
        permissions: ["*"],
      });
    }
  }, [profile, role, setSessionDirect]);
  return <LabPortalPage />;
}

describe("Phase 13 LIMS Expansion UI", () => {
  it("renders TAT analytics cards, searchable worklist, QC controls, and specimen rejection forms", () => {
    render(<LabHarness role="lab_tech" />);
    expect(screen.getByRole("heading", { name: /Laboratory Information Management \(LIMS\)/i })).toBeInTheDocument();
    expect(screen.getByText("Avg / Median TAT")).toBeInTheDocument();
    expect(screen.getByText("Specimen Rejection Rate")).toBeInTheDocument();
    expect(screen.getByText("QC Rejection Rate")).toBeInTheDocument();
    expect(screen.getByText("Critical Ack Rate")).toBeInTheDocument();
    expect(screen.getByLabelText("Search laboratory worklist")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter worklist status")).toBeInTheDocument();
    expect(screen.getByLabelText("QC Test Catalog ID")).toBeInTheDocument();
    expect(screen.getByLabelText("Sample ID to Reject")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record QC Run" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Reject Specimen/i })).toBeDisabled();
  });

  it("renders PharmacyPortalPage inventory risk cards and low-stock reorder alerts", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter>
            <PharmacyPortalPage />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
    expect(screen.getByText("Formulary SKUs")).toBeInTheDocument();
    expect(screen.getByText("Low-Stock Reorder Alerts")).toBeInTheDocument();
  });
});

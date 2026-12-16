import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { AppShell } from "../src/layouts/AppShell";
import type { UserRole } from "../src/types/auth";
import { CommandCenterPage } from "../src/pages/CommandCenterPage";
import { FinanceIntelligencePage } from "../src/pages/FinanceIntelligencePage";
import { AssetsAndSupplyPage } from "../src/pages/AssetsAndSupplyPage";

function TestHarness({ role, children }: { role: UserRole; children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter>
          <RoleInitializer role={role}>{children}</RoleInitializer>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

function RoleInitializer({ role, children }: { role: UserRole; children: React.ReactNode }) {
  const { setSessionDirect, profile } = useAuth();
  React.useEffect(() => {
    if (!profile || profile.role !== role) {
      setSessionDirect("tok", {
        id: "u1",
        organization_id: "o1",
        email: `${role}@careconnect.org`,
        full_name: `Test ${role}`,
        role,
        is_active: true,
        mfa_enabled: false,
        permissions: ["*"],
      });
    }
  }, [profile, role, setSessionDirect]);
  return <>{children}</>;
}

describe("Phase 12 Enterprise Portals", () => {
  it("scopes Command Center, Finance Intel, and Assets navigation appropriately", () => {
    const { rerender } = render(
      <TestHarness role="hospital_admin">
        <AppShell>
          <div>Body</div>
        </AppShell>
      </TestHarness>
    );
    expect(screen.getByRole("link", { name: "Command & Workflows" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Finance Intel" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Assets & Supply" })).toBeInTheDocument();

    rerender(
      <TestHarness role="patient">
        <AppShell>
          <div>Body</div>
        </AppShell>
      </TestHarness>
    );
    expect(screen.queryByRole("link", { name: "Finance Intel" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Assets & Supply" })).not.toBeInTheDocument();
  });

  it("renders accessible controls in Command Center, Finance Intel, and Assets workspaces", () => {
    render(
      <TestHarness role="hospital_admin">
        <CommandCenterPage />
        <FinanceIntelligencePage />
        <AssetsAndSupplyPage />
      </TestHarness>
    );
    expect(screen.getByRole("heading", { name: /Hospital Command Center & Clinical Workflows/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run Overdue SLA Escalation" })).toBeInTheDocument();
    expect(screen.getByLabelText("Filter workflow task status")).toBeInTheDocument();
    expect(screen.getByLabelText(/Overall Care Rating/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Hospital Financial Intelligence & Revenue Cycle/i })).toBeInTheDocument();
    expect(screen.getByText(/0 Over Threshold/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export Financial Ledger (CSV)" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Hospital Assets, Maintenance & Contracts/i })).toBeInTheDocument();
    expect(screen.getByLabelText("Asset Tag")).toBeInTheDocument();
  });
});

import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { AppShell } from "../src/layouts/AppShell";
import type { UserRole } from "../src/types/auth";
import { ProgramsAndContinuityPage } from "../src/pages/ProgramsAndContinuityPage";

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

describe("Programs and Continuity Protocols Portal", () => {
  it("shows Programs & Protocols navigation to doctor/admin and hides it from billing_staff", () => {
    const { rerender } = render(
      <TestHarness role="doctor">
        <AppShell>
          <div>Body</div>
        </AppShell>
      </TestHarness>
    );
    expect(screen.getByRole("link", { name: "Programs & Protocols" })).toBeInTheDocument();

    rerender(
      <TestHarness role="billing_staff">
        <AppShell>
          <div>Body</div>
        </AppShell>
      </TestHarness>
    );
    expect(screen.queryByRole("link", { name: "Programs & Protocols" })).not.toBeInTheDocument();
  });

  it("renders accessible clinical trial and draft protocol forms for doctors", () => {
    render(
      <TestHarness role="doctor">
        <ProgramsAndContinuityPage />
      </TestHarness>
    );
    expect(
      screen.getByRole("heading", { name: /Clinical Research, Preventive Campaigns & Continuity Protocols/i })
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Study Code")).toBeInTheDocument();
    expect(screen.getByLabelText("IRB Approval Number")).toBeInTheDocument();
    expect(screen.getByLabelText("Protocol Code")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Register Clinical Trial" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Submit Draft Protocol" })).toBeDisabled();
  });
});

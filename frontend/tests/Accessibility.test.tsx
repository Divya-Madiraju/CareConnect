import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { AppShell } from "../src/layouts/AppShell";
import { LoginPage } from "../src/pages/LoginPage";
import type { UserRole } from "../src/types/auth";

function SeededRoleShell({ role = "hospital_admin" }: { role?: UserRole }) {
  const { setSessionDirect, profile } = useAuth();
  React.useEffect(() => {
    if (!profile || profile.role !== role) {
      setSessionDirect("tok", {
        id: "u1",
        organization_id: "o1",
        email: `${role}@cc.org`,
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
      <h1>Accessible Workspace</h1>
    </AppShell>
  );
}

describe("CareConnect Accessibility Checks", () => {
  it("provides labeled inputs and semantic navigation landmarks", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </QueryClientProvider>
    );

    expect(screen.getByLabelText(/Organization ID/i)).toHaveAttribute("id", "organizationId");
    expect(screen.getByLabelText(/Email Address/i)).toHaveAttribute("type", "email");
    expect(screen.getByLabelText(/Password/i)).toHaveAttribute("type", "password");
  });

  it("renders accessible primary navigation landmark and sign-out button", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter>
            <SeededRoleShell role="hospital_admin" />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
    expect(screen.getByRole("navigation", { name: /Primary Workspace Navigation/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign out/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Accessible Workspace/i })).toBeInTheDocument();
    expect(screen.getByText(/Tenant Scoped/i)).toBeInTheDocument();
  });

  it("supports accessible sidebar module filtering and role guards", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter>
            <SeededRoleShell role="hospital_admin" />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );

    const filterInput = screen.getByRole("searchbox", { name: /Filter navigation modules/i });
    fireEvent.change(filterInput, { target: { value: "Finance" } });
    expect(screen.getByText("Finance Intel")).toBeInTheDocument();
    expect(screen.queryByText("Hospital Admin")).not.toBeInTheDocument();

    fireEvent.change(filterInput, { target: { value: "" } });
    expect(screen.getByText("Hospital Admin")).toBeInTheDocument();

    rerender(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter>
            <SeededRoleShell role="pharmacist" />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
    expect(screen.getByText("Pharmacy")).toBeInTheDocument();
    expect(screen.queryByText("Billing & Claims")).not.toBeInTheDocument();
    expect(screen.queryByText("Hospital Admin")).not.toBeInTheDocument();
  });
});

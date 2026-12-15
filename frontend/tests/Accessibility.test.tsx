import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { AppShell } from "../src/layouts/AppShell";
import { LoginPage } from "../src/pages/LoginPage";

function SeededAdminShell() {
  const { setSessionDirect, profile } = useAuth();
  React.useEffect(() => {
    if (!profile) {
      setSessionDirect("tok", {
        id: "u1",
        organization_id: "o1",
        email: "admin@cc.org",
        full_name: "Admin Accessibility",
        role: "hospital_admin",
        is_active: true,
        mfa_enabled: false,
        permissions: ["*"],
      });
    }
  }, [profile, setSessionDirect]);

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
            <SeededAdminShell />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
    expect(screen.getByRole("navigation", { name: /Primary Workspace Navigation/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign out/i })).toBeInTheDocument();
  });
});

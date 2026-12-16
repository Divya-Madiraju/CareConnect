import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "../src/stores/authStore";
import { AppShell } from "../src/layouts/AppShell";
import { LoginPage } from "../src/pages/LoginPage";

function SeededShell({ role }: { role: "doctor" | "patient" }) {
  const { setSessionDirect, profile } = useAuth();
  React.useEffect(() => {
    if (!profile || profile.role !== role) {
      setSessionDirect("test-token", {
        id: "user-1",
        organization_id: "org-1",
        email: `${role}@careconnect.org`,
        full_name: role === "doctor" ? "Dr. Meera Iyer" : "Rohan Verma",
        role,
        is_active: true,
        mfa_enabled: false,
        permissions: ["patient:read"],
      });
    }
  }, [profile, role, setSessionDirect]);

  return (
    <AppShell>
      <div>Workspace Body</div>
    </AppShell>
  );
}

describe("CareConnect Frontend Foundation", () => {
  it("renders accessible clinical sign-in form", () => {
    render(
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    );
    expect(screen.getByLabelText(/Organization ID/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Email Address/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign in/i })).toBeInTheDocument();
  });

  it("renders role-scoped navigation items for doctor vs patient", () => {
    const { rerender } = render(
      <MemoryRouter>
        <AuthProvider>
          <SeededShell role="doctor" />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(screen.getByText("Doctor & EHR")).toBeInTheDocument();
    expect(screen.queryByText("Hospital Admin")).not.toBeInTheDocument();

    rerender(
      <MemoryRouter>
        <AuthProvider>
          <SeededShell role="patient" />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(screen.getByText("Appointments")).toBeInTheDocument();
    expect(screen.queryByText("Doctor & EHR")).not.toBeInTheDocument();
  });

  it("filters visible workspace modules via quick search", () => {
    render(
      <MemoryRouter>
        <AuthProvider>
          <SeededShell role="doctor" />
        </AuthProvider>
      </MemoryRouter>
    );
    const filter = screen.getByLabelText(/Filter navigation modules/i);
    fireEvent.change(filter, { target: { value: "Pharmacy" } });
    expect(screen.getByText("Pharmacy")).toBeInTheDocument();
    expect(screen.queryByText("Patients")).not.toBeInTheDocument();
  });
});

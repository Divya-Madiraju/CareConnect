import React from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  Building2,
  Calendar,
  ClipboardCheck,
  CreditCard,
  FileText,
  FlaskConical,
  HeartPulse,
  LogOut,
  Pill,
  Scan,
  ShieldCheck,
  Stethoscope,
  Users,
} from "lucide-react";
import clsx from "clsx";
import type { UserRole } from "../types/auth";
import { useAuth } from "../stores/authStore";
import { StatusBadge } from "../components/ui/Primitives";

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  roles: UserRole[] | "all";
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: Activity, roles: "all" },
  { to: "/reception", label: "Front Desk", icon: ClipboardCheck, roles: ["receptionist", "hospital_admin", "super_admin"] },
  { to: "/patients", label: "Patients", icon: Users, roles: ["doctor", "nurse", "emergency_clinician", "receptionist", "hospital_admin", "super_admin"] },
  { to: "/appointments", label: "Appointments", icon: Calendar, roles: ["patient", "doctor", "nurse", "receptionist", "hospital_admin", "super_admin"] },
  { to: "/clinical", label: "Doctor & EHR", icon: Stethoscope, roles: ["doctor", "nurse", "emergency_clinician", "super_admin"] },
  { to: "/nursing", label: "Nursing, ICU & ED", icon: HeartPulse, roles: ["nurse", "doctor", "emergency_clinician", "hospital_admin", "super_admin"] },
  { to: "/command-center", label: "Command & Workflows", icon: Activity, roles: ["doctor", "nurse", "emergency_clinician", "hospital_admin", "super_admin"] },
  { to: "/specialty", label: "Specialty Clinics", icon: Activity, roles: ["doctor", "nurse", "super_admin"] },
  { to: "/programs", label: "Programs & Protocols", icon: ShieldCheck, roles: ["doctor", "nurse", "hospital_admin", "super_admin"] },
  { to: "/laboratory", label: "Laboratory", icon: FlaskConical, roles: ["lab_tech", "doctor", "patient", "super_admin"] },
  { to: "/radiology", label: "Radiology", icon: Scan, roles: ["radiologist", "doctor", "lab_tech", "super_admin"] },
  { to: "/pharmacy", label: "Pharmacy", icon: Pill, roles: ["pharmacist", "doctor", "patient", "super_admin"] },
  { to: "/billing", label: "Billing & Claims", icon: CreditCard, roles: ["billing_staff", "insurance_admin", "patient", "hospital_admin", "super_admin"] },
  { to: "/finance-intel", label: "Finance Intel", icon: CreditCard, roles: ["billing_staff", "hospital_admin", "super_admin"] },
  { to: "/assets", label: "Assets & Supply", icon: Building2, roles: ["hospital_admin", "super_admin"] },
  { to: "/admin", label: "Hospital Admin", icon: Building2, roles: ["hospital_admin", "super_admin"] },
  { to: "/analytics", label: "Intelligence & AI", icon: FileText, roles: ["hospital_admin", "doctor", "super_admin"] },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { profile, logout } = useAuth();
  const [navQuery, setNavQuery] = React.useState("");
  const visibleItems = NAV_ITEMS.filter(
    (item) => item.roles === "all" || (profile && item.roles.includes(profile.role))
  );
  const filteredItems = visibleItems.filter((item) =>
    item.label.toLowerCase().includes(navQuery.trim().toLowerCase())
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex">
      <aside className="w-64 shrink-0 border-r border-slate-200 bg-white flex flex-col">
        <div className="border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-sky-700 text-white font-bold text-sm">
              CC
            </div>
            <div>
              <p className="text-sm font-semibold tracking-tight text-slate-900">CareConnect</p>
              <p className="text-[11px] text-slate-500">Clinical Operations Platform</p>
            </div>
          </div>
        </div>

        <nav aria-label="Primary Workspace Navigation" className="flex-1 space-y-1 p-3 overflow-y-auto">
          <div className="pb-2">
            <input
              type="search"
              aria-label="Filter navigation modules"
              placeholder="Filter modules..."
              value={navQuery}
              onChange={(e) => setNavQuery(e.target.value)}
              className="w-full rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700 placeholder:text-slate-400 focus:border-sky-400 focus:bg-white focus:outline-none"
            />
          </div>
          {filteredItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  clsx(
                    "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-sky-50 text-sky-800 border border-sky-200"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 p-4">
          {profile ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <p className="truncate text-xs font-semibold text-slate-800">{profile.full_name}</p>
                <StatusBadge variant="info">{profile.role.replace("_", " ")}</StatusBadge>
              </div>
              <p className="truncate text-[11px] text-slate-500">{profile.email}</p>
              <div className="flex items-center justify-between pt-1">
                <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Tenant Scoped
                </span>
                <button
                  type="button"
                  onClick={logout}
                  className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign out
                </button>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500">Not signed in</p>
          )}
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-slate-200 bg-white px-6 flex items-center justify-between">
          <div className="text-xs text-slate-500">
            Enterprise EHR & Hospital Intelligence &middot; Synthetic Demo Mode
          </div>
          <StatusBadge variant="success">API Ready</StatusBadge>
        </header>
        <main className="flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}

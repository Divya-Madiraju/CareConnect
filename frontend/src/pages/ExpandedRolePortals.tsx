import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

export function RadiologyPortalPage() {
  const { accessToken } = useAuth();
  const [orderId, setOrderId] = useState("");
  const [findings, setFindings] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const verifyMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ order_number: string; status: string }>(`/enterprise/radiology/orders/${orderId}/verify-report`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ report_findings: findings }),
      }),
    onSuccess: (res) => setMsg(`Verified imaging report for ${res.order_number}.`),
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Unable to verify report."),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Radiology & Medical Imaging Workbench</h1>
        <p className="text-xs text-slate-500">Modality study reporting (X-Ray, CT, MRI, Ultrasound) and verification</p>
      </div>

      <SectionCard title="Verify Radiology Study Report">
        {msg && <div className="mb-3 rounded border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">{msg}</div>}
        <div className="space-y-3 max-w-xl">
          <div>
            <label className="block text-xs font-medium text-slate-700">Radiology Order ID</label>
            <input
              value={orderId}
              onChange={(e) => setOrderId(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Diagnostic Findings</label>
            <textarea
              rows={3}
              value={findings}
              onChange={(e) => setFindings(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
            />
          </div>
          <button
            type="button"
            onClick={() => verifyMutation.mutate()}
            disabled={!orderId || !findings || verifyMutation.isPending}
            className="rounded-md bg-sky-700 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
          >
            Sign & Verify Imaging Report
          </button>
        </div>
      </SectionCard>
    </div>
  );
}

export function ReceptionPortalPage() {
  const { accessToken } = useAuth();
  const ambulancesQuery = useQuery({
    queryKey: ["available-ambulances"],
    queryFn: () =>
      apiRequest<Array<{ id: string; vehicle_number: string; unit_type: string; crew_lead_name: string }>>(
        "/critical-care/ambulances/available",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  const calendarQuery = useQuery({
    queryKey: ["reception-calendar"],
    queryFn: () =>
      apiRequest<Array<{ id: string; appointment_number: string; status: string; scheduled_start: string }>>(
        "/appointments/calendar",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Reception & Front-Desk Operations</h1>
        <p className="text-xs text-slate-500">Patient arrival check-in, outpatient queue, and ambulance readiness</p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Scheduled Arrivals">
          {!calendarQuery.data || calendarQuery.data.length === 0 ? (
            <EmptyState title="No scheduled arrivals" description="Booked appointments will appear in the front-desk queue." />
          ) : (
            <ul className="space-y-2 text-xs">
              {calendarQuery.data.slice(0, 10).map((a) => (
                <li key={a.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <span className="font-mono">{a.appointment_number}</span>
                  <StatusBadge variant="info">{a.status}</StatusBadge>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard title="Available EMS Ambulances">
          {!ambulancesQuery.data || ambulancesQuery.data.length === 0 ? (
            <EmptyState title="No available ambulances" description="Register EMS units or await mission handover." />
          ) : (
            <ul className="space-y-2 text-xs">
              {ambulancesQuery.data.map((u) => (
                <li key={u.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <span>{u.vehicle_number} ({u.unit_type})</span>
                  <span className="text-slate-500">{u.crew_lead_name}</span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
    </div>
  );
}

export function AdminPortalPage() {
  const { accessToken } = useAuth();

  const hospitalsQuery = useQuery({
    queryKey: ["admin-hospitals"],
    queryFn: () =>
      apiRequest<Array<{ id: string; code: string; name: string; bed_capacity: number }>>(
        "/organizations/hospitals/list",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  const readinessQuery = useQuery({
    queryKey: ["admin-accreditation"],
    queryFn: () =>
      apiRequest<{ total_items: number; readiness_percent: number }>("/governance/quality/accreditation/readiness", {
        token: accessToken,
      }),
    enabled: Boolean(accessToken),
  });

  const auditQuery = useQuery({
    queryKey: ["admin-audit-events"],
    queryFn: () =>
      apiRequest<Array<{ id: string; action: string; resource_type: string; is_break_glass: boolean; occurred_at: string }>>(
        "/organizations/audit-events/list",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Hospital Administration & Governance</h1>
          <p className="text-xs text-slate-500">
            Multi-branch facilities, NABH/JCI accreditation readiness, and immutable audit trail review
          </p>
        </div>
        <StatusBadge variant="info">
          Accreditation Readiness: {readinessQuery.data?.readiness_percent ?? 0}%
        </StatusBadge>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Registered Hospitals">
          {!hospitalsQuery.data || hospitalsQuery.data.length === 0 ? (
            <EmptyState title="No hospitals configured" description="Create hospitals and branches for this organization." />
          ) : (
            <ul className="space-y-2 text-xs">
              {hospitalsQuery.data.map((h) => (
                <li key={h.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <span className="font-medium">{h.name} ({h.code})</span>
                  <span>{h.bed_capacity} beds</span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard title="Recent Security & Clinical Audit Events">
          {!auditQuery.data || auditQuery.data.length === 0 ? (
            <EmptyState title="No audit events" description="Clinical, security, and break-glass actions are logged here." />
          ) : (
            <ul className="space-y-2 text-xs">
              {auditQuery.data.slice(0, 8).map((ev) => (
                <li key={ev.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <span>{ev.action} ({ev.resource_type})</span>
                  <StatusBadge variant={ev.is_break_glass ? "danger" : "neutral"}>
                    {ev.is_break_glass ? "BREAK-GLASS" : "audited"}
                  </StatusBadge>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
    </div>
  );
}

export function SpecialtyCarePage() {
  const { accessToken } = useAuth();
  const icuQuery = useQuery({
    queryKey: ["icu-stays"],
    queryFn: () =>
      apiRequest<Array<{ id: string; icu_stay_number: string; icu_unit_type: string; acuity_level: string }>>(
        "/critical-care/icu/stays",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Specialty Clinics & Critical Care</h1>
        <p className="text-xs text-slate-500">
          ICU active stays, Dialysis, Oncology, Maternal/Neonatal, Rehabilitation, Dental & Mental Health modules
        </p>
      </div>
      <SectionCard title="Active ICU Stays">
        {!icuQuery.data || icuQuery.data.length === 0 ? (
          <EmptyState title="No active ICU admissions" description="Active ICU stays and ventilator telemetry appear here." />
        ) : (
          <ul className="space-y-2 text-xs">
            {icuQuery.data.map((s) => (
              <li key={s.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                <span className="font-mono">{s.icu_stay_number} ({s.icu_unit_type})</span>
                <StatusBadge variant="danger">{s.acuity_level}</StatusBadge>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}

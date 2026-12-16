import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { AdvisoryNotice, EmptyState, MetricCard, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface BedItem {
  id: string;
  bed_number: string;
  status: string;
}

interface EmergencyItem {
  id: string;
  triage_number: string;
  triage_level: number;
  chief_complaint: string;
  status: string;
}

export function OperationsPage() {
  const { accessToken } = useAuth();

  const bedsQuery = useQuery({
    queryKey: ["available-beds"],
    queryFn: () => apiRequest<BedItem[]>("/operations/beds/available", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const edQuery = useQuery({
    queryKey: ["ed-queue"],
    queryFn: () => apiRequest<EmergencyItem[]>("/operations/emergency/queue", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const occupancyQuery = useQuery({
    queryKey: ["bed-occupancy-summary"],
    queryFn: () =>
      apiRequest<{
        total_beds: number;
        occupied_beds: number;
        available_beds: number;
        overall_occupancy_rate_pct: number;
      }>("/operations/beds/occupancy", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const slaQuery = useQuery({
    queryKey: ["ed-sla-status"],
    queryFn: () =>
      apiRequest<{ active_count: number; breached_count: number }>("/operations/emergency/sla-status", {
        token: accessToken,
      }),
    enabled: Boolean(accessToken),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Nursing, Beds & Emergency Triage</h1>
        <p className="text-xs text-slate-500">Real-time bed availability and prioritized ED intake queue</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Total Beds" value={occupancyQuery.data?.total_beds ?? 0} tone="info" />
        <MetricCard
          label="Occupancy Rate"
          value={`${occupancyQuery.data?.overall_occupancy_rate_pct ?? 0}%`}
          tone={(occupancyQuery.data?.overall_occupancy_rate_pct ?? 0) >= 85 ? "warning" : "success"}
        />
        <MetricCard label="Active ED Cases" value={slaQuery.data?.active_count ?? 0} tone="info" />
        <MetricCard
          label="ED SLA Breaches"
          value={slaQuery.data?.breached_count ?? 0}
          tone={(slaQuery.data?.breached_count ?? 0) > 0 ? "danger" : "success"}
        />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Available Hospital Beds">
          {!bedsQuery.data || bedsQuery.data.length === 0 ? (
            <EmptyState title="No available beds reported" description="Create wards/rooms/beds or discharge inpatients to free beds." />
          ) : (
            <div className="flex flex-wrap gap-2">
              {bedsQuery.data.map((b) => (
                <StatusBadge key={b.id} variant="success">
                  Bed {b.bed_number}
                </StatusBadge>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="Emergency Department Triage Queue">
          {!edQuery.data || edQuery.data.length === 0 ? (
            <EmptyState title="ED queue clear" description="No active emergency patients awaiting disposition." />
          ) : (
            <ul className="space-y-2 text-xs">
              {edQuery.data.map((ed) => (
                <li key={ed.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <div>
                    <span className="font-mono font-semibold">{ed.triage_number}</span> &mdash; {ed.chief_complaint}
                  </div>
                  <StatusBadge variant={ed.triage_level <= 2 ? "danger" : "warning"}>
                    Level {ed.triage_level}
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

export function BillingPage() {
  const { accessToken } = useAuth();
  const summaryQuery = useQuery({
    queryKey: ["billing-summary"],
    queryFn: () =>
      apiRequest<{
        total_invoices: number;
        total_billed: number;
        total_collected: number;
        total_refunded: number;
        total_outstanding: number;
      }>("/billing/summary", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const claimsSummaryQuery = useQuery({
    queryKey: ["claims-summary"],
    queryFn: () =>
      apiRequest<{
        total_claims: number;
        total_claimed_amount: number;
        total_approved_amount: number;
        submission_mode_notice: string;
      }>("/billing/insurance/claims/summary", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const s = summaryQuery.data;
  const c = claimsSummaryQuery.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Billing & Insurance Claims</h1>
        <p className="text-xs text-slate-500">Financial reconciliation, refunds, and sandbox claim status tracking</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <SectionCard title="Total Invoices">
          <p className="text-2xl font-semibold text-slate-900">{s?.total_invoices ?? 0}</p>
        </SectionCard>
        <SectionCard title="Total Billed">
          <p className="text-2xl font-semibold text-slate-900">{s?.total_billed?.toFixed(2) ?? "0.00"}</p>
        </SectionCard>
        <SectionCard title="Collected">
          <p className="text-2xl font-semibold text-emerald-700">{s?.total_collected?.toFixed(2) ?? "0.00"}</p>
        </SectionCard>
        <SectionCard title="Outstanding">
          <p className="text-2xl font-semibold text-amber-700">{s?.total_outstanding?.toFixed(2) ?? "0.00"}</p>
        </SectionCard>
      </div>
      <SectionCard title="Sandbox Insurance Claims Summary">
        <div className="grid gap-4 sm:grid-cols-3 mb-3">
          <MetricCard label="Total Claims" value={c?.total_claims ?? 0} tone="info" />
          <MetricCard label="Claimed Amount" value={c?.total_claimed_amount?.toFixed(2) ?? "0.00"} tone="neutral" />
          <MetricCard label="Approved Amount" value={c?.total_approved_amount?.toFixed(2) ?? "0.00"} tone="success" />
        </div>
        <AdvisoryNotice
          title="Sandbox Claims Mode"
          message={c?.submission_mode_notice || "Insurance claims operate in sandbox manual mode for local verification."}
        />
      </SectionCard>
    </div>
  );
}

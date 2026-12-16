import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiRequest } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface RevenueCycleResponse {
  total_billed: number;
  total_collected: number;
  total_refunded: number;
  net_collected: number;
  total_outstanding_ar: number;
  ar_aging_buckets: {
    "0_30_days": number;
    "31_60_days": number;
    "61_plus_days": number;
  };
  total_expenses: number;
  net_operating_margin: number;
  service_category_revenue: Record<string, number>;
  claims_summary: {
    total_claims: number;
    claimed_amount: number;
    approved_amount: number;
    sandbox_claims_count: number;
    sandbox_notice: string;
  };
  three_month_forecast: Array<{
    month_offset: number;
    projected_revenue: number;
    projected_expense: number;
  }>;
}

interface BudgetVarianceItem {
  budget_id: string;
  fiscal_period: string;
  department_id: string;
  allocated_amount: number;
  actual_spend: number;
  remaining_amount: number;
  utilization_pct: number;
  over_threshold: boolean;
}

export function FinanceIntelligencePage() {
  const { accessToken } = useAuth();
  const [exportStatus, setExportStatus] = useState<string | null>(null);

  const revenueQuery = useQuery({
    queryKey: ["finance-intel-revenue-cycle"],
    queryFn: () => apiRequest<RevenueCycleResponse>("/finance-intel/revenue-cycle", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const budgetQuery = useQuery({
    queryKey: ["finance-intel-budgets"],
    queryFn: () => apiRequest<BudgetVarianceItem[]>("/finance-intel/budgets/variance", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const alertsQuery = useQuery({
    queryKey: ["finance-intel-alerts"],
    queryFn: () =>
      apiRequest<{ over_threshold_count: number; total_budgets: number }>("/finance-intel/alerts", {
        token: accessToken,
      }),
    enabled: Boolean(accessToken),
  });

  const handleExportCsv = async () => {
    try {
      const res = await fetch("/api/v1/finance-intel/export/csv", {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) {
        setExportStatus("Unable to export financial ledger.");
        return;
      }
      const csv = await res.text();
      setExportStatus(`Exported ${csv.split("\n").length - 1} financial ledger row(s).`);
    } catch {
      setExportStatus("Network error during CSV export.");
    }
  };

  const rc = revenueQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Hospital Financial Intelligence & Revenue Cycle</h1>
          <p className="text-xs text-slate-500">
            Accounts receivable aging, department budget variance, sandbox payer separation, and revenue forecasts
          </p>
        </div>
        <button
          type="button"
          onClick={handleExportCsv}
          className="rounded-md bg-slate-800 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-900"
        >
          Export Financial Ledger (CSV)
        </button>
      </div>

      {exportStatus && (
        <div role="status" className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
          {exportStatus}
        </div>
      )}

      {rc?.claims_summary?.sandbox_notice && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <strong>Insurance Gateway Mode:</strong> {rc.claims_summary.sandbox_notice} (Sandbox claims:{" "}
          {rc.claims_summary.sandbox_claims_count})
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Total Billed</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{rc ? `₹${rc.total_billed.toLocaleString()}` : "—"}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Net Collected</div>
          <div className="mt-1 text-2xl font-semibold text-emerald-700">{rc ? `₹${rc.net_collected.toLocaleString()}` : "—"}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Outstanding AR</div>
          <div className="mt-1 text-2xl font-semibold text-amber-700">{rc ? `₹${rc.total_outstanding_ar.toLocaleString()}` : "—"}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Net Operating Margin</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">
            {rc ? `₹${rc.net_operating_margin.toLocaleString()}` : "—"}
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="3-Month Revenue vs Expense Forecast" subtitle="Deterministic projection based on billed/expense ledger">
          {rc?.three_month_forecast ? (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rc.three_month_forecast}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month_offset" tickFormatter={(m) => `Month +${m}`} />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="projected_revenue" name="Projected Revenue" fill="#0369a1" />
                  <Bar dataKey="projected_expense" name="Projected Expense" fill="#d97706" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState title="No forecast available" description="Revenue cycle projections appear once ledger records load." />
          )}
        </SectionCard>

        <SectionCard
          title="Department Budget Utilization"
          subtitle="Tracks actual spend against fiscal allocation thresholds"
          action={
            <StatusBadge variant={(alertsQuery.data?.over_threshold_count ?? 0) > 0 ? "danger" : "success"}>
              {alertsQuery.data?.over_threshold_count ?? 0} Over Threshold
            </StatusBadge>
          }
        >
          {budgetQuery.data && budgetQuery.data.length > 0 ? (
            <div className="space-y-2.5">
              {budgetQuery.data.map((b) => (
                <div key={b.budget_id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 text-xs">
                  <div>
                    <div className="font-medium text-slate-800">
                      {b.fiscal_period} • Allocated ₹{b.allocated_amount.toLocaleString()}
                    </div>
                    <div className="text-slate-500">
                      Spent ₹{b.actual_spend.toLocaleString()} ({b.utilization_pct}%)
                    </div>
                  </div>
                  <StatusBadge variant={b.over_threshold ? "danger" : "success"}>
                    {b.over_threshold ? "Over Threshold" : "Within Budget"}
                  </StatusBadge>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No department budgets allocated"
              description="Hospital finance teams can track department budget variance here."
            />
          )}
        </SectionCard>
      </div>
    </div>
  );
}

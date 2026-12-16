import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, MetricCard, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface LabReportItem {
  id: string;
  lab_order_id: string;
  value_text: string;
  is_abnormal: boolean;
  is_critical: boolean;
  critical_classification?: string;
  acknowledgment_status?: string;
  result_status: string;
}

interface LabTatAnalytics {
  total_orders: number;
  completed_with_tat_count: number;
  average_tat_minutes: number | null;
  median_tat_minutes: number | null;
  p90_tat_minutes: number | null;
  overdue_orders_count: number;
  specimen_rejection_rate_pct: number;
  recollection_rate_pct: number;
  qc_rejection_rate_pct: number;
  critical_acknowledgment_rate_pct: number;
}

interface LabWorklistRow {
  order_id: string;
  order_number: string;
  patient_id: string;
  test_code: string;
  test_name: string;
  priority: string;
  order_status: string;
  latest_sample_id: string | null;
  latest_sample_barcode: string | null;
  sample_rejection_status: string | null;
  recollection_required: boolean;
  collection_attempt: number | null;
  latest_result_id: string | null;
  latest_result_status: string | null;
  is_critical: boolean;
  acknowledgment_status: string | null;
}

interface LabQCRunRow {
  id: string;
  test_id: string;
  analyzer_id: string;
  control_level: string;
  observed_value: number;
  z_score: number;
  qc_status: string;
  westgard_violations: string[];
}

export function LabPortalPage() {
  const { accessToken, profile } = useAuth();
  const queryClient = useQueryClient();

  const [patientId, setPatientId] = useState("");
  const [orderId, setOrderId] = useState("");
  const [valueNumeric, setValueNumeric] = useState("");
  const [valueText, setValueText] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const [searchQ, setSearchQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [worklistPage, setWorklistPage] = useState(1);

  const [qcTestId, setQcTestId] = useState("");
  const [qcAnalyzerId, setQcAnalyzerId] = useState("CHEM-ANALYZER-01");
  const [qcControlId] = useState("CTRL-L1");
  const [qcLevel, setQcLevel] = useState<"level_1" | "level_2" | "level_3">("level_1");
  const [qcMean, setQcMean] = useState("4.2");
  const [qcSd, setQcSd] = useState("0.2");
  const [qcObserved, setQcObserved] = useState("");

  const [sampleIdInput, setSampleIdInput] = useState("");
  const [rejectionReason, setRejectionReason] = useState("");

  const reportsQuery = useQuery({
    queryKey: ["lab-reports", patientId],
    queryFn: () => apiRequest<LabReportItem[]>(`/lab/patients/${patientId}/reports`, { token: accessToken }),
    enabled: Boolean(accessToken && patientId.length > 8),
  });

  const tatQuery = useQuery({
    queryKey: ["lab-tat-analytics"],
    queryFn: () => apiRequest<LabTatAnalytics>("/lab/analytics/tat", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const worklistQuery = useQuery({
    queryKey: ["lab-worklist", searchQ, statusFilter, worklistPage],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(worklistPage), page_size: "10" });
      if (searchQ.trim()) params.set("q", searchQ.trim());
      if (statusFilter) params.set("status_filter", statusFilter);
      return apiRequest<{ items: LabWorklistRow[]; total: number; total_pages: number }>(
        `/lab/worklist?${params.toString()}`,
        { token: accessToken }
      );
    },
    enabled: Boolean(accessToken),
  });

  const qcQuery = useQuery({
    queryKey: ["lab-qc-runs"],
    queryFn: () =>
      apiRequest<{ items: LabQCRunRow[]; total: number }>("/lab/qc-runs?page=1&page_size=10", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const criticalQuery = useQuery({
    queryKey: ["lab-critical-results"],
    queryFn: () =>
      apiRequest<{ items: LabReportItem[]; total: number }>("/lab/critical-results?page=1&page_size=10", {
        token: accessToken,
      }),
    enabled: Boolean(accessToken),
  });

  const invalidateLabQueries = () => {
    queryClient.invalidateQueries({ queryKey: ["lab-tat-analytics"] });
    queryClient.invalidateQueries({ queryKey: ["lab-worklist"] });
    queryClient.invalidateQueries({ queryKey: ["lab-qc-runs"] });
    queryClient.invalidateQueries({ queryKey: ["lab-critical-results"] });
  };

  const enterResult = useMutation({
    mutationFn: () =>
      apiRequest<LabReportItem>(`/lab/orders/${orderId}/results`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          value_numeric: valueNumeric ? Number(valueNumeric) : null,
          value_text: valueText,
        }),
      }),
    onSuccess: (res) => {
      setFeedback(`Draft result ${res.id} recorded (${res.is_critical ? "CRITICAL ESCALATED" : "normal/routine"}).`);
      invalidateLabQueries();
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to enter result."),
  });

  const recordQcMutation = useMutation({
    mutationFn: () =>
      apiRequest<LabQCRunRow>("/lab/qc-runs", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          test_id: qcTestId,
          analyzer_id: qcAnalyzerId,
          control_material_id: qcControlId,
          control_level: qcLevel,
          target_mean: Number(qcMean),
          target_sd: Number(qcSd),
          observed_value: Number(qcObserved),
        }),
      }),
    onSuccess: (run) => {
      setFeedback(
        `QC run logged (${run.qc_status.toUpperCase()}, z=${run.z_score}${
          run.westgard_violations.length ? `, violations: ${run.westgard_violations.join(", ")}` : ""
        }).`
      );
      setQcObserved("");
      invalidateLabQueries();
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to record QC run."),
  });

  const reviewQcMutation = useMutation({
    mutationFn: (qcId: string) =>
      apiRequest<LabQCRunRow>(`/lab/qc-runs/${qcId}/review`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          resolution_status: "resolved",
          review_notes: "Recalibrated analyzer and verified fresh control material.",
        }),
      }),
    onSuccess: () => {
      setFeedback("QC violation reviewed and resolved.");
      invalidateLabQueries();
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Unable to resolve QC violation."),
  });

  const rejectSampleMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/lab/samples/${sampleIdInput}/reject`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ reason: rejectionReason, require_recollection: true }),
      }),
    onSuccess: () => {
      setFeedback("Specimen rejected and marked for mandatory recollection.");
      setRejectionReason("");
      invalidateLabQueries();
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to reject specimen."),
  });

  const recollectMutation = useMutation({
    mutationFn: (parentSampleId: string) =>
      apiRequest(`/lab/samples/${parentSampleId}/recollect`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ specimen_type: "blood" }),
      }),
    onSuccess: () => {
      setFeedback("Recollection specimen recorded with lineage tracking.");
      invalidateLabQueries();
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to record recollection."),
  });

  const ackCriticalMutation = useMutation({
    mutationFn: (resultId: string) =>
      apiRequest(`/lab/results/${resultId}/acknowledge`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ acknowledgment_notes: "Reviewed clinically and actioned." }),
      }),
    onSuccess: () => {
      setFeedback("Critical result acknowledged by clinician.");
      invalidateLabQueries();
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Only clinicians can acknowledge critical results."),
  });

  const canAcknowledgeCritical =
    profile?.role === "doctor" || profile?.role === "emergency_clinician" || profile?.role === "super_admin";
  const tat = tatQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Laboratory Information Management (LIMS)</h1>
          <p className="text-xs text-slate-500">
            Westgard QC governance, specimen rejection & recollection lineage, critical result acknowledgment, and TAT metrics
          </p>
        </div>
        <input
          value={patientId}
          onChange={(e) => setPatientId(e.target.value)}
          placeholder="Patient UUID for released reports..."
          aria-label="Patient UUID for released reports"
          className="w-72 rounded-md border border-slate-300 px-3 py-1.5 text-xs"
        />
      </div>

      {feedback && (
        <div role="status" className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          {feedback}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Avg / Median TAT</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">
            {tat?.average_tat_minutes != null ? `${tat.average_tat_minutes}m / ${tat.median_tat_minutes}m` : "—"}
          </div>
          <div className="text-[11px] text-slate-500">P90: {tat?.p90_tat_minutes != null ? `${tat.p90_tat_minutes}m` : "—"}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Overdue Orders</div>
          <div className="mt-1 text-lg font-semibold text-amber-700">{tat?.overdue_orders_count ?? 0}</div>
          <div className="text-[11px] text-slate-500">Total orders: {tat?.total_orders ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Specimen Rejection Rate</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">{tat?.specimen_rejection_rate_pct ?? 0}%</div>
          <div className="text-[11px] text-slate-500">Recollection: {tat?.recollection_rate_pct ?? 0}%</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">QC Rejection Rate</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">{tat?.qc_rejection_rate_pct ?? 0}%</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Critical Ack Rate</div>
          <div className="mt-1 text-lg font-semibold text-emerald-700">{tat?.critical_acknowledgment_rate_pct ?? 0}%</div>
        </div>
      </div>

      <SectionCard
        title="Laboratory Worklist & Specimen Lifecycle"
        subtitle="Search orders, filter by status, and trigger specimen recollection"
        action={
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={searchQ}
              onChange={(e) => {
                setSearchQ(e.target.value);
                setWorklistPage(1);
              }}
              placeholder="Search order # / test code..."
              aria-label="Search laboratory worklist"
              className="rounded border border-slate-300 px-2.5 py-1 text-xs"
            />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setWorklistPage(1);
              }}
              aria-label="Filter worklist status"
              className="rounded border border-slate-300 px-2 py-1 text-xs"
            >
              <option value="">All Statuses</option>
              <option value="ordered">Ordered</option>
              <option value="sample_collected">Sample Collected</option>
              <option value="recollection_required">Recollection Required</option>
              <option value="draft_result">Draft Result</option>
              <option value="released">Released</option>
            </select>
          </div>
        }
      >
        {worklistQuery.isLoading ? (
          <p className="text-xs text-slate-500">Loading worklist...</p>
        ) : worklistQuery.data && worklistQuery.data.items.length > 0 ? (
          <div className="space-y-3">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Order #</th>
                    <th className="py-2 pr-3">Test</th>
                    <th className="py-2 pr-3">Priority</th>
                    <th className="py-2 pr-3">Specimen</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {worklistQuery.data.items.map((w) => (
                    <tr key={w.order_id}>
                      <td className="py-2 pr-3 font-mono text-slate-700">{w.order_number}</td>
                      <td className="py-2 pr-3 text-slate-800">
                        {w.test_code} — {w.test_name}
                      </td>
                      <td className="py-2 pr-3">
                        <StatusBadge variant={w.priority === "stat" ? "danger" : "info"}>{w.priority}</StatusBadge>
                      </td>
                      <td className="py-2 pr-3 text-slate-600">
                        {w.latest_sample_barcode
                          ? `${w.latest_sample_barcode} (Attempt #${w.collection_attempt ?? 1})`
                          : "Uncollected"}
                      </td>
                      <td className="py-2 pr-3">
                        <StatusBadge variant={w.recollection_required ? "warning" : "neutral"}>{w.order_status}</StatusBadge>
                      </td>
                      <td className="py-2">
                        {w.recollection_required && w.latest_sample_id && (
                          <button
                            type="button"
                            onClick={() => recollectMutation.mutate(w.latest_sample_id!)}
                            className="rounded border border-sky-600 px-2 py-0.5 text-[11px] font-medium text-sky-700 hover:bg-sky-50"
                          >
                            Record Recollection
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>
                Page {worklistPage} of {worklistQuery.data.total_pages} ({worklistQuery.data.total} orders)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={worklistPage <= 1}
                  onClick={() => setWorklistPage((p) => Math.max(1, p - 1))}
                  className="rounded border border-slate-300 px-2 py-0.5 disabled:opacity-50"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={worklistPage >= worklistQuery.data.total_pages}
                  onClick={() => setWorklistPage((p) => p + 1)}
                  className="rounded border border-slate-300 px-2 py-0.5 disabled:opacity-50"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        ) : (
          <EmptyState title="No matching lab orders" description="Orders, specimen barcodes, and statuses appear here." />
        )}
      </SectionCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="QC Monitoring & Westgard Rules" subtitle="1_2s warnings vs 1_3s/2_2s/R_4s/4_1s/10x rejections">
          {qcQuery.data && qcQuery.data.items.length > 0 ? (
            <div className="mb-4 space-y-2 text-xs">
              {qcQuery.data.items.map((q) => (
                <div key={q.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <div>
                    <div className="font-medium text-slate-800">
                      {q.analyzer_id} ({q.control_level}) • Obs {q.observed_value} (z={q.z_score})
                    </div>
                    {q.westgard_violations.length > 0 && (
                      <div className="text-[11px] text-rose-700">Rules: {q.westgard_violations.join(", ")}</div>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge
                      variant={q.qc_status === "rejected" ? "danger" : q.qc_status === "warning" ? "warning" : "success"}
                    >
                      {q.qc_status}
                    </StatusBadge>
                    {(q.qc_status === "rejected" || q.qc_status === "warning") && (
                      <button
                        type="button"
                        onClick={() => reviewQcMutation.mutate(q.id)}
                        className="rounded border border-emerald-600 px-2 py-0.5 text-[11px] text-emerald-700 hover:bg-emerald-50"
                      >
                        Resolve
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="mb-3 text-xs text-slate-500">No analyzer QC runs recorded yet.</p>
          )}

          <div className="border-t border-slate-100 pt-3 space-y-2.5">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="qc-test-id" className="block text-xs font-medium text-slate-700">
                  QC Test Catalog ID
                </label>
                <input
                  id="qc-test-id"
                  value={qcTestId}
                  onChange={(e) => setQcTestId(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="qc-analyzer" className="block text-xs font-medium text-slate-700">
                  Analyzer ID
                </label>
                <input
                  id="qc-analyzer"
                  value={qcAnalyzerId}
                  onChange={(e) => setQcAnalyzerId(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
            </div>
            <div className="grid grid-cols-4 gap-2">
              <div>
                <label htmlFor="qc-level" className="block text-xs font-medium text-slate-700">
                  Control Level
                </label>
                <select
                  id="qc-level"
                  value={qcLevel}
                  onChange={(e) => setQcLevel(e.target.value as "level_1" | "level_2" | "level_3")}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  <option value="level_1">Level 1</option>
                  <option value="level_2">Level 2</option>
                  <option value="level_3">Level 3</option>
                </select>
              </div>
              <div>
                <label htmlFor="qc-mean" className="block text-xs font-medium text-slate-700">
                  Mean
                </label>
                <input
                  id="qc-mean"
                  type="number"
                  step="0.01"
                  value={qcMean}
                  onChange={(e) => setQcMean(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="qc-sd" className="block text-xs font-medium text-slate-700">
                  SD
                </label>
                <input
                  id="qc-sd"
                  type="number"
                  step="0.01"
                  value={qcSd}
                  onChange={(e) => setQcSd(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="qc-observed" className="block text-xs font-medium text-slate-700">
                  Observed
                </label>
                <input
                  id="qc-observed"
                  type="number"
                  step="0.01"
                  value={qcObserved}
                  onChange={(e) => setQcObserved(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
            </div>
            <button
              type="button"
              disabled={!qcTestId || !qcObserved || recordQcMutation.isPending}
              onClick={() => recordQcMutation.mutate()}
              className="rounded-md bg-slate-800 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-slate-900 disabled:opacity-60"
            >
              Record QC Run
            </button>
          </div>
        </SectionCard>

        <SectionCard title="Critical Results & Specimen Rejection">
          {criticalQuery.data && criticalQuery.data.items.length > 0 ? (
            <div className="mb-4 space-y-2 text-xs">
              {criticalQuery.data.items.map((r) => (
                <div key={r.id} className="flex items-center justify-between rounded border border-rose-200 bg-rose-50/40 px-3 py-2">
                  <div>
                    <div className="font-medium text-slate-900">{r.value_text}</div>
                    <div className="text-[11px] text-slate-500">Order {r.lab_order_id.slice(0, 8)}...</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge variant={r.acknowledgment_status === "acknowledged" ? "success" : "danger"}>
                      {r.acknowledgment_status ?? "pending"}
                    </StatusBadge>
                    {canAcknowledgeCritical && r.acknowledgment_status !== "acknowledged" && (
                      <button
                        type="button"
                        onClick={() => ackCriticalMutation.mutate(r.id)}
                        className="rounded border border-rose-700 px-2 py-0.5 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
                      >
                        Acknowledge Critical
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="mb-3 text-xs text-slate-500">No critical laboratory values pending.</p>
          )}

          <div className="border-t border-slate-100 pt-3 space-y-2">
            <div>
              <label htmlFor="reject-sample-id" className="block text-xs font-medium text-slate-700">
                Sample ID to Reject
              </label>
              <input
                id="reject-sample-id"
                value={sampleIdInput}
                onChange={(e) => setSampleIdInput(e.target.value)}
                placeholder="Specimen UUID"
                className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
            <div>
              <label htmlFor="reject-reason" className="block text-xs font-medium text-slate-700">
                Rejection Reason
              </label>
              <input
                id="reject-reason"
                value={rejectionReason}
                onChange={(e) => setRejectionReason(e.target.value)}
                placeholder="Hemolyzed specimen / QNS / unlabeled tube"
                className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
            <button
              type="button"
              disabled={!sampleIdInput || !rejectionReason || rejectSampleMutation.isPending}
              onClick={() => rejectSampleMutation.mutate()}
              className="rounded-md bg-rose-700 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-rose-800 disabled:opacity-60"
            >
              Reject Specimen & Request Recollection
            </button>
          </div>
        </SectionCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Enter Draft Lab Result">
          <div className="space-y-3">
            <div>
              <label htmlFor="lab-order-id" className="block text-xs font-medium text-slate-700">
                Lab Order ID
              </label>
              <input
                id="lab-order-id"
                value={orderId}
                onChange={(e) => setOrderId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                placeholder="Order UUID"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="lab-value-numeric" className="block text-xs font-medium text-slate-700">
                  Numeric Value
                </label>
                <input
                  id="lab-value-numeric"
                  type="number"
                  step="0.01"
                  value={valueNumeric}
                  onChange={(e) => setValueNumeric(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="lab-value-text" className="block text-xs font-medium text-slate-700">
                  Display Value
                </label>
                <input
                  id="lab-value-text"
                  value={valueText}
                  onChange={(e) => setValueText(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  placeholder="e.g. 4.8 mmol/L"
                />
              </div>
            </div>
            <button
              type="button"
              onClick={() => enterResult.mutate()}
              disabled={!orderId || !valueText || enterResult.isPending}
              className="w-full rounded-md bg-sky-700 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
            >
              Save Draft Result
            </button>
          </div>
        </SectionCard>

        <SectionCard title="Released Patient Lab Reports">
          {!patientId ? (
            <EmptyState
              title="Enter Patient UUID"
              description="Only verified and released clinical reports are displayed to clinicians and patients."
            />
          ) : reportsQuery.isLoading ? (
            <p className="text-xs text-slate-500">Loading released reports...</p>
          ) : !reportsQuery.data || reportsQuery.data.length === 0 ? (
            <EmptyState title="No released reports" description="Draft results remain hidden until verified and released." />
          ) : (
            <ul className="space-y-2 text-xs">
              {reportsQuery.data.map((r) => (
                <li key={r.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                  <span>{r.value_text}</span>
                  <StatusBadge variant={r.is_critical ? "danger" : r.is_abnormal ? "warning" : "success"}>
                    {r.is_critical ? "CRITICAL" : r.result_status}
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

export function PharmacyPortalPage() {
  const { accessToken } = useAuth();
  const [prescriptionId, setPrescriptionId] = useState("");
  const [medicineId, setMedicineId] = useState("");
  const [quantity, setQuantity] = useState("10");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const inventorySummaryQuery = useQuery({
    queryKey: ["pharmacy-inventory-summary"],
    queryFn: () =>
      apiRequest<{
        total_skus: number;
        total_unexpired_units: number;
        expired_units_at_risk: number;
        low_stock_sku_count: number;
      }>("/pharmacy/inventory/summary?within_days=30", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const lowStockQuery = useQuery({
    queryKey: ["pharmacy-low-stock"],
    queryFn: () =>
      apiRequest<Array<{ medicine_id: string; sku: string; brand_name: string; unexpired_quantity: number; deficit: number }>>(
        "/pharmacy/inventory/low-stock",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  const expiringQuery = useQuery({
    queryKey: ["expiring-batches"],
    queryFn: () =>
      apiRequest<Array<{ id: string; batch_number: string; expiry_date: string; quantity_available: number }>>(
        "/pharmacy/batches/expiring?within_days=45",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  const dispenseMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ dispense_number: string; total_amount: number }>("/pharmacy/dispense", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          prescription_id: prescriptionId,
          medicine_id: medicineId,
          quantity: Number(quantity),
        }),
      }),
    onSuccess: (d) => setStatusMsg(`Dispensed ${d.dispense_number} (Total: ${d.total_amount}).`),
    onError: (err) => setStatusMsg(err instanceof ApiClientError ? err.message : "Dispense blocked."),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Pharmacy Operations & FEFO Dispensing</h1>
        <p className="text-xs text-slate-500">
          Verified-prescription dispensing with First-Expired-First-Out batch selection and expiry alerts
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Formulary SKUs" value={inventorySummaryQuery.data?.total_skus ?? 0} tone="info" />
        <MetricCard
          label="Unexpired Units"
          value={inventorySummaryQuery.data?.total_unexpired_units ?? 0}
          tone="success"
        />
        <MetricCard
          label="Low-Stock SKUs"
          value={inventorySummaryQuery.data?.low_stock_sku_count ?? 0}
          tone={(inventorySummaryQuery.data?.low_stock_sku_count ?? 0) > 0 ? "warning" : "success"}
        />
        <MetricCard
          label="Expired Units at Risk"
          value={inventorySummaryQuery.data?.expired_units_at_risk ?? 0}
          tone={(inventorySummaryQuery.data?.expired_units_at_risk ?? 0) > 0 ? "danger" : "neutral"}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Dispense Verified Prescription">
          {statusMsg && (
            <div className="mb-3 rounded border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
              {statusMsg}
            </div>
          )}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Prescription ID</label>
              <input
                value={prescriptionId}
                onChange={(e) => setPrescriptionId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-medium text-slate-700">Medicine ID</label>
                <input
                  value={medicineId}
                  onChange={(e) => setMedicineId(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Quantity</label>
                <input
                  type="number"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
            </div>
            <button
              type="button"
              onClick={() => dispenseMutation.mutate()}
              disabled={!prescriptionId || !medicineId || dispenseMutation.isPending}
              className="w-full rounded-md bg-sky-700 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
            >
              Execute FEFO Dispense
            </button>
          </div>
        </SectionCard>

        <SectionCard title="Near-Expiry Batch Alerts (45 Days)">
          {!expiringQuery.data || expiringQuery.data.length === 0 ? (
            <EmptyState title="No near-expiry batches" description="Batches expiring within 45 days will appear here." />
          ) : (
            <ul className="space-y-2 text-xs">
              {expiringQuery.data.map((b) => (
                <li key={b.id} className="flex items-center justify-between rounded border border-amber-200 bg-amber-50/60 px-3 py-2">
                  <span className="font-mono">{b.batch_number}</span>
                  <span>Qty {b.quantity_available} &middot; Exp {b.expiry_date}</span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>

      <SectionCard title="Low-Stock Reorder Alerts">
        {!lowStockQuery.data || lowStockQuery.data.length === 0 ? (
          <EmptyState title="Stock levels healthy" description="Medicines below reorder level will appear here." />
        ) : (
          <ul className="space-y-2 text-xs">
            {lowStockQuery.data.map((item) => (
              <li key={item.medicine_id} className="flex items-center justify-between rounded border border-rose-200 bg-rose-50/60 px-3 py-2">
                <span className="font-medium">{item.brand_name} ({item.sku})</span>
                <span>Available {item.unexpired_quantity} &middot; Deficit {item.deficit}</span>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}

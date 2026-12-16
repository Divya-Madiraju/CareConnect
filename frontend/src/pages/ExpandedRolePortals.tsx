import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface RadiologyAnalytics {
  total_orders: number;
  status_breakdown: Record<string, number>;
  pending_examinations: number;
  pending_verification_count: number;
  average_turnaround_minutes: number | null;
  critical_findings_total: number;
  critical_findings_pending: number;
  critical_acknowledgment_rate_pct: number;
}

interface ModalityItem {
  id: string;
  modality_code: string;
  name: string;
  modality_type: string;
  location: string;
  operational_status: string;
  is_available: boolean;
  maintenance_status: string;
  ae_title: string | null;
}

interface WorklistOrderItem {
  id: string;
  order_number: string;
  patient_id: string;
  modality: string;
  body_part: string;
  clinical_indication: string;
  status: string;
  assigned_radiologist_id: string | null;
  verified_at: string | null;
}

interface ReportVersionItem {
  id: string;
  version_number: number;
  report_stage: string;
  findings: string;
  impression: string | null;
  addendum_reason: string | null;
  verified_at: string | null;
}

interface CriticalFindingItem {
  id: string;
  imaging_order_id: string;
  finding_classification: string;
  criticality_reason: string;
  escalation_status: string;
  acknowledgment_status: string;
  escalated_at: string;
}

interface PacsBundle {
  imaging_order_id: string;
  pacs_mode: string;
  studies: Array<{
    id: string;
    study_instance_uid: string;
    accession_number: string;
    modality_type: string;
    study_description: string;
    pacs_ae_title: string;
    integration_status: string;
    series: Array<{
      id: string;
      series_instance_uid: string;
      series_number: number;
      instances: Array<{ id: string; sop_instance_uid: string; instance_number: number }>;
    }>;
  }>;
}

export function RadiologyPortalPage() {
  const { accessToken, profile } = useAuth();
  const queryClient = useQueryClient();

  const [orderId, setOrderId] = useState("");
  const [findings, setFindings] = useState("");
  const [impression, setImpression] = useState("");
  const [technique, setTechnique] = useState("");
  const [addendumReason, setAddendumReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const [searchQ, setSearchQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [modalityFilter, setModalityFilter] = useState("");
  const [worklistPage, setWorklistPage] = useState(1);

  const [modCode, setModCode] = useState("");
  const [modName, setModName] = useState("");
  const [modType, setModType] = useState<"XRAY" | "CT" | "MRI" | "US">("CT");
  const [modLocation, setModLocation] = useState("");
  const [availableModalitiesOnly, setAvailableModalitiesOnly] = useState(false);

  const analyticsQuery = useQuery({
    queryKey: ["ris-analytics"],
    queryFn: () => apiRequest<RadiologyAnalytics>("/enterprise/radiology/analytics", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const modalitiesQuery = useQuery({
    queryKey: ["ris-modalities"],
    queryFn: () => apiRequest<ModalityItem[]>("/enterprise/radiology/modalities", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const worklistQuery = useQuery({
    queryKey: ["ris-worklist", searchQ, statusFilter, modalityFilter, worklistPage],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(worklistPage), page_size: "10" });
      if (searchQ.trim()) params.set("q", searchQ.trim());
      if (statusFilter) params.set("status_filter", statusFilter);
      if (modalityFilter) params.set("modality", modalityFilter);
      return apiRequest<{ items: WorklistOrderItem[]; total: number; total_pages: number }>(
        `/enterprise/radiology/worklist?${params.toString()}`,
        { token: accessToken }
      );
    },
    enabled: Boolean(accessToken),
  });

  const reportHistoryQuery = useQuery({
    queryKey: ["ris-report-history", orderId],
    queryFn: () =>
      apiRequest<ReportVersionItem[]>(`/enterprise/radiology/orders/${orderId}/reports/history`, { token: accessToken }),
    enabled: Boolean(accessToken && orderId.length > 8),
  });

  const pacsQuery = useQuery({
    queryKey: ["ris-pacs-bundle", orderId],
    queryFn: () => apiRequest<PacsBundle>(`/enterprise/radiology/pacs/orders/${orderId}`, { token: accessToken }),
    enabled: Boolean(accessToken && orderId.length > 8),
  });

  const criticalQuery = useQuery({
    queryKey: ["ris-critical-findings"],
    queryFn: () => apiRequest<CriticalFindingItem[]>("/enterprise/radiology/critical-findings", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const invalidateRis = () => {
    queryClient.invalidateQueries({ queryKey: ["ris-analytics"] });
    queryClient.invalidateQueries({ queryKey: ["ris-modalities"] });
    queryClient.invalidateQueries({ queryKey: ["ris-worklist"] });
    queryClient.invalidateQueries({ queryKey: ["ris-report-history"] });
    queryClient.invalidateQueries({ queryKey: ["ris-pacs-bundle"] });
    queryClient.invalidateQueries({ queryKey: ["ris-critical-findings"] });
  };

  const registerModalityMutation = useMutation({
    mutationFn: () =>
      apiRequest<ModalityItem>("/enterprise/radiology/modalities", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          modality_code: modCode,
          name: modName,
          modality_type: modType,
          location: modLocation,
          operational_status: "active",
          is_available: true,
          maintenance_status: "none",
        }),
      }),
    onSuccess: (m) => {
      setMsg(`Registered modality ${m.modality_code} (${m.modality_type}).`);
      setModCode("");
      setModName("");
      setModLocation("");
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Unable to register modality."),
  });

  const toggleMaintenanceMutation = useMutation({
    mutationFn: (m: ModalityItem) =>
      apiRequest<ModalityItem>(`/enterprise/radiology/modalities/${m.id}/status`, {
        method: "PATCH",
        token: accessToken,
        body: JSON.stringify({
          operational_status: "active",
          is_available: m.maintenance_status !== "none",
          maintenance_status: m.maintenance_status === "none" ? "in_maintenance" : "none",
        }),
      }),
    onSuccess: (m) => {
      setMsg(`Updated ${m.modality_code} maintenance state to '${m.maintenance_status}'.`);
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Unable to update modality status."),
  });

  const acquireOrderMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/enterprise/radiology/orders/${id}/transition`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ target_status: "acquired", notes: "Image acquisition completed" }),
      }),
    onSuccess: () => {
      setMsg("Examination marked acquired.");
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Invalid transition or permission."),
  });

  const prelimMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/enterprise/radiology/orders/${orderId}/reports/preliminary`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          examination_technique: technique || null,
          findings,
          impression: impression || null,
        }),
      }),
    onSuccess: () => {
      setMsg("Preliminary radiology report saved.");
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Unable to save preliminary report."),
  });

  const verifyMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ version_number: number; report_stage: string }>(
        `/enterprise/radiology/orders/${orderId}/reports/verify`,
        {
          method: "POST",
          token: accessToken,
          body: JSON.stringify({
            examination_technique: technique || null,
            findings,
            impression: impression || findings,
          }),
        }
      ),
    onSuccess: (res) => {
      setMsg(`Verified final report (v${res.version_number}).`);
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Unable to verify report."),
  });

  const addendumMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ version_number: number }>(`/enterprise/radiology/orders/${orderId}/reports/addendum`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          addendum_reason: addendumReason,
          findings,
          impression: impression || null,
        }),
      }),
    onSuccess: (res) => {
      setMsg(`Issued formal addendum (v${res.version_number}).`);
      setAddendumReason("");
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Unable to issue addendum."),
  });

  const ackFindingMutation = useMutation({
    mutationFn: (findingId: string) =>
      apiRequest(`/enterprise/radiology/critical-findings/${findingId}/acknowledge`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ acknowledgment_notes: "Clinician reviewed critical imaging finding." }),
      }),
    onSuccess: () => {
      setMsg("Critical imaging finding acknowledged.");
      invalidateRis();
    },
    onError: (err) => setMsg(err instanceof ApiClientError ? err.message : "Only clinicians can acknowledge critical findings."),
  });

  const kpi = analyticsQuery.data;
  const isRadiologistRole = profile?.role === "radiologist" || profile?.role === "super_admin";
  const isClinicianAckRole =
    profile?.role === "doctor" || profile?.role === "emergency_clinician" || profile?.role === "super_admin";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Radiology & Medical Imaging Workbench</h1>
        <p className="text-xs text-slate-500">
          RIS modality scheduling, radiologist worklist, structured immutable reporting, PACS metadata & critical escalations
        </p>
      </div>

      {msg && (
        <div role="status" className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          {msg}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Total Imaging Orders</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">{kpi?.total_orders ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Pending / Scheduled</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">
            {kpi?.pending_examinations ?? 0} / {kpi?.status_breakdown?.scheduled ?? 0}
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Awaiting Verification</div>
          <div className="mt-1 text-lg font-semibold text-amber-700">{kpi?.pending_verification_count ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Critical Findings Pending</div>
          <div className="mt-1 text-lg font-semibold text-rose-700">{kpi?.critical_findings_pending ?? 0}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            Ack Rate: {kpi?.critical_acknowledgment_rate_pct ?? 0}%
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-xs text-slate-500">Avg Turnaround (min)</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">
            {kpi?.average_turnaround_minutes != null ? `${kpi.average_turnaround_minutes}m` : "—"}
          </div>
        </div>
      </div>

      <SectionCard
        title="Radiologist & Modality Worklist"
        subtitle="Filter exams, transition acquisition state, and select order for reporting or PACS inspection"
        action={
          <div className="flex flex-wrap gap-2">
            <input
              value={searchQ}
              onChange={(e) => {
                setSearchQ(e.target.value);
                setWorklistPage(1);
              }}
              placeholder="Search order # / anatomy..."
              aria-label="Search radiology worklist"
              className="rounded border border-slate-300 px-2.5 py-1 text-xs"
            />
            <select
              value={modalityFilter}
              onChange={(e) => {
                setModalityFilter(e.target.value);
                setWorklistPage(1);
              }}
              aria-label="Filter radiology modality"
              className="rounded border border-slate-300 px-2 py-1 text-xs"
            >
              <option value="">All Modalities</option>
              <option value="XRAY">XRAY</option>
              <option value="CT">CT</option>
              <option value="MRI">MRI</option>
              <option value="US">US</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setWorklistPage(1);
              }}
              aria-label="Filter radiology status"
              className="rounded border border-slate-300 px-2 py-1 text-xs"
            >
              <option value="">All States</option>
              <option value="ordered">Ordered</option>
              <option value="scheduled">Scheduled</option>
              <option value="acquired">Acquired</option>
              <option value="preliminary">Preliminary</option>
              <option value="verified">Verified</option>
              <option value="addendum">Addendum</option>
            </select>
          </div>
        }
      >
        {worklistQuery.data && worklistQuery.data.items.length > 0 ? (
          <div className="space-y-3">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Order #</th>
                    <th className="py-2 pr-3">Modality / Region</th>
                    <th className="py-2 pr-3">Indication</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {worklistQuery.data.items.map((w) => (
                    <tr key={w.id}>
                      <td className="py-2 pr-3 font-mono text-slate-700">{w.order_number}</td>
                      <td className="py-2 pr-3 text-slate-800">
                        {w.modality} — {w.body_part}
                      </td>
                      <td className="py-2 pr-3 text-slate-600">{w.clinical_indication}</td>
                      <td className="py-2 pr-3">
                        <StatusBadge
                          variant={
                            w.status === "verified" || w.status === "addendum"
                              ? "success"
                              : w.status === "preliminary"
                              ? "warning"
                              : "info"
                          }
                        >
                          {w.status}
                        </StatusBadge>
                      </td>
                      <td className="py-2 flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          onClick={() => setOrderId(w.id)}
                          className="rounded border border-slate-300 px-2 py-0.5 text-[11px] hover:bg-slate-50"
                        >
                          Open
                        </button>
                        {(w.status === "ordered" || w.status === "scheduled") && (
                          <button
                            type="button"
                            onClick={() => acquireOrderMutation.mutate(w.id)}
                            className="rounded border border-sky-600 px-2 py-0.5 text-[11px] text-sky-700 hover:bg-sky-50"
                          >
                            Mark Acquired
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
          <EmptyState title="No imaging orders match filter" description="Ordered CT, MRI, X-Ray, and Ultrasound studies appear here." />
        )}
      </SectionCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Structured Radiology Reporting & Addenda">
          <div className="space-y-3">
            <div>
              <label htmlFor="ris-order-id" className="block text-xs font-medium text-slate-700">
                Radiology Order ID
              </label>
              <input
                id="ris-order-id"
                value={orderId}
                onChange={(e) => setOrderId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="ris-technique" className="block text-xs font-medium text-slate-700">
                  Examination Technique
                </label>
                <input
                  id="ris-technique"
                  value={technique}
                  onChange={(e) => setTechnique(e.target.value)}
                  placeholder="Helical CT without contrast"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                />
              </div>
              <div>
                <label htmlFor="ris-impression" className="block text-xs font-medium text-slate-700">
                  Impression
                </label>
                <input
                  id="ris-impression"
                  value={impression}
                  onChange={(e) => setImpression(e.target.value)}
                  placeholder="Key diagnostic summary"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                />
              </div>
            </div>
            <div>
              <label htmlFor="ris-findings" className="block text-xs font-medium text-slate-700">
                Diagnostic Findings
              </label>
              <textarea
                id="ris-findings"
                rows={3}
                value={findings}
                onChange={(e) => setFindings(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => prelimMutation.mutate()}
                disabled={!orderId || !findings || prelimMutation.isPending}
                className="rounded-md bg-slate-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                Save Preliminary Report
              </button>
              {isRadiologistRole && (
                <button
                  type="button"
                  onClick={() => verifyMutation.mutate()}
                  disabled={!orderId || !findings || verifyMutation.isPending}
                  className="rounded-md bg-sky-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-800 disabled:opacity-60"
                >
                  Sign & Verify Final Report
                </button>
              )}
            </div>

            {isRadiologistRole && (
              <div className="border-t border-slate-100 pt-3 flex items-end gap-2">
                <div className="flex-1">
                  <label htmlFor="ris-addendum-reason" className="block text-xs font-medium text-slate-700">
                    Addendum Reason (Post-Verification Only)
                  </label>
                  <input
                    id="ris-addendum-reason"
                    value={addendumReason}
                    onChange={(e) => setAddendumReason(e.target.value)}
                    placeholder="Additional clinical comparison"
                    className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                  />
                </div>
                <button
                  type="button"
                  disabled={!orderId || !findings || !addendumReason || addendumMutation.isPending}
                  onClick={() => addendumMutation.mutate()}
                  className="rounded-md border border-sky-700 px-3 py-1.5 text-xs font-medium text-sky-800 hover:bg-sky-50 disabled:opacity-50"
                >
                  Issue Addendum
                </button>
              </div>
            )}

            {reportHistoryQuery.data && reportHistoryQuery.data.length > 0 && (
              <div className="border-t border-slate-100 pt-3 space-y-1.5 text-xs">
                <div className="font-medium text-slate-700">Report Version History</div>
                {reportHistoryQuery.data.map((rv) => (
                  <div key={rv.id} className="rounded border border-slate-200 px-2.5 py-1.5">
                    <div className="flex justify-between font-medium">
                      <span>
                        v{rv.version_number} ({rv.report_stage.toUpperCase()})
                      </span>
                      <span className="text-slate-500">{rv.impression ?? ""}</span>
                    </div>
                    <div className="text-slate-600">{rv.findings}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </SectionCard>

        <SectionCard title="Critical Findings & PACS Metadata Inspector">
          <div className="space-y-4">
            <div>
              <div className="mb-2 text-xs font-medium text-slate-700">Critical Imaging Findings Queue</div>
              {criticalQuery.data && criticalQuery.data.length > 0 ? (
                <div className="space-y-2 text-xs">
                  {criticalQuery.data.map((cf) => (
                    <div key={cf.id} className="flex items-center justify-between rounded border border-rose-200 bg-rose-50/40 px-3 py-2">
                      <div>
                        <div className="font-medium text-slate-900">{cf.finding_classification}</div>
                        <div className="text-slate-600">{cf.criticality_reason}</div>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge variant={cf.acknowledgment_status === "acknowledged" ? "success" : "danger"}>
                          {cf.acknowledgment_status}
                        </StatusBadge>
                        {isClinicianAckRole && cf.acknowledgment_status !== "acknowledged" && (
                          <button
                            type="button"
                            onClick={() => ackFindingMutation.mutate(cf.id)}
                            className="rounded border border-rose-700 px-2 py-0.5 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
                          >
                            Acknowledge Finding
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500">No critical imaging escalations recorded.</p>
              )}
            </div>

            <div className="border-t border-slate-100 pt-3">
              <div className="mb-2 text-xs font-medium text-slate-700">PACS / DICOM Metadata (Sandbox Inspector)</div>
              {!orderId ? (
                <p className="text-xs text-slate-500">Enter or open a Radiology Order ID to inspect linked DICOM studies.</p>
              ) : pacsQuery.data && pacsQuery.data.studies.length > 0 ? (
                <div className="space-y-2 text-xs">
                  {pacsQuery.data.studies.map((st) => (
                    <div key={st.id} className="rounded border border-slate-200 p-2.5">
                      <div className="font-mono text-[11px] text-slate-800">Study UID: {st.study_instance_uid}</div>
                      <div className="text-slate-600">
                        Acc #{st.accession_number} • AE {st.pacs_ae_title} • Series: {st.series.length}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500">No PACS study metadata linked to this order.</p>
              )}
            </div>
          </div>
        </SectionCard>
      </div>

      <SectionCard
        title="Modality Inventory & Maintenance Control"
        subtitle="Blocks overlapping schedules and offline units"
        action={
          <label className="flex items-center gap-1.5 text-xs text-slate-700">
            <input
              type="checkbox"
              aria-label="Available modalities only"
              checked={availableModalitiesOnly}
              onChange={(e) => setAvailableModalitiesOnly(e.target.checked)}
            />
            Available only
          </label>
        }
      >
        <div className="grid gap-6 lg:grid-cols-2">
          <div>
            {modalitiesQuery.data && modalitiesQuery.data.length > 0 ? (
              <div className="space-y-2 text-xs">
                {modalitiesQuery.data
                  .filter((m) => !availableModalitiesOnly || (m.is_available && m.maintenance_status === "none"))
                  .map((m) => (
                  <div key={m.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2">
                    <div>
                      <div className="font-medium text-slate-800">
                        {m.modality_code} — {m.name} ({m.modality_type})
                      </div>
                      <div className="text-slate-500">Location: {m.location}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge variant={m.is_available && m.maintenance_status === "none" ? "success" : "warning"}>
                        {m.maintenance_status === "none" ? "available" : m.maintenance_status}
                      </StatusBadge>
                      <button
                        type="button"
                        onClick={() => toggleMaintenanceMutation.mutate(m)}
                        className="rounded border border-slate-300 px-2 py-0.5 text-[11px] hover:bg-slate-50"
                      >
                        {m.maintenance_status === "none" ? "Set Maintenance" : "Activate"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="No modalities registered" description="Register X-Ray, CT, MRI, and Ultrasound units." />
            )}
          </div>

          <div className="space-y-2.5">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="mod-code" className="block text-xs font-medium text-slate-700">
                  Modality Code
                </label>
                <input
                  id="mod-code"
                  value={modCode}
                  onChange={(e) => setModCode(e.target.value)}
                  placeholder="CT-SUITE-1"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="mod-type" className="block text-xs font-medium text-slate-700">
                  Modality Type
                </label>
                <select
                  id="mod-type"
                  value={modType}
                  onChange={(e) => setModType(e.target.value as "XRAY" | "CT" | "MRI" | "US")}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  <option value="XRAY">XRAY</option>
                  <option value="CT">CT</option>
                  <option value="MRI">MRI</option>
                  <option value="US">US</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="mod-name" className="block text-xs font-medium text-slate-700">
                  Modality Name
                </label>
                <input
                  id="mod-name"
                  value={modName}
                  onChange={(e) => setModName(e.target.value)}
                  placeholder="128-Slice CT Scanner"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="mod-location" className="block text-xs font-medium text-slate-700">
                  Location
                </label>
                <input
                  id="mod-location"
                  value={modLocation}
                  onChange={(e) => setModLocation(e.target.value)}
                  placeholder="Imaging Wing B1"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
            </div>
            <button
              type="button"
              disabled={!modCode || !modName || !modLocation || registerModalityMutation.isPending}
              onClick={() => registerModalityMutation.mutate()}
              className="rounded-md bg-slate-800 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-slate-900 disabled:opacity-60"
            >
              Register Imaging Modality
            </button>
          </div>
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

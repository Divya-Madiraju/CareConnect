import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface LabReportItem {
  id: string;
  lab_order_id: string;
  value_text: string;
  is_abnormal: boolean;
  is_critical: boolean;
  result_status: string;
}

export function LabPortalPage() {
  const { accessToken } = useAuth();
  const [patientId, setPatientId] = useState("");
  const [orderId, setOrderId] = useState("");
  const [valueNumeric, setValueNumeric] = useState("");
  const [valueText, setValueText] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const reportsQuery = useQuery({
    queryKey: ["lab-reports", patientId],
    queryFn: () => apiRequest<LabReportItem[]>(`/lab/patients/${patientId}/reports`, { token: accessToken }),
    enabled: Boolean(accessToken && patientId.length > 8),
  });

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
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to enter result."),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Laboratory Information Management (LIMS)</h1>
          <p className="text-xs text-slate-500">
            Draft vs verified/released report isolation and automated critical value escalation
          </p>
        </div>
        <input
          value={patientId}
          onChange={(e) => setPatientId(e.target.value)}
          placeholder="Patient UUID for released reports..."
          className="w-72 rounded-md border border-slate-300 px-3 py-1.5 text-xs"
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Enter Draft Lab Result">
          {feedback && (
            <div className="mb-3 rounded border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
              {feedback}
            </div>
          )}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Lab Order ID</label>
              <input
                value={orderId}
                onChange={(e) => setOrderId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                placeholder="Order UUID"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-medium text-slate-700">Numeric Value</label>
                <input
                  type="number"
                  step="0.01"
                  value={valueNumeric}
                  onChange={(e) => setValueNumeric(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Display Value</label>
                <input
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
    </div>
  );
}

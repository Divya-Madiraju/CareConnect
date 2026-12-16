import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { AdvisoryNotice, EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface News2Score {
  total_score: number;
  risk_band: "low" | "low_medium" | "medium" | "high";
  advisory_note: string;
}

interface SafetyPreviewResult {
  is_pediatric: boolean;
  blocking_count: number;
  warnings: Array<{ warning_type: string; severity: string; message: string }>;
}

interface LongitudinalRecord {
  patient_id: string;
  encounters: Array<{ id: string; encounter_number: string; status: string; chief_complaint: string | null }>;
  current_notes: Array<{ id: string; version_number: number; note_type: string; content: string; is_signed: boolean }>;
  allergies: Array<{ id: string; substance: string; severity: string }>;
  conditions: Array<{ id: string; icd10_code: string | null; description: string }>;
  vitals: Array<{ id: string; temperature_c: number | null; heart_rate_bpm: number | null; spo2_percent: number | null }>;
}

export function ClinicalWorkspacePage() {
  const { accessToken } = useAuth();
  const [patientId, setPatientId] = useState("");
  const [medName, setMedName] = useState("");
  const [genericName, setGenericName] = useState("");
  const [dosageDisplay, setDosageDisplay] = useState("500mg");
  const [rxStatus, setRxStatus] = useState<string | null>(null);
  const [previewWarnings, setPreviewWarnings] = useState<SafetyPreviewResult | null>(null);

  const recordQuery = useQuery({
    queryKey: ["ehr-record", patientId],
    queryFn: () => apiRequest<LongitudinalRecord>(`/ehr/patients/${patientId}/record`, { token: accessToken }),
    enabled: Boolean(accessToken && patientId.length > 8),
  });

  const news2Query = useQuery({
    queryKey: ["ehr-news2", patientId],
    queryFn: () => apiRequest<News2Score>(`/ehr/patients/${patientId}/news2`, { token: accessToken }),
    enabled: Boolean(accessToken && patientId.length > 8),
  });

  const safetyPreviewMutation = useMutation({
    mutationFn: () =>
      apiRequest<SafetyPreviewResult>("/prescriptions/safety-preview", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          patient_id: patientId,
          items: [
            {
              medication_name: medName,
              generic_name: genericName,
              dosage_display: dosageDisplay,
              frequency: "BID",
              duration_days: 5,
              quantity: 10,
            },
          ],
        }),
      }),
    onSuccess: (res) => setPreviewWarnings(res),
  });

  const prescribeMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ prescription_number: string; warnings: Array<{ message: string }> }>("/prescriptions", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          patient_id: patientId,
          items: [
            {
              medication_name: medName,
              generic_name: genericName,
              dosage_display: dosageDisplay,
              frequency: "BID",
              duration_days: 5,
              quantity: 10,
            },
          ],
        }),
      }),
    onSuccess: (res) => {
      setRxStatus(`Issued ${res.prescription_number} (${res.warnings.length} advisory alert(s)).`);
    },
    onError: (err) => {
      setRxStatus(err instanceof ApiClientError ? err.message : "Prescription error.");
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Doctor Consultation & EHR Workspace</h1>
          <p className="text-xs text-slate-500">
            Versioned clinical notes, patient allergies, conditions, vitals, and safety-checked prescribing
          </p>
        </div>
        <input
          value={patientId}
          onChange={(e) => setPatientId(e.target.value)}
          placeholder="Enter Patient UUID to load EHR..."
          className="w-72 rounded-md border border-slate-300 px-3 py-1.5 text-xs"
        />
      </div>

      {!patientId ? (
        <EmptyState
          title="Select a Patient Record"
          description="Enter a Patient UUID above to review allergies, active conditions, vitals, versioned notes, and prescribe medications."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <SectionCard
            title="Longitudinal EHR Summary"
            action={
              news2Query.data && (
                <StatusBadge
                  variant={
                    news2Query.data.risk_band === "high"
                      ? "danger"
                      : news2Query.data.risk_band === "medium"
                        ? "warning"
                        : "success"
                  }
                >
                  NEWS2: {news2Query.data.total_score} ({news2Query.data.risk_band})
                </StatusBadge>
              )
            }
          >
            {recordQuery.isLoading ? (
              <p className="text-xs text-slate-500">Loading patient clinical chart...</p>
            ) : recordQuery.data ? (
              <div className="space-y-4 text-xs">
                <div>
                  <p className="font-semibold text-slate-800">Active Allergies</p>
                  <div className="mt-1 flex flex-wrap gap-1.5">
                    {recordQuery.data.allergies.length === 0 ? (
                      <span className="text-slate-500">No recorded allergies</span>
                    ) : (
                      recordQuery.data.allergies.map((a) => (
                        <StatusBadge key={a.id} variant="danger">
                          {a.substance} ({a.severity})
                        </StatusBadge>
                      ))
                    )}
                  </div>
                </div>
                <div>
                  <p className="font-semibold text-slate-800">Conditions & Problem List</p>
                  <ul className="mt-1 list-disc pl-4 text-slate-700">
                    {recordQuery.data.conditions.map((c) => (
                      <li key={c.id}>
                        {c.icd10_code ? `[${c.icd10_code}] ` : ""}
                        {c.description}
                      </li>
                    ))}
                  </ul>
                </div>
                <div>
                  <p className="font-semibold text-slate-800">Latest Clinical Notes</p>
                  {recordQuery.data.current_notes.map((n) => (
                    <div key={n.id} className="mt-1 rounded border border-slate-200 bg-slate-50 p-2">
                      <span className="font-medium">
                        {n.note_type.toUpperCase()} v{n.version_number}
                      </span>
                      <p className="mt-1 text-slate-700">{n.content}</p>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-xs text-rose-600">Unable to load EHR chart for the supplied Patient ID.</p>
            )}
          </SectionCard>

          <SectionCard title="Issue Digital Prescription">
            {rxStatus && (
              <div className="mb-3 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                {rxStatus}
              </div>
            )}
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Medication Name</label>
                <input
                  value={medName}
                  onChange={(e) => setMedName(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  placeholder="e.g., Paracetamol 500mg"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Generic Name</label>
                  <input
                    value={genericName}
                    onChange={(e) => setGenericName(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    placeholder="acetaminophen"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Dosage</label>
                  <input
                    value={dosageDisplay}
                    onChange={(e) => setDosageDisplay(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => safetyPreviewMutation.mutate()}
                  disabled={!medName || !genericName || safetyPreviewMutation.isPending}
                  className="flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  Preview Safety
                </button>
                <button
                  type="button"
                  onClick={() => prescribeMutation.mutate()}
                  disabled={!medName || !genericName || prescribeMutation.isPending}
                  className="flex-1 rounded-md bg-sky-700 px-3 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
                >
                  Run Safety Checks & Issue Prescription
                </button>
              </div>
              {previewWarnings && (
                <AdvisoryNotice
                  title={`Safety Preview: ${previewWarnings.warnings.length} alert(s)${previewWarnings.is_pediatric ? " · Pediatric patient" : ""}`}
                  message={
                    previewWarnings.warnings.length === 0
                      ? "No allergy, duplicate, or interaction warnings detected."
                      : previewWarnings.warnings.map((w) => w.message).join(" | ")
                  }
                />
              )}
            </div>
          </SectionCard>
        </div>
      )}
    </div>
  );
}

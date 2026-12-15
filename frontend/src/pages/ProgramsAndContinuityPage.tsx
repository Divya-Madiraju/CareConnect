import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface ClinicalTrialItem {
  id: string;
  study_code: string;
  title: string;
  phase: string;
  therapeutic_area: string;
  irb_approval_number: string;
  status: string;
  target_enrollment: number;
}

interface PreventiveProgramItem {
  id: string;
  program_code: string;
  name: string;
  screening_category: string;
  recommended_interval_days: number;
  is_active: boolean;
}

interface ClinicalProtocolItem {
  id: string;
  protocol_code: string;
  title: string;
  specialty: string;
  evidence_grade: string;
  approval_status: string;
}

export function ProgramsAndContinuityPage() {
  const { accessToken, profile } = useAuth();
  const queryClient = useQueryClient();

  const [studyCode, setStudyCode] = useState("");
  const [studyTitle, setStudyTitle] = useState("");
  const [therapeuticArea, setTherapeuticArea] = useState("");
  const [irbNumber, setIrbNumber] = useState("");

  const [protocolCode, setProtocolCode] = useState("");
  const [protocolTitle, setProtocolTitle] = useState("");
  const [protocolSpecialty, setProtocolSpecialty] = useState("");
  const [protocolStepsText, setProtocolStepsText] = useState("");

  const [feedback, setFeedback] = useState<string | null>(null);

  const trialsQuery = useQuery({
    queryKey: ["programs-trials"],
    queryFn: () => apiRequest<ClinicalTrialItem[]>("/programs/trials", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const preventiveQuery = useQuery({
    queryKey: ["programs-preventive"],
    queryFn: () => apiRequest<PreventiveProgramItem[]>("/programs/preventive", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const protocolsQuery = useQuery({
    queryKey: ["continuity-protocols"],
    queryFn: () => apiRequest<ClinicalProtocolItem[]>("/continuity/protocols", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const createTrialMutation = useMutation({
    mutationFn: () =>
      apiRequest<ClinicalTrialItem>("/programs/trials", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          study_code: studyCode,
          title: studyTitle,
          phase: "observational",
          therapeutic_area: therapeuticArea || "Internal Medicine",
          sponsor_name: "CareConnect Clinical Research Center",
          irb_approval_number: irbNumber,
          status: "recruiting",
          target_enrollment: 100,
        }),
      }),
    onSuccess: (res) => {
      setFeedback(`Clinical trial ${res.study_code} registered (IRB ${res.irb_approval_number}).`);
      setStudyCode("");
      setStudyTitle("");
      setIrbNumber("");
      queryClient.invalidateQueries({ queryKey: ["programs-trials"] });
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to register clinical trial."),
  });

  const createProtocolMutation = useMutation({
    mutationFn: () =>
      apiRequest<ClinicalProtocolItem>("/continuity/protocols", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          protocol_code: protocolCode,
          title: protocolTitle,
          specialty: protocolSpecialty || "General Medicine",
          evidence_grade: "A",
          steps: protocolStepsText
            .split("\n")
            .map((line) => line.trim())
            .filter(Boolean),
        }),
      }),
    onSuccess: (res) => {
      setFeedback(`Clinical protocol ${res.protocol_code} saved as ${res.approval_status}.`);
      setProtocolCode("");
      setProtocolTitle("");
      setProtocolStepsText("");
      queryClient.invalidateQueries({ queryKey: ["continuity-protocols"] });
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Failed to save clinical protocol."),
  });

  const approveProtocolMutation = useMutation({
    mutationFn: (protocolId: string) =>
      apiRequest<ClinicalProtocolItem>(`/continuity/protocols/${protocolId}/approve`, {
        method: "POST",
        token: accessToken,
      }),
    onSuccess: (res) => {
      setFeedback(`Protocol ${res.protocol_code} approved for institutional use.`);
      queryClient.invalidateQueries({ queryKey: ["continuity-protocols"] });
    },
    onError: (err) => setFeedback(err instanceof ApiClientError ? err.message : "Protocol approval requires org:write permission."),
  });

  const isClinicianWriter = profile?.role === "doctor" || profile?.role === "super_admin";
  const isAdminApprover = profile?.role === "hospital_admin" || profile?.role === "super_admin";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">
          Clinical Research, Preventive Campaigns & Continuity Protocols
        </h1>
        <p className="text-xs text-slate-500">
          IRB-governed clinical trials, immunization drives, and evidence-graded hospital clinical protocols
        </p>
      </div>

      {feedback && (
        <div role="status" className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          {feedback}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="IRB Clinical Trials Registry">
          {trialsQuery.isLoading ? (
            <p className="text-xs text-slate-500">Loading clinical studies...</p>
          ) : trialsQuery.data && trialsQuery.data.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Code</th>
                    <th className="py-2 pr-3 font-medium">Study Title</th>
                    <th className="py-2 pr-3 font-medium">IRB #</th>
                    <th className="py-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {trialsQuery.data.map((t) => (
                    <tr key={t.id}>
                      <td className="py-2 pr-3 font-mono text-slate-700">{t.study_code}</td>
                      <td className="py-2 pr-3 text-slate-800">{t.title}</td>
                      <td className="py-2 pr-3 text-slate-600">{t.irb_approval_number}</td>
                      <td className="py-2">
                        <StatusBadge variant={t.status === "recruiting" || t.status === "active" ? "success" : "info"}>
                          {t.status}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="No active clinical trials"
              description="IRB-approved studies registered by principal investigators appear here."
            />
          )}

          {isClinicianWriter && (
            <div className="mt-4 border-t border-slate-100 pt-4 space-y-2.5">
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label htmlFor="trial-code" className="block text-xs font-medium text-slate-700">
                    Study Code
                  </label>
                  <input
                    id="trial-code"
                    value={studyCode}
                    onChange={(e) => setStudyCode(e.target.value)}
                    placeholder="CT-2026-01"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="trial-irb" className="block text-xs font-medium text-slate-700">
                    IRB Approval Number
                  </label>
                  <input
                    id="trial-irb"
                    value={irbNumber}
                    onChange={(e) => setIrbNumber(e.target.value)}
                    placeholder="IRB-2026-109"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label htmlFor="trial-title" className="block text-xs font-medium text-slate-700">
                    Study Title
                  </label>
                  <input
                    id="trial-title"
                    value={studyTitle}
                    onChange={(e) => setStudyTitle(e.target.value)}
                    placeholder="Hypertension Adherence Cohort"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="trial-area" className="block text-xs font-medium text-slate-700">
                    Therapeutic Area
                  </label>
                  <input
                    id="trial-area"
                    value={therapeuticArea}
                    onChange={(e) => setTherapeuticArea(e.target.value)}
                    placeholder="Cardiology"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>
              <button
                type="button"
                disabled={!studyCode || !studyTitle || !irbNumber || createTrialMutation.isPending}
                onClick={() => createTrialMutation.mutate()}
                className="rounded-md bg-sky-700 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-sky-800 disabled:opacity-60"
              >
                Register Clinical Trial
              </button>
            </div>
          )}
        </SectionCard>

        <SectionCard title="Institutional Clinical Protocols">
          {protocolsQuery.isLoading ? (
            <p className="text-xs text-slate-500">Loading protocols...</p>
          ) : protocolsQuery.data && protocolsQuery.data.length > 0 ? (
            <div className="space-y-2">
              {protocolsQuery.data.map((p) => (
                <div key={p.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 text-xs">
                  <div>
                    <div className="font-medium text-slate-800">
                      {p.protocol_code} — {p.title}
                    </div>
                    <div className="text-slate-500">
                      {p.specialty} • Grade {p.evidence_grade}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge variant={p.approval_status === "approved" ? "success" : "warning"}>
                      {p.approval_status}
                    </StatusBadge>
                    {isAdminApprover && p.approval_status === "draft" && (
                      <button
                        type="button"
                        onClick={() => approveProtocolMutation.mutate(p.id)}
                        className="rounded border border-emerald-600 px-2 py-0.5 text-xs font-medium text-emerald-700 hover:bg-emerald-50"
                      >
                        Approve
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No protocols defined yet"
              description="Draft evidence-graded clinical pathways appear here for committee approval."
            />
          )}

          {isClinicianWriter && (
            <div className="mt-4 border-t border-slate-100 pt-4 space-y-2.5">
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label htmlFor="protocol-code" className="block text-xs font-medium text-slate-700">
                    Protocol Code
                  </label>
                  <input
                    id="protocol-code"
                    value={protocolCode}
                    onChange={(e) => setProtocolCode(e.target.value)}
                    placeholder="SEP-01"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <div className="col-span-2">
                  <label htmlFor="protocol-title" className="block text-xs font-medium text-slate-700">
                    Protocol Title
                  </label>
                  <input
                    id="protocol-title"
                    value={protocolTitle}
                    onChange={(e) => setProtocolTitle(e.target.value)}
                    placeholder="Adult Sepsis 1-Hour Bundle"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="protocol-specialty" className="block text-xs font-medium text-slate-700">
                  Specialty
                </label>
                <input
                  id="protocol-specialty"
                  value={protocolSpecialty}
                  onChange={(e) => setProtocolSpecialty(e.target.value)}
                  placeholder="Critical Care"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="protocol-steps" className="block text-xs font-medium text-slate-700">
                  Protocol Steps (one per line)
                </label>
                <textarea
                  id="protocol-steps"
                  rows={2}
                  value={protocolStepsText}
                  onChange={(e) => setProtocolStepsText(e.target.value)}
                  placeholder={"Measure serum lactate\nDraw blood cultures before antibiotics"}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <button
                type="button"
                disabled={!protocolCode || !protocolTitle || !protocolStepsText.trim() || createProtocolMutation.isPending}
                onClick={() => createProtocolMutation.mutate()}
                className="rounded-md bg-slate-800 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-slate-900 disabled:opacity-60"
              >
                Submit Draft Protocol
              </button>
            </div>
          )}
        </SectionCard>
      </div>

      <SectionCard title="Preventive Screening & Immunization Programs">
        {preventiveQuery.isLoading ? (
          <p className="text-xs text-slate-500">Loading preventive programs...</p>
        ) : preventiveQuery.data && preventiveQuery.data.length > 0 ? (
          <div className="grid gap-3 md:grid-cols-3">
            {preventiveQuery.data.map((prog) => (
              <div key={prog.id} className="rounded border border-slate-200 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-slate-700">{prog.program_code}</span>
                  <StatusBadge variant={prog.is_active ? "success" : "neutral"}>
                    {prog.is_active ? "active" : "inactive"}
                  </StatusBadge>
                </div>
                <div className="mt-1 font-medium text-slate-900">{prog.name}</div>
                <div className="mt-0.5 text-slate-500">
                  {prog.screening_category} • Interval {prog.recommended_interval_days}d
                </div>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            title="No preventive programs configured"
            description="Hospital administrators can publish population screening and vaccination drives."
          />
        )}
      </SectionCard>
    </div>
  );
}

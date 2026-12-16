import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface CommandSummary {
  total_beds: number;
  available_beds: number;
  occupied_beds: number;
  active_ed_cases: number;
  active_command_alerts: number;
  pending_transport_requests: number;
  pending_housekeeping_tasks: number;
  escalated_workflow_tasks: number;
  avg_satisfaction_score: number | null;
}

interface WorkflowTaskItem {
  id: string;
  task_code: string;
  task_type: string;
  title: string;
  priority: string;
  status: string;
  assigned_role: string;
  escalation_level: number;
  requires_clinician_signoff: boolean;
  ai_assisted_draft: boolean;
}

export function CommandCenterPage() {
  const { accessToken, profile } = useAuth();
  const queryClient = useQueryClient();

  const [overallScore, setOverallScore] = useState("5");
  const [npsScore, setNpsScore] = useState("9");
  const [comments, setComments] = useState("");
  const [taskStatusFilter, setTaskStatusFilter] = useState("all");
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: ["command-center-summary"],
    queryFn: () => apiRequest<CommandSummary>("/command-center/summary", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const experienceQuery = useQuery({
    queryKey: ["command-center-experience"],
    queryFn: () =>
      apiRequest<{ net_promoter_score: number; survey_count: number }>("/command-center/experience-metrics", {
        token: accessToken,
      }),
    enabled: Boolean(accessToken),
  });

  const tasksQuery = useQuery({
    queryKey: ["clinical-workflow-tasks"],
    queryFn: () => apiRequest<WorkflowTaskItem[]>("/workflows/tasks", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const escalateMutation = useMutation({
    mutationFn: () =>
      apiRequest<WorkflowTaskItem[]>("/workflows/tasks/escalate-overdue", {
        method: "POST",
        token: accessToken,
      }),
    onSuccess: (items) => {
      setFeedbackMsg(`Evaluated overdue SLA rules: ${items.length} task(s) escalated.`);
      queryClient.invalidateQueries({ queryKey: ["clinical-workflow-tasks"] });
      queryClient.invalidateQueries({ queryKey: ["command-center-summary"] });
    },
    onError: (err) => setFeedbackMsg(err instanceof ApiClientError ? err.message : "Unable to escalate workflow tasks."),
  });

  const signoffMutation = useMutation({
    mutationFn: ({ id, requiresSignoff }: { id: string; requiresSignoff: boolean }) =>
      apiRequest<WorkflowTaskItem>(`/workflows/tasks/${id}/complete`, {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ approve_signoff: requiresSignoff }),
      }),
    onSuccess: (res) => {
      setFeedbackMsg(`Task ${res.task_code} marked ${res.status}.`);
      queryClient.invalidateQueries({ queryKey: ["clinical-workflow-tasks"] });
      queryClient.invalidateQueries({ queryKey: ["command-center-summary"] });
    },
    onError: (err) => setFeedbackMsg(err instanceof ApiClientError ? err.message : "Action blocked by clinical sign-off policy."),
  });

  const surveyMutation = useMutation({
    mutationFn: () =>
      apiRequest("/command-center/surveys", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          overall_score: Number(overallScore),
          communication_score: Number(overallScore),
          cleanliness_score: Number(overallScore),
          nps_score: Number(npsScore),
          service_category: "outpatient",
          comments: comments || null,
        }),
      }),
    onSuccess: () => {
      setFeedbackMsg("Patient experience score recorded.");
      setComments("");
      queryClient.invalidateQueries({ queryKey: ["command-center-summary"] });
    },
    onError: (err) => setFeedbackMsg(err instanceof ApiClientError ? err.message : "Unable to record satisfaction survey."),
  });

  const summary = summaryQuery.data;
  const canEscalate = profile?.role === "hospital_admin" || profile?.role === "super_admin";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Hospital Command Center & Clinical Workflows</h1>
          <p className="text-xs text-slate-500">
            Real-time bed capacity, ED load, transport/housekeeping turnover, SLA escalations, and experience telemetry
          </p>
        </div>
        {canEscalate && (
          <button
            type="button"
            onClick={() => escalateMutation.mutate()}
            className="rounded-md bg-amber-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-amber-700"
          >
            Run Overdue SLA Escalation
          </button>
        )}
      </div>

      {feedbackMsg && (
        <div role="status" className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          {feedbackMsg}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Bed Availability</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">
            {summary ? `${summary.available_beds} / ${summary.total_beds}` : "—"}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">Occupied: {summary?.occupied_beds ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Active ED Cases</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{summary?.active_ed_cases ?? "—"}</div>
          <div className="mt-0.5 text-xs text-slate-500">Command Alerts: {summary?.active_command_alerts ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Support Operations</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">
            {summary ? summary.pending_transport_requests + summary.pending_housekeeping_tasks : "—"}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            Transport: {summary?.pending_transport_requests ?? 0} • Cleaning: {summary?.pending_housekeeping_tasks ?? 0}
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Escalated Tasks & Experience</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{summary?.escalated_workflow_tasks ?? 0}</div>
          <div className="mt-0.5 text-xs text-slate-500">
            Avg Score: {summary?.avg_satisfaction_score != null ? `${summary.avg_satisfaction_score} / 5` : "No ratings yet"}
            {experienceQuery.data ? ` · NPS ${experienceQuery.data.net_promoter_score}` : ""}
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <SectionCard
            title="Clinical Workflow Task Queue"
            subtitle="AI-assisted drafts require authorized clinician sign-off prior to completion"
            action={
              <select
                aria-label="Filter workflow task status"
                value={taskStatusFilter}
                onChange={(e) => setTaskStatusFilter(e.target.value)}
                className="rounded border border-slate-300 px-2 py-1 text-xs"
              >
                <option value="all">All Statuses</option>
                <option value="pending">Pending</option>
                <option value="escalated">Escalated</option>
                <option value="completed">Completed</option>
              </select>
            }
          >
            {tasksQuery.data && tasksQuery.data.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">Task</th>
                      <th className="py-2 pr-3">Role</th>
                      <th className="py-2 pr-3">Priority</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {tasksQuery.data
                      .filter((t) => taskStatusFilter === "all" || t.status === taskStatusFilter)
                      .map((t) => (
                      <tr key={t.id}>
                        <td className="py-2 pr-3">
                          <div className="font-medium text-slate-800">{t.title}</div>
                          <div className="text-[11px] text-slate-500">
                            {t.task_code} • {t.ai_assisted_draft ? "AI Draft (Review Required)" : t.task_type}
                          </div>
                        </td>
                        <td className="py-2 pr-3 text-slate-600">{t.assigned_role}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge variant={t.priority === "critical" ? "danger" : "info"}>{t.priority}</StatusBadge>
                        </td>
                        <td className="py-2 pr-3">
                          <StatusBadge variant={t.status === "escalated" ? "warning" : t.status === "completed" ? "success" : "neutral"}>
                            {t.status}
                          </StatusBadge>
                        </td>
                        <td className="py-2">
                          {t.status !== "completed" && (
                            <button
                              type="button"
                              onClick={() =>
                                signoffMutation.mutate({
                                  id: t.id,
                                  requiresSignoff: t.requires_clinician_signoff,
                                })
                              }
                              className="rounded border border-sky-600 px-2 py-0.5 text-xs font-medium text-sky-700 hover:bg-sky-50"
                            >
                              {t.requires_clinician_signoff ? "Sign & Complete" : "Complete"}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState
                title="No active clinical workflow tasks"
                description="Consultation preparations, SLA follow-ups, and AI-draft review items appear here."
              />
            )}
          </SectionCard>
        </div>

        <SectionCard title="Patient Experience Survey" subtitle="Captures real-time department satisfaction & NPS">
          <div className="space-y-3">
            <div>
              <label htmlFor="survey-overall" className="block text-xs font-medium text-slate-700">
                Overall Care Rating (1–5)
              </label>
              <input
                id="survey-overall"
                type="number"
                min={1}
                max={5}
                value={overallScore}
                onChange={(e) => setOverallScore(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="survey-nps" className="block text-xs font-medium text-slate-700">
                Net Promoter Score (0–10)
              </label>
              <input
                id="survey-nps"
                type="number"
                min={0}
                max={10}
                value={npsScore}
                onChange={(e) => setNpsScore(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="survey-comments" className="block text-xs font-medium text-slate-700">
                Patient Feedback Comments
              </label>
              <textarea
                id="survey-comments"
                rows={3}
                value={comments}
                onChange={(e) => setComments(e.target.value)}
                placeholder="Communication clarity, turnaround time, ward cleanliness..."
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <button
              type="button"
              onClick={() => surveyMutation.mutate()}
              disabled={surveyMutation.isPending}
              className="w-full rounded-md bg-sky-700 px-3.5 py-2 text-xs font-medium text-white hover:bg-sky-800 disabled:opacity-60"
            >
              Submit Experience Feedback
            </button>
          </div>
        </SectionCard>
      </div>
    </div>
  );
}

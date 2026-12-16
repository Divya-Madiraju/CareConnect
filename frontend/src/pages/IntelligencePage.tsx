import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiRequest } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { AdvisoryNotice, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface ModelCard {
  model_id: string;
  model_version: string;
  intended_purpose: string;
  evaluation_metrics: Record<string, number>;
  human_oversight_requirements: string;
}

interface ForecastResult {
  forecast: Array<{ date: string; predicted_volume: number; lower_90: number; upper_90: number }>;
}

interface ChatResponse {
  escalation_required: boolean;
  intent: string;
  reply: string;
}

export function IntelligencePage() {
  const { accessToken } = useAuth();
  const [chatInput, setChatInput] = useState("");
  const [chatReply, setChatReply] = useState<ChatResponse | null>(null);

  const modelsQuery = useQuery({
    queryKey: ["ai-models"],
    queryFn: () => apiRequest<ModelCard[]>("/ai/models", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const governanceAuditQuery = useQuery({
    queryKey: ["ai-governance-audit"],
    queryFn: () =>
      apiRequest<{ total_models: number; compliant_models: number; all_advisory_compliant: boolean }>(
        "/ai/governance/audit",
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  const forecastQuery = useQuery({
    queryKey: ["ai-demand-forecast"],
    queryFn: () =>
      apiRequest<ForecastResult>("/ai/demand-forecast", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          history_counts: [44, 48, 52, 49, 55, 34, 30, 46, 51, 54, 53, 58, 36, 32],
          horizon_days: 7,
        }),
      }),
    enabled: Boolean(accessToken),
  });

  const chatMutation = useMutation({
    mutationFn: () =>
      apiRequest<ChatResponse>("/ai/chatbot", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({ text: chatInput }),
      }),
    onSuccess: (res) => setChatReply(res),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Hospital Intelligence & AI Decision Support</h1>
          <p className="text-xs text-slate-500">
            Explainable, advisory-only forecasting and administrative assistance under clinical governance
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge variant={governanceAuditQuery.data?.all_advisory_compliant === false ? "danger" : "success"}>
            {governanceAuditQuery.data
              ? `${governanceAuditQuery.data.compliant_models}/${governanceAuditQuery.data.total_models} Models Compliant`
              : "Governance Audit Active"}
          </StatusBadge>
          <StatusBadge variant="warning">Advisory Decision Support Only</StatusBadge>
        </div>
      </div>

      <AdvisoryNotice
        title="Clinical Oversight Requirement"
        message="All AI/ML forecasts, triage keyword screens, and readmission risk scores are strictly advisory and require authorized clinician review."
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="7-Day Outpatient Demand Forecast" subtitle="Synthetic baseline operational series with 90% interval">
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={forecastQuery.data?.forecast || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Area type="monotone" dataKey="upper_90" stroke="#bae6fd" fill="#e0f2fe" name="Upper 90%" />
                <Area type="monotone" dataKey="predicted_volume" stroke="#0369a1" fill="#0284c7" fillOpacity={0.25} name="Forecast" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>

        <SectionCard title="Administrative Assistant" subtitle="Hospital navigation, visiting hours, and urgent symptom escalation">
          <div className="space-y-3">
            <div className="flex gap-2">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Ask about visiting hours, appointments, or billing..."
                className="flex-1 rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="button"
                onClick={() => chatMutation.mutate()}
                disabled={!chatInput || chatMutation.isPending}
                className="rounded-md bg-sky-700 px-4 py-1.5 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
              >
                Ask
              </button>
            </div>
            {chatReply && (
              <div
                className={`rounded-md border p-3 text-xs ${
                  chatReply.escalation_required
                    ? "border-rose-300 bg-rose-50 text-rose-900"
                    : "border-slate-200 bg-slate-50 text-slate-800"
                }`}
              >
                <p className="font-semibold uppercase tracking-wide text-[10px]">
                  Intent: {chatReply.intent}
                </p>
                <p className="mt-1">{chatReply.reply}</p>
              </div>
            )}
          </div>
        </SectionCard>
      </div>

      <SectionCard title="Model Governance Registry" subtitle="Documented intended use, evaluation metrics, and human oversight requirements">
        <div className="grid gap-4 md:grid-cols-2">
          {(modelsQuery.data || []).map((m) => (
            <div key={m.model_id} className="rounded-md border border-slate-200 p-4 text-xs space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900">{m.model_id}</span>
                <StatusBadge variant="info">v{m.model_version}</StatusBadge>
              </div>
              <p className="text-slate-700">{m.intended_purpose}</p>
              <p className="text-slate-500">Oversight: {m.human_oversight_requirements}</p>
            </div>
          ))}
        </div>
      </SectionCard>
    </div>
  );
}

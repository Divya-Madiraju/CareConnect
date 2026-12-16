import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface PatientItem {
  id: string;
  mrn: string;
  first_name: string;
  last_name: string;
  date_of_birth: string;
  gender: string;
  blood_group: string | null;
  phone: string;
  email: string | null;
  status: string;
}

interface PaginatedPatients {
  items: PatientItem[];
  meta: {
    page: number;
    total_items: number;
    total_pages: number;
  };
}

const registerPatientSchema = z.object({
  first_name: z.string().min(1, "First name is required"),
  last_name: z.string().min(1, "Last name is required"),
  date_of_birth: z.string().min(4, "Date of birth is required"),
  gender: z.enum(["female", "male", "other", "unknown"]),
  blood_group: z.string().optional(),
  phone: z.string().min(6, "Phone is required"),
  email: z.string().email("Invalid email").optional().or(z.literal("")),
});

type RegisterPatientForm = z.infer<typeof registerPatientSchema>;

interface ScoredDuplicate {
  patient_id: string;
  mrn: string;
  full_name: string;
  confidence_score: number;
  risk_level: "low" | "moderate" | "high";
}

interface ConsentSummary {
  active_count: number;
  expiring_soon_count: number;
  active_consent_types: string[];
}

export function PatientsPage() {
  const { accessToken } = useAuth();
  const queryClient = useQueryClient();
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedPatient, setSelectedPatient] = useState<PatientItem | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicateHits, setDuplicateHits] = useState<ScoredDuplicate[]>([]);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["patients", searchQuery],
    queryFn: () =>
      apiRequest<PaginatedPatients>(
        `/patients?q=${encodeURIComponent(searchQuery)}&page=1&page_size=25`,
        { token: accessToken }
      ),
    enabled: Boolean(accessToken),
  });

  const {
    register,
    handleSubmit,
    getValues,
    reset,
    formState: { errors },
  } = useForm<RegisterPatientForm>({
    resolver: zodResolver(registerPatientSchema),
    defaultValues: { gender: "female" },
  });

  const consentSummaryQuery = useQuery({
    queryKey: ["patient-consent-summary", selectedPatient?.id],
    queryFn: () =>
      apiRequest<ConsentSummary>(`/patients/${selectedPatient?.id}/consents/summary`, {
        token: accessToken,
      }),
    enabled: Boolean(accessToken && selectedPatient?.id),
  });

  const duplicateScoreMutation = useMutation({
    mutationFn: () => {
      const vals = getValues();
      return apiRequest<ScoredDuplicate[]>("/patients/duplicate-score", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          first_name: vals.first_name || "",
          last_name: vals.last_name || "",
          date_of_birth: vals.date_of_birth || "1990-01-01",
          phone: vals.phone || null,
          email: vals.email || null,
        }),
      });
    },
    onSuccess: (hits) => setDuplicateHits(hits),
  });

  const createMutation = useMutation({
    mutationFn: (values: RegisterPatientForm) =>
      apiRequest<PatientItem>("/patients", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          ...values,
          email: values.email || null,
          blood_group: values.blood_group || null,
        }),
      }),
    onSuccess: () => {
      setFormError(null);
      reset();
      void queryClient.invalidateQueries({ queryKey: ["patients"] });
    },
    onError: (err) => {
      setFormError(err instanceof ApiClientError ? err.message : "Failed to register patient.");
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Patient Registry</h1>
          <p className="text-xs text-slate-500">
            Tenant-isolated Master Patient Index with duplicate detection and MRN tracking
          </p>
        </div>
        <StatusBadge variant="info">{data?.meta.total_items ?? 0} Patients</StatusBadge>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <SectionCard title="Register New Patient" className="lg:col-span-1">
          {formError && (
            <div role="alert" className="mb-3 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
              {formError}
            </div>
          )}
          <form onSubmit={handleSubmit((vals) => createMutation.mutate(vals))} className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="patient-first-name" className="block text-xs font-medium text-slate-700">First Name</label>
                <input
                  id="patient-first-name"
                  {...register("first_name")}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
                {errors.first_name && <p className="text-xs text-rose-600">{errors.first_name.message}</p>}
              </div>
              <div>
                <label htmlFor="patient-last-name" className="block text-xs font-medium text-slate-700">Last Name</label>
                <input
                  id="patient-last-name"
                  {...register("last_name")}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
                {errors.last_name && <p className="text-xs text-rose-600">{errors.last_name.message}</p>}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="patient-dob" className="block text-xs font-medium text-slate-700">Date of Birth</label>
                <input
                  id="patient-dob"
                  type="date"
                  {...register("date_of_birth")}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="patient-gender" className="block text-xs font-medium text-slate-700">Gender</label>
                <select
                  id="patient-gender"
                  {...register("gender")}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                >
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                  <option value="unknown">Unknown</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="patient-phone" className="block text-xs font-medium text-slate-700">Phone</label>
                <input
                  id="patient-phone"
                  {...register("phone")}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  placeholder="+919800000000"
                />
              </div>
              <div>
                <label htmlFor="patient-blood-group" className="block text-xs font-medium text-slate-700">Blood Group</label>
                <input
                  id="patient-blood-group"
                  {...register("blood_group")}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  placeholder="O+"
                />
              </div>
            </div>

            <div>
              <label htmlFor="patient-email" className="block text-xs font-medium text-slate-700">Email (optional)</label>
              <input
                id="patient-email"
                type="email"
                {...register("email")}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>

            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => duplicateScoreMutation.mutate()}
                disabled={duplicateScoreMutation.isPending}
                className="flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
              >
                {duplicateScoreMutation.isPending ? "Checking..." : "Check Duplicates"}
              </button>
              <button
                type="submit"
                disabled={createMutation.isPending}
                className="flex-1 rounded-md bg-sky-700 px-3 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
              >
                {createMutation.isPending ? "Registering..." : "Register Patient"}
              </button>
            </div>
            {duplicateHits.length > 0 && (
              <div className="rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
                <p className="font-semibold">{duplicateHits.length} potential duplicate(s) found</p>
                {duplicateHits.map((hit) => (
                  <p key={hit.patient_id}>
                    {hit.full_name} ({hit.mrn}) &middot; {Math.round(hit.confidence_score * 100)}% ({hit.risk_level})
                  </p>
                ))}
              </div>
            )}
          </form>
        </SectionCard>

        <SectionCard
          title="Registered Patients"
          className="lg:col-span-2"
          action={
            <input
              type="search"
              aria-label="Search patients"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search MRN, name, or phone..."
              className="rounded-md border border-slate-300 px-3 py-1.5 text-xs focus:border-sky-600 focus:outline-none"
            />
          }
        >
          {isLoading ? (
            <p className="text-xs text-slate-500">Loading patient directory...</p>
          ) : isError ? (
            <p className="text-xs text-rose-600">Unable to load patients. Check permissions or API status.</p>
          ) : !data || data.items.length === 0 ? (
            <EmptyState
              title="No matching patients"
              description="Register a patient on the left or adjust your MRN/name search filter."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-3 py-2 font-semibold">MRN</th>
                    <th className="px-3 py-2 font-semibold">Name</th>
                    <th className="px-3 py-2 font-semibold">DOB / Gender</th>
                    <th className="px-3 py-2 font-semibold">Phone</th>
                    <th className="px-3 py-2 font-semibold">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((p) => (
                    <tr
                      key={p.id}
                      onClick={() => setSelectedPatient(p)}
                      className="cursor-pointer hover:bg-sky-50/50"
                    >
                      <td className="px-3 py-2 font-mono text-slate-700">{p.mrn}</td>
                      <td className="px-3 py-2 font-medium text-slate-900">
                        {p.first_name} {p.last_name}
                      </td>
                      <td className="px-3 py-2 text-slate-600">
                        {p.date_of_birth} &middot; {p.gender}
                      </td>
                      <td className="px-3 py-2 text-slate-600">{p.phone}</td>
                      <td className="px-3 py-2">
                        <StatusBadge variant={p.status === "active" ? "success" : "neutral"}>
                          {p.status}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {selectedPatient && (
            <div className="mt-4 rounded-md border border-sky-200 bg-sky-50/50 p-3 text-xs">
              <p className="font-semibold text-slate-900">
                Selected: {selectedPatient.first_name} {selectedPatient.last_name} ({selectedPatient.mrn})
              </p>
              <p className="mt-1 text-slate-600">
                Blood Group: {selectedPatient.blood_group || "Not recorded"} &middot; Email:{" "}
                {selectedPatient.email || "Not recorded"}
              </p>
              {consentSummaryQuery.data && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <StatusBadge variant="success">
                    {consentSummaryQuery.data.active_count} Active Consent(s)
                  </StatusBadge>
                  {consentSummaryQuery.data.expiring_soon_count > 0 && (
                    <StatusBadge variant="warning">
                      {consentSummaryQuery.data.expiring_soon_count} Expiring Soon
                    </StatusBadge>
                  )}
                </div>
              )}
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}

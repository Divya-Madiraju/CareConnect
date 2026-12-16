import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface DoctorItem {
  id: string;
  full_name: string;
  specialization: string;
  consultation_duration_minutes: number;
}

interface AppointmentItem {
  id: string;
  appointment_number: string;
  patient_id: string;
  doctor_id: string;
  scheduled_start: string;
  scheduled_end: string;
  appointment_type: string;
  status: string;
  reason: string | null;
}

interface WaitlistItem {
  id: string;
  patient_id: string;
  doctor_id: string;
  preferred_date: string;
  priority: string;
  status: string;
}

interface ProviderAvailability {
  doctor_id: string;
  doctor_name: string;
  specialization: string;
  total_slots: number;
  available_slots: number;
}

export function AppointmentsPage() {
  const { accessToken } = useAuth();
  const queryClient = useQueryClient();
  const [doctorId, setDoctorId] = useState("");
  const [patientId, setPatientId] = useState("");
  const [scheduledStart, setScheduledStart] = useState("");
  const [reason, setReason] = useState("");
  const [targetDate, setTargetDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [message, setMessage] = useState<string | null>(null);

  const doctorsQuery = useQuery({
    queryKey: ["doctors"],
    queryFn: () => apiRequest<DoctorItem[]>("/appointments/doctors", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const calendarQuery = useQuery({
    queryKey: ["calendar"],
    queryFn: () => apiRequest<AppointmentItem[]>("/appointments/calendar", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const availabilityQuery = useQuery({
    queryKey: ["availability-matrix", targetDate],
    queryFn: () =>
      apiRequest<ProviderAvailability[]>(
        `/appointments/availability-matrix?target_date=${encodeURIComponent(targetDate)}`,
        { token: accessToken }
      ),
    enabled: Boolean(accessToken && targetDate),
  });

  const waitlistQuery = useQuery({
    queryKey: ["waitlist"],
    queryFn: () => apiRequest<WaitlistItem[]>("/appointments/waitlist", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const bookMutation = useMutation({
    mutationFn: () =>
      apiRequest<AppointmentItem>("/appointments", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          patient_id: patientId,
          doctor_id: doctorId,
          scheduled_start: new Date(scheduledStart).toISOString(),
          reason: reason || null,
        }),
      }),
    onSuccess: (created) => {
      setMessage(`Appointment ${created.appointment_number} booked.`);
      void queryClient.invalidateQueries({ queryKey: ["calendar"] });
    },
    onError: (err) => {
      setMessage(err instanceof ApiClientError ? err.message : "Booking failed.");
    },
  });

  const actionMutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "confirm" | "check-in" | "no-show" }) =>
      apiRequest<AppointmentItem>(`/appointments/${id}/${action}`, {
        method: "POST",
        token: accessToken,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["calendar"] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Appointment Scheduling</h1>
        <p className="text-xs text-slate-500">
          Conflict-safe calendar booking, check-in queue, and doctor schedule tracking
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <SectionCard title="Book Appointment">
          {message && (
            <div className="mb-3 rounded border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
              {message}
            </div>
          )}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Patient ID</label>
              <input
                value={patientId}
                onChange={(e) => setPatientId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                placeholder="Patient UUID"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Doctor</label>
              <select
                value={doctorId}
                onChange={(e) => setDoctorId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              >
                <option value="">Select practitioner...</option>
                {(doctorsQuery.data || []).map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.full_name} ({doc.specialization})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Start Date & Time</label>
              <input
                type="datetime-local"
                value={scheduledStart}
                onChange={(e) => setScheduledStart(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Reason for Visit</label>
              <input
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <button
              type="button"
              onClick={() => bookMutation.mutate()}
              disabled={!patientId || !doctorId || !scheduledStart || bookMutation.isPending}
              className="w-full rounded-md bg-sky-700 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
            >
              Confirm Slot Booking
            </button>
          </div>
        </SectionCard>

        <SectionCard title="Appointment Calendar" className="lg:col-span-2">
          {!calendarQuery.data || calendarQuery.data.length === 0 ? (
            <EmptyState
              title="No appointments scheduled"
              description="Booked outpatient and telemedicine appointments will appear here."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-3 py-2 font-semibold">Number</th>
                    <th className="px-3 py-2 font-semibold">Start Time</th>
                    <th className="px-3 py-2 font-semibold">Type</th>
                    <th className="px-3 py-2 font-semibold">Status</th>
                    <th className="px-3 py-2 font-semibold">Workflow</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {calendarQuery.data.map((appt) => (
                    <tr key={appt.id}>
                      <td className="px-3 py-2 font-mono">{appt.appointment_number}</td>
                      <td className="px-3 py-2">{new Date(appt.scheduled_start).toLocaleString()}</td>
                      <td className="px-3 py-2">{appt.appointment_type}</td>
                      <td className="px-3 py-2">
                        <StatusBadge
                          variant={
                            appt.status === "confirmed" || appt.status === "completed"
                              ? "success"
                              : appt.status === "cancelled" || appt.status === "no_show"
                                ? "danger"
                                : "info"
                          }
                        >
                          {appt.status}
                        </StatusBadge>
                      </td>
                      <td className="px-3 py-2 flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => actionMutation.mutate({ id: appt.id, action: "confirm" })}
                          className="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          onClick={() => actionMutation.mutate({ id: appt.id, action: "check-in" })}
                          className="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
                        >
                          Check-in
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard
          title="Provider Availability Matrix"
          action={
            <input
              type="date"
              aria-label="Availability target date"
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              className="rounded border border-slate-300 px-2 py-1 text-xs"
            />
          }
        >
          {!availabilityQuery.data || availabilityQuery.data.length === 0 ? (
            <EmptyState
              title="No provider slots configured"
              description="Configure doctor schedules to see real-time slot capacity across departments."
            />
          ) : (
            <ul className="space-y-2 text-xs">
              {availabilityQuery.data.map((row) => (
                <li
                  key={row.doctor_id}
                  className="flex items-center justify-between rounded border border-slate-200 px-3 py-2"
                >
                  <div>
                    <p className="font-semibold text-slate-800">{row.doctor_name}</p>
                    <p className="text-slate-500">{row.specialization}</p>
                  </div>
                  <StatusBadge variant={row.available_slots > 0 ? "success" : "warning"}>
                    {row.available_slots}/{row.total_slots} open
                  </StatusBadge>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard title="Priority Waitlist Queue">
          {!waitlistQuery.data || waitlistQuery.data.length === 0 ? (
            <EmptyState
              title="Waitlist Clear"
              description="Patients waiting for earlier cancellations will appear here."
            />
          ) : (
            <ul className="space-y-2 text-xs">
              {waitlistQuery.data.map((entry) => (
                <li
                  key={entry.id}
                  className="flex items-center justify-between rounded border border-slate-200 px-3 py-2"
                >
                  <span>
                    Preferred: {entry.preferred_date} &middot; {entry.patient_id.slice(0, 8)}
                  </span>
                  <StatusBadge variant={entry.priority === "urgent" ? "danger" : "info"}>
                    {entry.priority}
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

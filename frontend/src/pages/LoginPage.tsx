import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "../stores/authStore";
import { ApiClientError } from "../services/apiClient";

const loginSchema = z.object({
  organizationId: z.string().min(1, "Organization ID is required"),
  email: z.string().email("Enter a valid clinical or patient email"),
  password: z.string().min(1, "Password is required"),
  mfaCode: z.string().optional(),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export function LoginPage() {
  const { login } = useAuth();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (values: LoginFormValues) => {
    setServerError(null);
    try {
      await login(values.organizationId, values.email, values.password, values.mfaCode || undefined);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setServerError(err.message);
      } else {
        setServerError("Unable to reach CareConnect authentication service.");
      }
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
      <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-7 shadow-sm">
        <div className="mb-6">
          <p className="text-xs font-semibold uppercase tracking-wider text-sky-700">
            CareConnect Platform
          </p>
          <h1 className="mt-1 text-xl font-semibold text-slate-900">
            Sign in to Clinical Workspace
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            Tenant-isolated access for clinicians, operations, and patients.
          </p>
        </div>

        {serverError && (
          <div
            role="alert"
            className="mb-4 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
          >
            {serverError}
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <div>
            <label htmlFor="organizationId" className="block text-xs font-medium text-slate-700">
              Organization ID
            </label>
            <input
              id="organizationId"
              type="text"
              {...register("organizationId")}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none"
              placeholder="UUID of your hospital organization"
            />
            {errors.organizationId && (
              <p className="mt-1 text-xs text-rose-600">{errors.organizationId.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="email" className="block text-xs font-medium text-slate-700">
              Email Address
            </label>
            <input
              id="email"
              type="email"
              {...register("email")}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none"
              placeholder="clinician@hospital.org"
            />
            {errors.email && <p className="mt-1 text-xs text-rose-600">{errors.email.message}</p>}
          </div>

          <div>
            <label htmlFor="password" className="block text-xs font-medium text-slate-700">
              Password
            </label>
            <input
              id="password"
              type="password"
              {...register("password")}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none"
            />
            {errors.password && (
              <p className="mt-1 text-xs text-rose-600">{errors.password.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="mfaCode" className="block text-xs font-medium text-slate-700">
              MFA Code (if enabled)
            </label>
            <input
              id="mfaCode"
              type="text"
              inputMode="numeric"
              maxLength={6}
              {...register("mfaCode")}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none"
              placeholder="6-digit authenticator code"
            />
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-md bg-sky-700 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-60"
          >
            {isSubmitting ? "Authenticating..." : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}

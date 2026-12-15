import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

export function PortalHomePage({ sectionTitle }: { sectionTitle?: string }) {
  const { profile } = useAuth();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">
            {sectionTitle || "Workspace Overview"}
          </h1>
          <p className="text-xs text-slate-500">
            Role-scoped clinical and operational workspace for {profile?.full_name || "User"}
          </p>
        </div>
        {profile && <StatusBadge variant="info">{profile.permissions.length} permissions active</StatusBadge>}
      </div>

      <SectionCard
        title="Active Clinical & Operational Modules"
        subtitle="Modules connect directly to CareConnect FastAPI tenant-scoped APIs."
      >
        <EmptyState
          title="Portal Module Ready"
          description="Connect records from the patient, scheduling, EHR, laboratory, pharmacy, and billing APIs as modules are populated."
        />
      </SectionCard>
    </div>
  );
}

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';

export default function InspectionsPage() {
  return (
    <PageShell>
      <PageHeader
        title="Inspections"
        description="Drone flights, processing status, and per-flight defect counts."
      />
      <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground">
        Inspection list and detail pages arrive in a later prompt.
      </div>
    </PageShell>
  );
}

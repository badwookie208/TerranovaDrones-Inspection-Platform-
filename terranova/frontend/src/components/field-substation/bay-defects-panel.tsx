'use client';

import { cn } from '@/lib/utils';
import type { BayAsset, SubstationDefect } from '@/hooks/use-substations';

/**
 * Field-tablet right panel for the selected bay's defects (G1.ε).
 *
 * Backend role-gates the defects array (G1.γ.1) so field techs +
 * viewers see only NULL + 'public' classified defects. The frontend
 * just displays what the backend returns — no role logic here.
 */
export function BayDefectsPanel({
  bay,
  defects,
}: {
  bay: BayAsset | null;
  defects: readonly SubstationDefect[];
}) {
  if (bay === null) {
    return (
      <section className="flex items-center justify-center p-6 text-sm text-muted-foreground">
        Select a bay from the queue.
      </section>
    );
  }

  const sortedDefects = [...defects].sort((a, b) => b.severity - a.severity);

  return (
    <section
      className="flex flex-col overflow-y-auto p-4"
      aria-label={`Defects for ${bay.external_id ?? bay.name ?? bay.id}`}
    >
      <header className="mb-3">
        <h2 className="text-base font-semibold">
          {bay.external_id ?? bay.name ?? '(unnamed bay)'}
        </h2>
        <p className="text-xs text-muted-foreground">
          {sortedDefects.length} defect{sortedDefects.length === 1 ? '' : 's'} visible
        </p>
      </header>

      {sortedDefects.length === 0 ? (
        <p className="rounded-md border border-dashed border-border bg-card/40 p-6 text-center text-sm text-muted-foreground">
          No defects to action on this bay.
        </p>
      ) : (
        <ul className="space-y-2">
          {sortedDefects.map((d) => (
            <DefectCard key={d.id} defect={d} />
          ))}
        </ul>
      )}
    </section>
  );
}

const SEVERITY_LABELS: Record<number, string> = {
  1: 'INFO',
  2: 'LOW',
  3: 'MED',
  4: 'HIGH',
  5: 'CRIT',
};

const SEVERITY_COLORS: Record<number, string> = {
  1: 'bg-blue-100 text-blue-900',
  2: 'bg-slate-100 text-slate-900',
  3: 'bg-amber-100 text-amber-900',
  4: 'bg-orange-100 text-orange-900',
  5: 'bg-red-100 text-red-900',
};

function DefectCard({ defect }: { defect: SubstationDefect }) {
  return (
    <li className="rounded-md border border-border bg-card p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <SeverityBadge severity={defect.severity} />
            <span className="text-xs text-muted-foreground">
              {defect.status}
            </span>
            {defect.nerc_cip_classification ? (
              <NercCipBadge value={defect.nerc_cip_classification} />
            ) : null}
          </div>
          {defect.recommended_action ? (
            <p className="mt-2 text-sm">{defect.recommended_action}</p>
          ) : null}
          <div className="mt-1 flex flex-wrap gap-3 text-xs text-muted-foreground">
            {defect.delta_temp_c != null ? (
              <span>ΔT {defect.delta_temp_c.toFixed(1)}°C</span>
            ) : null}
            {defect.confidence != null ? (
              <span>{Math.round(defect.confidence * 100)}% confidence</span>
            ) : null}
          </div>
        </div>
      </div>
    </li>
  );
}

function SeverityBadge({ severity }: { severity: number }) {
  const label = SEVERITY_LABELS[severity] ?? `s${severity}`;
  const color = SEVERITY_COLORS[severity] ?? 'bg-muted';
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium',
        color,
      )}
    >
      {label}
    </span>
  );
}

function NercCipBadge({ value }: { value: string }) {
  const colors: Record<string, string> = {
    public: 'bg-green-100 text-green-900',
    BCSI: 'bg-amber-100 text-amber-900',
    CEII: 'bg-amber-100 text-amber-900',
    unknown: 'bg-muted text-muted-foreground',
  };
  const color = colors[value] ?? colors.unknown;
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium',
        color,
      )}
    >
      {value}
    </span>
  );
}

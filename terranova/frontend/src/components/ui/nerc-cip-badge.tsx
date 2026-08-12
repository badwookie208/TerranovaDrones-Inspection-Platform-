import { cn } from '@/lib/utils';

/**
 * The per-defect / per-site NERC CIP classification, rendered the same way
 * everywhere it appears.
 *
 * 🔑 THIS EXISTED IN THREE VERBATIM COPIES — `substations/page.tsx`,
 * `substations/[id]/page.tsx` and `field-substation/bay-defects-panel.tsx` —
 * and they had already drifted: the panel's copy carried no `dark:` variants,
 * so BCSI and CEII rendered as near-black text on a light amber chip in dark
 * mode. A marking that says "this material is restricted" is exactly the wrong
 * thing to have three independent definitions of.
 *
 * ⚠️ The keys below are the `NercCipClassification` enum in
 * `backend/app/db/models.py` — `BCSI`, `CEII`, `public`, `unknown` — and the
 * casing is load-bearing: an unrecognised value falls to the grey `unknown`
 * style, which reads as "nobody has classified this" rather than "restricted".
 * That fallback is safe ONLY because the backend constrains the column to the
 * enum. Do not point this at a free-text field.
 *
 * ⛔ NOT the same field as a quote's `nerc_cip_scope`, which is lowercase
 * (`none` / `ceii` / `bcsi`) and belongs to pricing, not to defect handling.
 * Passing one of those here would render a restricted marking in "unknown"
 * grey.
 */
const COLORS: Record<string, string> = {
  public: 'bg-green-100 text-green-900 dark:bg-green-900/30 dark:text-green-200',
  BCSI: 'bg-amber-100 text-amber-900 dark:bg-amber-900/30 dark:text-amber-200',
  CEII: 'bg-amber-100 text-amber-900 dark:bg-amber-900/30 dark:text-amber-200',
  unknown: 'bg-muted text-muted-foreground',
};

/** Why a viewer should care, on hover — these acronyms are not self-explaining. */
const TITLES: Record<string, string> = {
  public: 'Public-facing bay — safe to publish',
  BCSI: 'BES Cyber System Information — restricted (NERC CIP-011)',
  CEII: 'Critical Energy Infrastructure Information — restricted (FERC § 388.113)',
  unknown: 'Not yet classified by the operator',
};

export function NercCipBadge({ value }: { value: string | null }) {
  // Null means "this vertical has no classification" (solar), which is a
  // different statement from `unknown` ("substation, nobody classified it")
  // and must not borrow its badge.
  if (value === null) {
    return <span className="text-xs text-muted-foreground">—</span>;
  }
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium',
        COLORS[value] ?? COLORS.unknown,
      )}
      title={TITLES[value] ?? TITLES.unknown}
      data-testid="nerc-cip-badge"
    >
      {value}
    </span>
  );
}

/**
 * One definition of how this product talks about a partly-estimated loss
 * figure.
 *
 * ⛔ THE RULE: a defect with no cost estimate is NOT a defect that costs zero.
 * `?? 0` conflates them, and the sum it produces is confidently wrong and
 * indistinguishable from a correct one — it is lower than the truth by exactly
 * the defects nobody has priced, with nothing on screen to say so.
 *
 * The dashboard already got this right: `kpi-row.tsx` distinguishes null from
 * zero and reports how many defects are costed. The fix was never propagated,
 * so three surfaces beside it kept summing with `?? 0` — the flight-detail
 * KPI, the map's bulk-selection pill, and the CSV export. The CSV is the sharp
 * one: it leaves the platform, opens in Excel and is aggregated by the
 * customer's own finance team.
 *
 * This module exists so there is ONE answer rather than four. See also
 * `tnv/production_loss.py` on the edge, which records the same lesson about
 * the same quantity: "Three surfaces, one quantity, three answers."
 */

/** A loss total together with how much of it is actually known. */
export interface LossCoverage {
  /**
   * Sum over the defects that carry an estimate — `null` when NONE do.
   * Never 0 standing in for "unknown": `formatCurrency(null)` renders an
   * em dash, which is the honest thing to show.
   */
  total: number | null;
  /** How many of the considered defects carry an estimate. */
  costed: number;
  /** How many defects were considered. */
  considered: number;
}

/**
 * Sum only what is actually costed, and report the coverage alongside it.
 *
 * Deliberately NOT `reduce((s, d) => s + (d.x ?? 0), 0)`: that returns 0 for
 * "nothing is priced" and for "everything is priced at zero", which are
 * different facts about the customer's site.
 */
export function summarizeDefectLoss(
  defects: readonly { estimated_annual_loss_usd?: number | null }[],
): LossCoverage {
  let total = 0;
  let costed = 0;
  for (const d of defects) {
    const v = d.estimated_annual_loss_usd;
    if (v == null) continue;
    total += v;
    costed += 1;
  }
  return {
    total: costed > 0 ? total : null,
    costed,
    considered: defects.length,
  };
}

/**
 * The sentence that goes under the number. Always says which of the four
 * states the figure is in, so a partial total can never read as a complete
 * one.
 *
 * @param noun what is being counted, for the sentence ("defects", "selected").
 */
export function lossCoverageNote(c: LossCoverage, noun = 'defects'): string {
  if (c.considered === 0) return `No ${noun}`;
  if (c.total == null) {
    return `Not estimated · ${c.considered} ${noun} with no cost estimate`;
  }
  if (c.costed < c.considered) {
    return `Est. recoverable · ${c.costed} of ${c.considered} ${noun} costed`;
  }
  return `Est. recoverable · all ${c.considered} ${noun} costed`;
}

/**
 * A currency cell for CSV export.
 *
 * ⚠️ Blank, not `"0.00"`, when there is no estimate. This file is opened in a
 * spreadsheet and summed: a blank cell is skipped by `SUM`, while `0.00`
 * silently joins the total as a real zero and understates it. It is also the
 * artefact most likely to leave the platform and be forwarded on.
 */
export function csvCurrencyCell(value: number | null | undefined): string {
  return value == null ? '' : value.toFixed(2);
}

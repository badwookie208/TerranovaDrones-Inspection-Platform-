/**
 * Friendly forbidden panel for staff-only (`/admin/*`) pages.
 *
 * The sidebar hides these entries from non-staff, but there's no route-level
 * role guard — a non-staff user who navigates directly to the URL would
 * otherwise see an empty table (leads/invoices) or a form that 403s on submit
 * (onboarding). This mirrors the `/admin/quotes` forbidden state so every
 * staff page fails gracefully. Backend endpoints stay `require_staff`; this is
 * UX only.
 */
export function StaffForbidden() {
  return (
    <div
      className="container mx-auto max-w-5xl space-y-3 px-4 py-6"
      data-testid="staff-forbidden"
    >
      <h1 className="text-xl font-semibold">Staff access required</h1>
      <p className="text-sm text-muted-foreground">
        This area is for Terranova staff only. If you think you should have
        access, contact your inspection coordinator.
      </p>
    </div>
  );
}

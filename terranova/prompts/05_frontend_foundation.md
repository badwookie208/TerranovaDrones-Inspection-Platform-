# Prompt 05 — Frontend Foundation

**When to run:** Can run in parallel with Prompt 04 (different agent).
**Purpose:** Build the shell of the customer-facing platform.

---

Build the frontend foundation per ARCHITECTURE.md.

1. Initialize Next.js 14+ App Router project in /frontend with:
   - TypeScript strict mode
   - Tailwind CSS
   - shadcn/ui (install with defaults, dark mode supported)
   - Clerk for auth (Next.js SDK)
   - TanStack Query for data fetching
   - React Hook Form + Zod for forms
   - Mapbox GL JS for maps (free tier, get token from env)
   - Generated TypeScript types from backend OpenAPI spec

2. Implement:
   - Root layout with Clerk provider, dark/light mode toggle
   - Sign-in / sign-up pages (Clerk-hosted)
   - Protected app layout with sidebar nav: Dashboard, Sites, Inspections, Reports, Settings
   - Dashboard page (placeholder, will be filled in next prompt)
   - Sites list page with table (TanStack Table, sortable, filterable)
   - Single site page with placeholder for map + defect panel

3. Design system:
   - Set Tailwind theme tokens: primary, accent, surface, text colors aligned for a clean industrial SaaS look (think Samsara/Linear, not Bootstrap)
   - Standardize on shadcn components: Button, Card, Dialog, Sheet (for side panels), Table, Toast, Tooltip
   - Build a `<PageHeader>` and `<DataCard>` component used everywhere

4. API client: typed wrapper around fetch using the generated OpenAPI types, with auth header injection from Clerk.

## Acceptance criteria
- `npm run dev` boots cleanly
- Sign in via Clerk works
- Sites list page loads real data from backend
- All TypeScript compiles with no errors
- Lighthouse score: Performance >90, Accessibility >95

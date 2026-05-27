# Prompt 06 — Asset Manager Dashboard

**When to run:** After frontend foundation is up.
**Purpose:** Build the home screen — the page asset managers see first.

---

Build the asset manager dashboard — the home screen that loads when a user signs in. This is the most important page in the product.

Design principles (do not deviate):
- Answers ONE question: what needs my attention right now
- Leads with money, not metrics
- One-click to drill into any item

Page layout:

1. Top section: portfolio summary cards (4 cards in a row)
   - Total sites monitored
   - Total estimated annual loss across portfolio (in USD)
   - Open critical defects (severity 4-5)
   - Inspections completed last 30 days

2. Main section: "Needs Attention" — prioritized list of sites, ranked by financial impact
   - Each row: site name, MW capacity, # new defects since last view, estimated annual loss, "View" button
   - Default sort: estimated annual loss descending
   - Filter chips: by severity, by recency, by site
   - Empty state: "All sites in good condition" with last inspection dates

3. Right rail: "Recent Activity" feed
   - New inspections completed
   - Critical defects detected
   - Reports generated
   - Clickable items linking to relevant page

4. Bottom: "What's Changed Since Your Last Visit" banner if user has been away >7 days

Technical requirements:
- Use TanStack Query with proper loading skeletons (no blank states)
- Page renders skeleton instantly, streams real data in
- All numbers formatted with currency/locale (e.g., "$14,200/yr")
- Mobile responsive but optimized for desktop
- Accessible: keyboard navigation, ARIA labels, screen reader friendly

Add backend endpoint /api/v1/dashboard/portfolio that returns this data in a single call.

## Acceptance criteria
- Dashboard loads in <1s on test data with 50+ sites
- Visually polished — show me a screenshot before declaring done
- All interactions feel snappy (no full-page reloads, optimistic updates where appropriate)

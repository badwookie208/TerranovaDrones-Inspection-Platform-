# Prompt 11 — Customer Feedback Hooks and Observability

**When to run:** Before first paying customer goes live.
**Purpose:** Know how the product is used and where it breaks.

---

Add the infrastructure for understanding how the product is being used and where it's broken.

1. Frontend: integrate PostHog (self-hosted or cloud) for product analytics. Track key events:
   - Dashboard viewed
   - Site detail opened
   - Defect viewed, acknowledged, work-ordered
   - Report generated, downloaded
   - Time-to-first-action on dashboard
   - Feature errors (with stack traces)

2. Backend: integrate Sentry for error tracking, structlog with correlation IDs, request logging middleware.

3. In-app feedback widget: bottom-right floating button, opens a simple form ("What's working? What's not?"). Submissions go to a Slack webhook and a feedback table in the DB.

4. Add a "Help" page with a link to schedule a 30-min feedback session with the founder (Cal.com link).

5. Weekly digest email to admins: "Your team logged in X times this week, generated Y reports, found $Z in new defects." Reinforces value, drives habitual use.

## Acceptance criteria
- All key user actions are tracked in PostHog
- A deliberately thrown error in the frontend shows up in Sentry within 1 minute
- Feedback widget submission lands in Slack
- Weekly digest sends from a cron job and renders correctly in major email clients

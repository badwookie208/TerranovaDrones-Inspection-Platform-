"""API v1 router aggregation."""
from fastapi import APIRouter

from app.api.v1 import (
    assets,
    audit_log,
    clerk_webhooks,
    contractors,
    correlation,
    field,
    dashboard,
    defects,
    documents,
    feedback,
    inspections,
    invoices,
    leads,
    notifications,
    onboarding,
    ops,
    organizations,
    pilot_portal,
    pilots,
    quotes,
    reports,
    site_yoy,
    sites,
    users,
)

api_router = APIRouter()
api_router.include_router(organizations.router)
api_router.include_router(sites.router)
api_router.include_router(contractors.router)
api_router.include_router(field.router)
api_router.include_router(site_yoy.router)
api_router.include_router(assets.router)
api_router.include_router(inspections.router)
api_router.include_router(defects.router)
api_router.include_router(dashboard.router)
api_router.include_router(notifications.router)
api_router.include_router(documents.router)
api_router.include_router(correlation.router)
api_router.include_router(reports.router)
api_router.include_router(feedback.router)
api_router.include_router(audit_log.router)
api_router.include_router(users.router)
api_router.include_router(leads.router)
api_router.include_router(onboarding.router)
api_router.include_router(pilots.router)
api_router.include_router(pilot_portal.router)
api_router.include_router(ops.router)
api_router.include_router(quotes.router)
api_router.include_router(invoices.router)
api_router.include_router(clerk_webhooks.router)

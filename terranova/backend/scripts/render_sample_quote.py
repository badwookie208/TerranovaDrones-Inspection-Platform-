"""Render a sample quote PDF for visual review of the template.

Usage:
    python scripts/render_sample_quote.py [output_path]

Builds an in-memory Quote (no DB hit) with realistic-shaped data and
runs it through app.services.quote_pdf.render_quote_pdf, writing the
result to the given path (defaults to ./sample_quote.pdf).

Use this any time the template (app/reporting/templates/quote.html
or quote.css) is edited — re-run + open the PDF + iterate. Two
sample variants are written by default so you see both verticals +
both with/without line items.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Allow running as `python scripts/render_sample_quote.py` from terranova/backend
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("ENV", "test")
os.environ.setdefault("AUTH_DEV_BYPASS", "true")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova_test",
)

from uuid import uuid4  # noqa: E402

from app.db.models import Quote, QuoteLineItem, User, UserRole  # noqa: E402
from app.services.quote_pdf import render_quote_pdf  # noqa: E402


def _sample_rep(
    full_name: str = "Cody Reyes",
    email: str = "cody@terranovadrones.com",
    role: UserRole = UserRole.ADMIN,
) -> User:
    return User(
        id=uuid4(),
        organization_id=uuid4(),
        clerk_user_id="sample-rep",
        email=email,
        full_name=full_name,
        role=role,
    )


def _now() -> datetime:
    return datetime(2026, 6, 30, 14, 30, tzinfo=timezone.utc)


def _solar_sample() -> Quote:
    """Realistic solar quote with discount + travel surcharge."""
    rep = _sample_rep()
    q = Quote(
        created_by=rep.id,
        id=42,
        customer_name="Permian Sun Holdings",
        customer_email="ops@permian-sun.com",
        customer_company="Permian Sun Holdings LLC",
        customer_location="Midland, TX",
        vertical="solar",
        inputs={
            "vertical": "solar",
            "mw": 75.0,
            "inspections_per_year": 2,
            "travel_distance_miles": 180,
            "years": 1,
            "acreage": 320.5,
            "panel_count": 187_500,
            "array_type": "tracker",
            "vendor_mix": "multi",
        },
        tier_base_amount_usd=Decimal("3800.00"),
        total_amount_usd=Decimal("3950.00"),
        status="draft",
        expires_at=_now() + timedelta(days=60),
        created_at=_now(),
        updated_at=_now(),
        notes=None,
        pdf_s3_key=None,
    )
    q.created_by_user = rep
    q.line_items = [
        QuoteLineItem(
            id=1, position=0, label="Special payload (UV mapping for vegetation encroachment)",
            amount_usd=Decimal("450.00"), created_at=_now(),
        ),
        QuoteLineItem(
            id=2, position=1, label="Multi-year discount (3-year commitment)",
            amount_usd=Decimal("-300.00"), created_at=_now(),
        ),
    ]
    return q


def _substation_sample() -> Quote:
    """Substation quote with NERC CIP + UV add-on line items."""
    rep = _sample_rep("Mara Olsen", "mara@terranovadrones.com", UserRole.ADMIN)
    q = Quote(
        created_by=rep.id,
        id=43,
        customer_name="West Texas Power Cooperative",
        customer_email="reliability@wtxpower.coop",
        customer_company=None,
        customer_location="Odessa, TX",
        vertical="substation",
        inputs={
            "vertical": "substation",
            "substations": 4,
            "inspections_per_year": 1,
            "travel_distance_miles": 60,
            "years": 1,
            "bay_count": 16,
            "voltage_class": "hv",
            "nerc_cip_scope": "bcsi",
        },
        tier_base_amount_usd=Decimal("16900.00"),
        total_amount_usd=Decimal("19400.00"),
        status="sent",
        expires_at=_now() + timedelta(days=60),
        created_at=_now(),
        updated_at=_now(),
        notes="Confidential — BES Cyber System Information; do not redistribute.",
        pdf_s3_key=None,
    )
    q.created_by_user = rep
    q.line_items = [
        QuoteLineItem(
            id=10, position=0, label="NERC CIP compliance overhead (BCSI handling + escort)",
            amount_usd=Decimal("1800.00"), created_at=_now(),
        ),
        QuoteLineItem(
            id=11, position=1, label="UV corona inspection (DayCor add-on)",
            amount_usd=Decimal("700.00"), created_at=_now(),
        ),
    ]
    return q


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    for label, quote in [("solar", _solar_sample()), ("substation", _substation_sample())]:
        path = out_dir / f"sample_quote_{label}.pdf"
        pdf = render_quote_pdf(quote)
        path.write_bytes(pdf)
        print(f"  wrote {path}  ({len(pdf):,} bytes)")


if __name__ == "__main__":
    main()

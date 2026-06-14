"""
Portfolio + per-customer status dashboard.

Two modes:
    python -m tnv.dashboard                  # All customers, portfolio rollup
    python -m tnv.dashboard <customer-slug>  # Single customer, per-site detail

Reads:
    customers/<slug>/customer.toml           - portfolio definition
    sites/*/site.toml                        - per-site config (links to customer via slug)
    sites/*/analysis/summary.json            - last-pass anomaly count + $ loss
    sites/*/deliverable/*-report.pdf         - whether a customer-shipped deliverable exists

No external dependencies beyond what's already in the venv.
"""
from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional


# Cadence -> months offset for "next due" calculation
CADENCE_MONTHS = {
    "annual": 12,
    "semi-annual": 6,
    "quarterly": 3,
    "ad-hoc": None,
}


# ----- Data model -----

@dataclass
class CustomerProfile:
    slug: str
    legal_name: str
    trade_name: str
    portfolio_sites_contracted: int
    portfolio_mw_contracted: float
    cadence: str
    date_onboarded: str
    delivery_sla_hours: int

    @classmethod
    def load(cls, path: Path) -> "CustomerProfile":
        with open(path, "rb") as f:
            c = tomllib.load(f)
        return cls(
            slug=c.get("identity", {}).get("slug", path.parent.name),
            legal_name=c.get("identity", {}).get("legal_name", "(unnamed)"),
            trade_name=c.get("identity", {}).get("trade_name", ""),
            portfolio_sites_contracted=int(c.get("portfolio", {}).get("total_sites", 0)),
            portfolio_mw_contracted=float(c.get("portfolio", {}).get("total_capacity_mw", 0.0)),
            cadence=c.get("portfolio", {}).get("inspection_cadence", "ad-hoc"),
            date_onboarded=c.get("identity", {}).get("date_onboarded", ""),
            delivery_sla_hours=int(c.get("delivery", {}).get("delivery_sla_hours", 48)),
        )


@dataclass
class SiteRecord:
    path: Path
    short_id: str
    site_name: str
    customer_slug: str
    customer_name: str
    capacity_mw: float
    flight_date: str            # YYYY-MM-DD
    has_terra_output: bool
    has_analysis: bool
    has_deliverable_pdf: bool
    anomaly_count: Optional[int] = None
    high_severity_count: Optional[int] = None
    annual_loss_usd: Optional[float] = None
    affected_kw: Optional[float] = None

    @property
    def pipeline_status(self) -> str:
        """Where in the pipeline did this site stop? Check from end-state backward
        so a site that shipped is counted as delivered even if intermediate
        Terra artifacts are stored elsewhere."""
        if self.has_deliverable_pdf:
            return "delivered"
        if self.has_analysis:
            return "post-analysis"
        if self.has_terra_output:
            return "post-Terra"
        return "pre-processing"

    def next_due(self, cadence: str) -> Optional[date]:
        months = CADENCE_MONTHS.get(cadence)
        if months is None:
            return None
        try:
            d = datetime.strptime(self.flight_date, "%Y-%m-%d").date()
        except ValueError:
            return None
        # Add months by adjusting year + month; clamp day
        y, m = d.year + (d.month - 1 + months) // 12, (d.month - 1 + months) % 12 + 1
        return date(y, m, min(d.day, 28))   # 28 sidesteps Feb / month-end edge cases

    def status_for(self, cadence: str, today: date) -> str:
        if self.pipeline_status != "delivered":
            return "INCOMPLETE"
        nd = self.next_due(cadence)
        if nd is None:
            return "AD-HOC"
        days = (nd - today).days
        if days < 0:
            return f"OVERDUE {-days}d"
        if days < 30:
            return f"DUE {days}d"
        if days < 90:
            return f"upcoming {days}d"
        return f"OK ({days}d)"

    @classmethod
    def load(cls, site_dir: Path) -> Optional["SiteRecord"]:
        toml_path = site_dir / "site.toml"
        if not toml_path.exists():
            return None
        try:
            with open(toml_path, "rb") as f:
                cfg = tomllib.load(f)
        except Exception:
            return None

        terra_ortho = site_dir / "terra-project" / "map" / "result.tif"
        analysis = site_dir / "analysis" / "summary.json"
        deliverable_pdfs = list((site_dir / "deliverable").glob("*-inspection-report.pdf")) if (site_dir / "deliverable").is_dir() else []

        rec = cls(
            path=site_dir,
            short_id=cfg.get("site", {}).get("short_id", site_dir.name),
            site_name=cfg.get("site", {}).get("name", site_dir.name),
            customer_slug=cfg.get("customer", {}).get("slug", ""),
            customer_name=cfg.get("customer", {}).get("name", "(unknown)"),
            capacity_mw=float(cfg.get("site", {}).get("capacity_mw", 0.0)),
            flight_date=cfg.get("flight", {}).get("date", ""),
            has_terra_output=terra_ortho.exists(),
            has_analysis=analysis.exists(),
            has_deliverable_pdf=len(deliverable_pdfs) > 0,
        )
        if analysis.exists():
            try:
                with open(analysis, encoding="utf-8") as f:
                    s = json.load(f)
                rec.anomaly_count = int(s.get("anomaly_count", 0))
                rec.high_severity_count = int(s.get("high_severity_count", 0))
                rec.annual_loss_usd = float(s.get("annual_revenue_loss_usd", 0.0))
                rec.affected_kw = float(s.get("affected_kw", 0.0))
            except Exception:
                pass
        return rec


# ----- Repo scan -----

def find_repo_root(start: Optional[Path] = None) -> Path:
    here = (start or Path(__file__)).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "DESIGN.md").exists() and (parent / "tnv").is_dir():
            return parent
    raise RuntimeError(f"Could not locate repo root from {here}")


def load_all_customers(repo_root: Path) -> list[CustomerProfile]:
    cust_dir = repo_root / "customers"
    if not cust_dir.is_dir():
        return []
    out = []
    for d in sorted(cust_dir.iterdir()):
        if d.is_dir() and d.name != "_template" and (d / "customer.toml").exists():
            try:
                out.append(CustomerProfile.load(d / "customer.toml"))
            except Exception:
                continue
    return out


def load_all_sites(repo_root: Path, customer_slug: Optional[str] = None) -> list[SiteRecord]:
    sites_dir = repo_root / "sites"
    if not sites_dir.is_dir():
        return []
    out = []
    for d in sorted(sites_dir.iterdir()):
        if not d.is_dir():
            continue
        rec = SiteRecord.load(d)
        if rec is None:
            continue
        if customer_slug and rec.customer_slug != customer_slug:
            continue
        out.append(rec)
    # Sort by flight_date desc (most recent first), unknown dates last
    out.sort(key=lambda r: r.flight_date or "0000-00-00", reverse=True)
    return out


# ----- Rendering -----

def _bar(width: int = 70, char: str = "=") -> str:
    return char * width


def _fmt_money(v: Optional[float]) -> str:
    if v is None:
        return "-"
    return f"${v:,.0f}"


def _fmt_kw(v: Optional[float]) -> str:
    if v is None:
        return "-"
    return f"{v:.1f} kW"


def _fmt_count(v: Optional[int]) -> str:
    if v is None:
        return "-"
    return str(v)


def render_customer(profile: CustomerProfile, sites: list[SiteRecord], today: date) -> str:
    lines = []
    lines.append(_bar())
    lines.append(f" Customer: {profile.legal_name} ({profile.slug})")
    if profile.trade_name and profile.trade_name != profile.legal_name:
        lines.append(f"           dba {profile.trade_name}")
    lines.append(f" Portfolio: {profile.portfolio_sites_contracted} sites contracted, {profile.portfolio_mw_contracted:.0f} MW DC")
    lines.append(f" Cadence:   {profile.cadence}    Delivery SLA: {profile.delivery_sla_hours} h    Onboarded: {profile.date_onboarded or '-'}")
    lines.append(_bar())
    lines.append("")

    inspected_sites = [s for s in sites if s.customer_slug == profile.slug]

    if not inspected_sites:
        lines.append(f"  No inspections on record for this customer.")
        lines.append("")
        return "\n".join(lines)

    # Site table
    header = f"  {'Site':<32}  {'MW':>6}  {'Last flight':<11}  {'Next due':<11}  {'Status':<14}  {'Anom':>5}  {'High':>5}  {'$ loss/yr':>11}  {'Pipeline'}"
    lines.append(header)
    lines.append("  " + "-" * (len(header) - 2))
    for s in inspected_sites:
        nd = s.next_due(profile.cadence)
        nd_str = nd.isoformat() if nd else "-"
        lines.append(
            f"  {s.site_name[:32]:<32}  {s.capacity_mw:>6.1f}  "
            f"{s.flight_date or '-':<11}  {nd_str:<11}  "
            f"{s.status_for(profile.cadence, today):<14}  "
            f"{_fmt_count(s.anomaly_count):>5}  {_fmt_count(s.high_severity_count):>5}  "
            f"{_fmt_money(s.annual_loss_usd):>11}  {s.pipeline_status}"
        )

    # Rollup
    delivered = [s for s in inspected_sites if s.pipeline_status == "delivered"]
    incomplete = [s for s in inspected_sites if s.pipeline_status != "delivered"]
    overdue = [s for s in delivered if s.status_for(profile.cadence, today).startswith("OVERDUE")]
    due_30 = [s for s in delivered if s.status_for(profile.cadence, today).startswith("DUE")]
    upcoming = [s for s in delivered if s.status_for(profile.cadence, today).startswith("upcoming")]

    mw_inspected = sum(s.capacity_mw for s in delivered)
    anomalies = sum(s.anomaly_count or 0 for s in delivered)
    high_sev = sum(s.high_severity_count or 0 for s in delivered)
    total_loss = sum(s.annual_loss_usd or 0 for s in delivered)

    lines.append("")
    lines.append("  Rollup:")
    lines.append(f"    Sites delivered:           {len(delivered)} / {len(inspected_sites)} on record    ({len(incomplete)} incomplete)")
    lines.append(f"    MW inspected (delivered):  {mw_inspected:.1f}")
    if profile.portfolio_mw_contracted > 0:
        pct = 100.0 * mw_inspected / profile.portfolio_mw_contracted
        lines.append(f"    Portfolio coverage:        {pct:.0f}% of contracted {profile.portfolio_mw_contracted:.0f} MW")
    lines.append(f"    Total anomalies:           {anomalies}  ({high_sev} high-severity)")
    lines.append(f"    Total annual $ loss:       {_fmt_money(total_loss)}")
    lines.append("")
    lines.append("  Scheduling:")
    lines.append(f"    OVERDUE for inspection:    {len(overdue)} site(s)")
    if overdue:
        for s in overdue:
            lines.append(f"      - {s.site_name}  ({s.status_for(profile.cadence, today)})")
    lines.append(f"    Due within 30 days:        {len(due_30)} site(s)")
    if due_30:
        for s in due_30:
            lines.append(f"      - {s.site_name}  ({s.status_for(profile.cadence, today)})")
    lines.append(f"    Upcoming (30-90 days):     {len(upcoming)} site(s)")
    if incomplete:
        lines.append(f"    Pipeline incomplete:       {len(incomplete)} site(s)")
        for s in incomplete:
            lines.append(f"      - {s.site_name}  (stopped at: {s.pipeline_status})")
    lines.append("")
    return "\n".join(lines)


def render_portfolio(profiles: list[CustomerProfile], sites: list[SiteRecord], today: date) -> str:
    lines = []
    lines.append(_bar())
    lines.append(f" Terranova Drones -- Portfolio Dashboard   ({today.isoformat()})")
    lines.append(_bar())
    lines.append("")
    if not profiles:
        lines.append("  No customer profiles found in customers/.")
        lines.append("  Run: .\\bin\\tnv-new-customer.ps1 -CustomerName \"...\"")
        return "\n".join(lines)

    total_sites_on_record = len(sites)
    total_mw_contracted = sum(p.portfolio_mw_contracted for p in profiles)
    delivered = [s for s in sites if s.pipeline_status == "delivered"]
    mw_inspected = sum(s.capacity_mw for s in delivered)
    portfolio_anom = sum(s.anomaly_count or 0 for s in delivered)
    portfolio_loss = sum(s.annual_loss_usd or 0 for s in delivered)

    lines.append(f"  Customers:                 {len(profiles)}")
    lines.append(f"  Sites on record:           {total_sites_on_record}  ({len(delivered)} delivered)")
    lines.append(f"  MW under contract:         {total_mw_contracted:.0f}")
    lines.append(f"  MW inspected (delivered):  {mw_inspected:.1f}")
    if total_mw_contracted > 0:
        lines.append(f"  Coverage:                  {100*mw_inspected/total_mw_contracted:.0f}%")
    lines.append(f"  Total anomalies (latest):  {portfolio_anom}")
    lines.append(f"  Total $ loss surfaced:     {_fmt_money(portfolio_loss)}")
    lines.append("")
    lines.append("  By customer:")
    lines.append("")
    header = f"    {'Customer':<32}  {'Sites':>6}  {'MW':>6}  {'Cadence':<12}  {'Delivered':>9}  {'Overdue':>7}  {'Due 30d':>7}"
    lines.append(header)
    lines.append("    " + "-" * (len(header) - 4))
    for p in profiles:
        cust_sites = [s for s in sites if s.customer_slug == p.slug]
        cust_delivered = [s for s in cust_sites if s.pipeline_status == "delivered"]
        overdue = sum(1 for s in cust_delivered if s.status_for(p.cadence, today).startswith("OVERDUE"))
        due_30 = sum(1 for s in cust_delivered if s.status_for(p.cadence, today).startswith("DUE"))
        lines.append(
            f"    {p.legal_name[:32]:<32}  "
            f"{p.portfolio_sites_contracted:>6}  "
            f"{p.portfolio_mw_contracted:>6.0f}  "
            f"{p.cadence:<12}  "
            f"{len(cust_delivered):>9}  "
            f"{overdue:>7}  "
            f"{due_30:>7}"
        )
    lines.append("")

    # Upcoming work flat list across all customers
    cad_by_slug = {p.slug: p.cadence for p in profiles}
    upcoming_actions = []
    for s in delivered:
        cad = cad_by_slug.get(s.customer_slug, "ad-hoc")
        nd = s.next_due(cad)
        if nd is None:
            continue
        days = (nd - today).days
        if -1000 <= days <= 90:
            upcoming_actions.append((days, nd, s))
    upcoming_actions.sort(key=lambda x: x[0])

    lines.append("  Upcoming inspections (next 90 days + any overdue):")
    if not upcoming_actions:
        lines.append("    (none scheduled — no delivered sites in cadence window)")
    else:
        for days, nd, s in upcoming_actions:
            tag = "OVERDUE" if days < 0 else f"in {days}d"
            lines.append(f"    {nd.isoformat()}  {tag:<10}  {s.customer_name} -- {s.site_name}")
    lines.append("")
    return "\n".join(lines)


# ----- CLI -----

def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    repo = find_repo_root()
    today = date.today()
    profiles = load_all_customers(repo)
    sites = load_all_sites(repo)

    if len(sys.argv) >= 2 and sys.argv[1] not in ("-h", "--help"):
        slug = sys.argv[1]
        match = next((p for p in profiles if p.slug == slug), None)
        if match is None:
            print(f"No customer profile found with slug '{slug}'.", file=sys.stderr)
            print(f"Known: {', '.join(p.slug for p in profiles) or '(none)'}", file=sys.stderr)
            return 1
        print(render_customer(match, sites, today))
        return 0

    if len(sys.argv) >= 2 and sys.argv[1] in ("-h", "--help"):
        from tnv._cli_prog import resolve_prog
        prog = resolve_prog("python -m tnv.dashboard")
        print("usage:")
        print(f"  {prog}                  # all-customer portfolio rollup")
        print(f"  {prog} <customer-slug>  # single-customer detail")
        return 0

    print(render_portfolio(profiles, sites, today))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())

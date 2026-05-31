"""
Unit tests for tnv.dashboard (portfolio + per-customer text dashboard).

The module is a plain-text CLI dashboard, not Streamlit despite the name —
no st.* calls, all reachable by direct test.

Coverage:
  - CADENCE_MONTHS drift guard.
  - CustomerProfile.load happy path + missing-key defaulting.
  - SiteRecord:
      * pipeline_status property — all four states (delivered /
        post-analysis / post-Terra / pre-processing).
      * next_due() — cadence math + ad-hoc None + invalid date None.
      * status_for() — every branch (INCOMPLETE / AD-HOC / OVERDUE /
        DUE / upcoming / OK) keyed off (cadence, today).
      * load() — happy path with all files present, missing site.toml,
        unreadable TOML, missing analysis/summary.
  - find_repo_root — walks parents looking for DESIGN.md + tnv/.
  - load_all_customers — skips _template, missing customer.toml,
    unreadable.
  - load_all_sites — customer-slug filter, sort by flight_date desc.
  - Formatters: _fmt_money / _fmt_kw / _fmt_count handle None.
  - render_customer + render_portfolio — produce non-empty output with
    the expected headers / rollups.
  - CLI: --help, unknown slug -> exit 1, known slug, no-arg portfolio.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tnv import dashboard as d_mod
from tnv.dashboard import (
    CADENCE_MONTHS,
    CustomerProfile,
    SiteRecord,
    _fmt_count,
    _fmt_kw,
    _fmt_money,
    cli,
    find_repo_root,
    load_all_customers,
    load_all_sites,
    render_customer,
    render_portfolio,
)


# --------------------------------------------------------------------------- #
# Constants                                                                    #
# --------------------------------------------------------------------------- #


def test_cadence_months_matches_documented_contract() -> None:
    assert CADENCE_MONTHS == {
        "annual": 12,
        "semi-annual": 6,
        "quarterly": 3,
        "ad-hoc": None,
    }


# --------------------------------------------------------------------------- #
# CustomerProfile                                                              #
# --------------------------------------------------------------------------- #


def _write_customer_toml(path: Path, **overrides) -> None:
    """Write a customer.toml with sensible defaults; overrides win."""
    defaults = {
        "slug": "acme",
        "legal_name": "Acme Energy LLC",
        "trade_name": "Acme",
        "total_sites": 5,
        "total_capacity_mw": 350.0,
        "inspection_cadence": "annual",
        "date_onboarded": "2026-01-15",
        "delivery_sla_hours": 48,
    }
    defaults.update(overrides)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""
[identity]
slug          = "{defaults['slug']}"
legal_name    = "{defaults['legal_name']}"
trade_name    = "{defaults['trade_name']}"
date_onboarded = "{defaults['date_onboarded']}"

[portfolio]
total_sites           = {defaults['total_sites']}
total_capacity_mw     = {defaults['total_capacity_mw']}
inspection_cadence    = "{defaults['inspection_cadence']}"

[delivery]
delivery_sla_hours    = {defaults['delivery_sla_hours']}
""".strip(),
        encoding="utf-8",
    )


def test_customer_profile_load_happy_path(tmp_path) -> None:
    p = tmp_path / "acme" / "customer.toml"
    _write_customer_toml(p)
    profile = CustomerProfile.load(p)
    assert profile.slug == "acme"
    assert profile.legal_name == "Acme Energy LLC"
    assert profile.portfolio_sites_contracted == 5
    assert profile.portfolio_mw_contracted == 350.0
    assert profile.cadence == "annual"
    assert profile.delivery_sla_hours == 48


def test_customer_profile_load_defaults_for_empty_toml(tmp_path) -> None:
    """A nearly-empty customer.toml should fall back to safe defaults."""
    p = tmp_path / "empty" / "customer.toml"
    p.parent.mkdir(parents=True)
    p.write_text("# intentionally empty\n", encoding="utf-8")
    profile = CustomerProfile.load(p)
    # slug defaults to parent dir name when not set.
    assert profile.slug == "empty"
    assert profile.legal_name == "(unnamed)"
    assert profile.portfolio_sites_contracted == 0
    assert profile.portfolio_mw_contracted == 0.0
    assert profile.cadence == "ad-hoc"
    assert profile.delivery_sla_hours == 48  # default


# --------------------------------------------------------------------------- #
# SiteRecord — pure properties                                                 #
# --------------------------------------------------------------------------- #


def _make_site_rec(
    *, has_deliverable_pdf=False, has_analysis=False, has_terra_output=False,
    flight_date="2026-05-01", capacity_mw=100.0, customer_slug="acme",
) -> SiteRecord:
    return SiteRecord(
        path=Path("/site"),
        short_id="s1",
        site_name="Site One",
        customer_slug=customer_slug,
        customer_name="Acme",
        capacity_mw=capacity_mw,
        flight_date=flight_date,
        has_terra_output=has_terra_output,
        has_analysis=has_analysis,
        has_deliverable_pdf=has_deliverable_pdf,
    )


def test_pipeline_status_delivered_when_pdf_present() -> None:
    s = _make_site_rec(has_deliverable_pdf=True, has_analysis=True, has_terra_output=True)
    assert s.pipeline_status == "delivered"


def test_pipeline_status_post_analysis_when_analysis_no_pdf() -> None:
    s = _make_site_rec(has_analysis=True, has_terra_output=True)
    assert s.pipeline_status == "post-analysis"


def test_pipeline_status_post_terra_when_terra_only() -> None:
    s = _make_site_rec(has_terra_output=True)
    assert s.pipeline_status == "post-Terra"


def test_pipeline_status_pre_processing_when_nothing() -> None:
    assert _make_site_rec().pipeline_status == "pre-processing"


def test_next_due_annual_adds_12_months() -> None:
    s = _make_site_rec(flight_date="2026-05-15")
    assert s.next_due("annual") == date(2027, 5, 15)


def test_next_due_quarterly_adds_3_months() -> None:
    s = _make_site_rec(flight_date="2026-05-15")
    assert s.next_due("quarterly") == date(2026, 8, 15)


def test_next_due_semi_annual_adds_6_months() -> None:
    s = _make_site_rec(flight_date="2026-05-15")
    assert s.next_due("semi-annual") == date(2026, 11, 15)


def test_next_due_year_rolls_over_correctly() -> None:
    """Quarterly cadence from Nov 15 -> Feb 15 next year."""
    s = _make_site_rec(flight_date="2026-11-15")
    assert s.next_due("quarterly") == date(2027, 2, 15)


def test_next_due_day_clamped_to_28_to_avoid_feb_edge() -> None:
    """A site flown Jan 31 + 1 month would land on Feb 31 (invalid).
    Implementation clamps day to 28 to sidestep month-end edge cases."""
    s = _make_site_rec(flight_date="2026-01-31")
    assert s.next_due("quarterly") == date(2026, 4, 28)  # 31 clamped to 28


def test_next_due_ad_hoc_returns_none() -> None:
    s = _make_site_rec(flight_date="2026-05-15")
    assert s.next_due("ad-hoc") is None


def test_next_due_invalid_date_returns_none() -> None:
    s = _make_site_rec(flight_date="not-a-date")
    assert s.next_due("annual") is None


def test_next_due_unknown_cadence_returns_none() -> None:
    s = _make_site_rec(flight_date="2026-05-15")
    assert s.next_due("monthly") is None


# --------------------------------------------------------------------------- #
# status_for                                                                   #
# --------------------------------------------------------------------------- #


def test_status_for_incomplete_when_not_delivered() -> None:
    s = _make_site_rec(has_analysis=True)  # not delivered
    assert s.status_for("annual", date(2026, 5, 30)) == "INCOMPLETE"


def test_status_for_ad_hoc_when_delivered_no_cadence() -> None:
    s = _make_site_rec(has_deliverable_pdf=True, flight_date="2026-05-15")
    assert s.status_for("ad-hoc", date(2026, 5, 30)) == "AD-HOC"


def test_status_for_overdue() -> None:
    """Flight 14 months ago + annual cadence -> 2 months overdue."""
    s = _make_site_rec(has_deliverable_pdf=True, flight_date="2025-03-15")
    status = s.status_for("annual", date(2026, 5, 30))
    assert status.startswith("OVERDUE")


def test_status_for_due_within_30_days() -> None:
    """Flight 11 months ago + annual cadence -> due in ~30 days."""
    s = _make_site_rec(has_deliverable_pdf=True, flight_date="2025-06-15")
    status = s.status_for("annual", date(2026, 5, 30))
    assert status.startswith("DUE")


def test_status_for_upcoming_30_to_90_days() -> None:
    """Flight 10 months ago -> due in ~60 days."""
    s = _make_site_rec(has_deliverable_pdf=True, flight_date="2025-07-15")
    status = s.status_for("annual", date(2026, 5, 30))
    assert status.startswith("upcoming")


def test_status_for_ok_when_more_than_90_days_out() -> None:
    """Recent flight with annual cadence -> well over 90 days out."""
    s = _make_site_rec(has_deliverable_pdf=True, flight_date="2026-05-15")
    status = s.status_for("annual", date(2026, 5, 30))
    assert status.startswith("OK")


# --------------------------------------------------------------------------- #
# SiteRecord.load                                                              #
# --------------------------------------------------------------------------- #


def _make_site_dir(
    site_dir: Path, *,
    short_id="s1", site_name="Site One",
    customer_slug="acme", customer_name="Acme",
    capacity_mw=100.0, flight_date="2026-05-15",
    with_terra=False, with_analysis=False, with_deliverable_pdf=False,
    summary_overrides: dict | None = None,
) -> Path:
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "site.toml").write_text(
        f"""
[site]
short_id    = "{short_id}"
name        = "{site_name}"
capacity_mw = {capacity_mw}

[customer]
slug = "{customer_slug}"
name = "{customer_name}"

[flight]
date = "{flight_date}"
""".strip(),
        encoding="utf-8",
    )
    if with_terra:
        terra_dir = site_dir / "terra-project" / "map"
        terra_dir.mkdir(parents=True)
        (terra_dir / "result.tif").write_bytes(b"")
    if with_analysis:
        (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
        summary = {
            "anomaly_count": 5,
            "high_severity_count": 2,
            "annual_revenue_loss_usd": 1234.0,
            "affected_kw": 12.5,
        }
        if summary_overrides:
            summary.update(summary_overrides)
        (site_dir / "analysis" / "summary.json").write_text(
            json.dumps(summary), encoding="utf-8",
        )
    if with_deliverable_pdf:
        (site_dir / "deliverable").mkdir(parents=True, exist_ok=True)
        (site_dir / "deliverable" / f"{short_id}-inspection-report.pdf").write_bytes(b"%PDF-")
    return site_dir


def test_site_record_load_happy_path(tmp_path) -> None:
    site_dir = _make_site_dir(
        tmp_path / "s1", with_terra=True, with_analysis=True, with_deliverable_pdf=True,
    )
    rec = SiteRecord.load(site_dir)
    assert rec is not None
    assert rec.short_id == "s1"
    assert rec.has_terra_output is True
    assert rec.has_analysis is True
    assert rec.has_deliverable_pdf is True
    assert rec.anomaly_count == 5
    assert rec.high_severity_count == 2
    assert rec.annual_loss_usd == 1234.0


def test_site_record_load_returns_none_when_no_site_toml(tmp_path) -> None:
    site_dir = tmp_path / "empty-site"
    site_dir.mkdir()
    assert SiteRecord.load(site_dir) is None


def test_site_record_load_returns_none_on_malformed_toml(tmp_path) -> None:
    site_dir = tmp_path / "bad-toml"
    site_dir.mkdir()
    (site_dir / "site.toml").write_text("not valid toml [[", encoding="utf-8")
    assert SiteRecord.load(site_dir) is None


def test_site_record_load_pipeline_states_independent(tmp_path) -> None:
    """A site with only Terra output should report has_terra=True and
    has_analysis=False; pipeline_status='post-Terra'."""
    site_dir = _make_site_dir(tmp_path / "t1", with_terra=True)
    rec = SiteRecord.load(site_dir)
    assert rec.has_terra_output is True
    assert rec.has_analysis is False
    assert rec.has_deliverable_pdf is False
    assert rec.pipeline_status == "post-Terra"


def test_site_record_load_handles_corrupt_summary_json(tmp_path) -> None:
    """A site with summary.json present but malformed should still load
    (analysis fields stay None)."""
    site_dir = _make_site_dir(tmp_path / "x", with_analysis=True)
    (site_dir / "analysis" / "summary.json").write_text("not json", encoding="utf-8")
    rec = SiteRecord.load(site_dir)
    assert rec is not None
    assert rec.has_analysis is True  # file exists
    assert rec.anomaly_count is None  # but couldn't parse


# --------------------------------------------------------------------------- #
# find_repo_root                                                               #
# --------------------------------------------------------------------------- #


def test_find_repo_root_locates_real_repo() -> None:
    root = find_repo_root()
    assert (root / "DESIGN.md").exists()
    assert (root / "tnv").is_dir()


def test_find_repo_root_raises_when_no_marker(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="Could not locate repo root"):
        find_repo_root(tmp_path / "no-such-marker")


# --------------------------------------------------------------------------- #
# load_all_customers + load_all_sites                                          #
# --------------------------------------------------------------------------- #


def _make_repo(tmp_path: Path) -> Path:
    """Synthetic repo root with DESIGN.md + tnv/ markers + customers/ + sites/."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "DESIGN.md").write_text("x")
    (repo / "tnv").mkdir()
    (repo / "customers").mkdir()
    (repo / "sites").mkdir()
    return repo


def test_load_all_customers_returns_empty_when_dir_missing(tmp_path) -> None:
    repo = tmp_path / "repo-no-cust"
    repo.mkdir()
    assert load_all_customers(repo) == []


def test_load_all_customers_skips_template_directory(tmp_path) -> None:
    repo = _make_repo(tmp_path)
    _write_customer_toml(repo / "customers" / "_template" / "customer.toml",
                          slug="_template", legal_name="Template")
    _write_customer_toml(repo / "customers" / "acme" / "customer.toml",
                          slug="acme", legal_name="Acme")
    profiles = load_all_customers(repo)
    assert {p.slug for p in profiles} == {"acme"}


def test_load_all_customers_skips_dirs_without_toml(tmp_path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "customers" / "no-toml").mkdir()
    _write_customer_toml(repo / "customers" / "acme" / "customer.toml")
    assert [p.slug for p in load_all_customers(repo)] == ["acme"]


def test_load_all_customers_skips_unreadable_toml(tmp_path) -> None:
    repo = _make_repo(tmp_path)
    bad = repo / "customers" / "bad" / "customer.toml"
    bad.parent.mkdir(parents=True)
    bad.write_text("not valid toml [[", encoding="utf-8")
    _write_customer_toml(repo / "customers" / "good" / "customer.toml", slug="good")
    profiles = load_all_customers(repo)
    assert [p.slug for p in profiles] == ["good"]


def test_load_all_sites_filters_by_customer_slug(tmp_path) -> None:
    repo = _make_repo(tmp_path)
    _make_site_dir(repo / "sites" / "site-a", short_id="a", customer_slug="acme")
    _make_site_dir(repo / "sites" / "site-b", short_id="b", customer_slug="other")
    _make_site_dir(repo / "sites" / "site-c", short_id="c", customer_slug="acme")
    acme = load_all_sites(repo, customer_slug="acme")
    assert {s.short_id for s in acme} == {"a", "c"}


def test_load_all_sites_sorts_by_flight_date_desc(tmp_path) -> None:
    repo = _make_repo(tmp_path)
    _make_site_dir(repo / "sites" / "old", short_id="old", flight_date="2025-01-01")
    _make_site_dir(repo / "sites" / "mid", short_id="mid", flight_date="2026-01-01")
    _make_site_dir(repo / "sites" / "new", short_id="new", flight_date="2026-05-15")
    sites = load_all_sites(repo)
    assert [s.short_id for s in sites] == ["new", "mid", "old"]


def test_load_all_sites_returns_empty_when_sites_dir_missing(tmp_path) -> None:
    repo = tmp_path / "repo-no-sites"
    repo.mkdir()
    assert load_all_sites(repo) == []


# --------------------------------------------------------------------------- #
# Formatters                                                                   #
# --------------------------------------------------------------------------- #


def test_fmt_money_none_dash() -> None:
    assert _fmt_money(None) == "-"


def test_fmt_money_uses_dollar_and_commas() -> None:
    assert _fmt_money(1234567.0) == "$1,234,567"


def test_fmt_kw_none_dash() -> None:
    assert _fmt_kw(None) == "-"


def test_fmt_kw_one_decimal() -> None:
    assert _fmt_kw(12.345) == "12.3 kW"


def test_fmt_count_none_dash() -> None:
    assert _fmt_count(None) == "-"


def test_fmt_count_int() -> None:
    assert _fmt_count(42) == "42"


# --------------------------------------------------------------------------- #
# Rendering                                                                    #
# --------------------------------------------------------------------------- #


def test_render_customer_includes_name_and_rollup(tmp_path) -> None:
    p = tmp_path / "acme" / "customer.toml"
    _write_customer_toml(p, slug="acme", legal_name="Acme Energy LLC")
    profile = CustomerProfile.load(p)
    sites = [_make_site_rec(has_deliverable_pdf=True, customer_slug="acme")]
    out = render_customer(profile, sites, today=date(2026, 5, 30))
    assert "Acme Energy LLC" in out
    assert "Rollup" in out
    assert "Scheduling" in out


def test_render_customer_handles_no_inspections(tmp_path) -> None:
    p = tmp_path / "acme" / "customer.toml"
    _write_customer_toml(p, slug="acme")
    profile = CustomerProfile.load(p)
    out = render_customer(profile, sites=[], today=date(2026, 5, 30))
    assert "No inspections on record" in out


def test_render_portfolio_empty_customers(tmp_path) -> None:
    out = render_portfolio(profiles=[], sites=[], today=date(2026, 5, 30))
    assert "No customer profiles" in out


def test_render_portfolio_with_data(tmp_path) -> None:
    p = tmp_path / "acme" / "customer.toml"
    _write_customer_toml(p, slug="acme")
    profile = CustomerProfile.load(p)
    sites = [_make_site_rec(has_deliverable_pdf=True, customer_slug="acme")]
    out = render_portfolio([profile], sites, today=date(2026, 5, 30))
    assert "Portfolio Dashboard" in out
    assert "By customer" in out
    assert "Upcoming inspections" in out


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_no_args_renders_portfolio(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 0
    out = capsys.readouterr().out
    assert "Portfolio Dashboard" in out


def test_cli_help_flag(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog", "--help"])
    assert cli() == 0
    out = capsys.readouterr().out
    assert "usage:" in out
    assert "portfolio rollup" in out


def test_cli_unknown_customer_slug_exits_1(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog", "definitely-not-a-real-customer-slug"])
    assert cli() == 1
    err = capsys.readouterr().err
    assert "No customer profile" in err


def test_cli_known_customer_slug_renders_customer_view(
    monkeypatch, capsys, tmp_path,
) -> None:
    """Use a synthetic repo so the test doesn't depend on real customers/."""
    repo = _make_repo(tmp_path)
    _write_customer_toml(repo / "customers" / "acme" / "customer.toml",
                          slug="acme", legal_name="Acme Energy LLC")
    monkeypatch.setattr(d_mod, "find_repo_root", lambda: repo)
    monkeypatch.setattr("sys.argv", ["prog", "acme"])
    assert cli() == 0
    out = capsys.readouterr().out
    assert "Acme Energy LLC" in out

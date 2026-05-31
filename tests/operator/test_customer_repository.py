from __future__ import annotations

"""Pure-Python tests of :mod:`terranova_operator.services.customers`."""

from terranova_operator.services.customers import (
    load_customers,
    load_sites,
    orphan_sites,
    site_counts_by_customer,
    sites_for_customer,
)


def test_load_customers_skips_template_and_dirs_without_toml(synthetic_repo, tmp_path):
    (synthetic_repo / "customers" / "no-toml").mkdir()
    customers = load_customers(synthetic_repo)
    slugs = {c.slug for c in customers}
    assert slugs == {"acme", "permian"}


def test_customer_display_name_falls_back_to_legal_name(synthetic_repo):
    customers = {c.slug: c for c in load_customers(synthetic_repo)}
    assert customers["acme"].display_name == "Acme Energy"
    assert customers["permian"].display_name == "Orsted"


def test_load_sites_includes_orphans(synthetic_repo):
    sites = load_sites(synthetic_repo)
    short_ids = {s.short_id for s in sites}
    assert short_ids == {
        "acme-east-2026-03-15",
        "acme-west-2026-04-20",
        "permian-1-2026-05-01",
        "ghost-2026-05-22",
        "example-methane-2026-05-20",
    }


def test_site_counts_by_customer_skips_orphans(synthetic_repo):
    sites = load_sites(synthetic_repo)
    counts = site_counts_by_customer(sites)
    assert counts == {"acme": 2, "permian": 1, "terranova-demo": 1}


def test_sites_for_customer(synthetic_repo):
    sites = load_sites(synthetic_repo)
    acme_sites = sites_for_customer(sites, "acme")
    assert {s.short_id for s in acme_sites} == {
        "acme-east-2026-03-15",
        "acme-west-2026-04-20",
    }


def test_orphan_sites(synthetic_repo):
    customers = load_customers(synthetic_repo)
    sites = load_sites(synthetic_repo)
    orphans = orphan_sites(sites, {c.slug for c in customers})
    assert {s.short_id for s in orphans} == {
        "ghost-2026-05-22",
        "example-methane-2026-05-20",
    }


def test_missing_customers_dir_returns_empty(tmp_path):
    assert load_customers(tmp_path) == []
    assert load_sites(tmp_path) == []

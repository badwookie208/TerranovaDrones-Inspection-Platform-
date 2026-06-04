from __future__ import annotations

"""
TerranovaDrones — Detection Review UI
======================================
Single-page Streamlit app.
Read-mostly. Detection JSON is never modified. Review-state sidecar JSON at
`<analysis>/<domain>_review.json` is the only write surface, and that file is
the platform's per-detection audit trail.

Layout
------
Sidebar  : site selector, domain filter, confidence slider, class filter,
           review-status filter, reviewer-name override,
           include-rejected checkbox, generate report + refresh buttons.
Top      : unpublishable red banner OR green publishable badge.
Row 1    : summary metric cards + review-state count chips.
Row 2    : Folium map (markers by domain) + click-selected detail panel
           (includes review state badge, Approve/Reject/Reset buttons, notes,
           and a history expander).
Row 3    : filterable detection table (st.dataframe).
Bottom   : full record JSON expander for selected row.

Run:
    streamlit run frontend/app.py
"""

import json
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

import pandas as pd
import streamlit as st

from tnv.audit_log import emit as _audit_emit
from tnv.masking import (
    MaskingPolicy,
    apply_to_sidecar as _apply_to_sidecar,
    mask_audit_log_file as _mask_audit_log_file,
    pseudonymise as _pseudonymise,
)

# ---------------------------------------------------------------------------
# Resolve the repo root so this script works regardless of cwd.
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parent.parent

# Make sure the repo root is on sys.path so `frontend.*` imports resolve when
# Streamlit launches the file directly (it does not always add the parent dir).
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from frontend.domain_config import DOMAIN_CONFIGS, DOMAIN_ORDER
from frontend.review_data import (
    discover_sites,
    load_summary,
    load_all_detections,
    load_detections,
    load_review_states,
    update_review_state,
    get_review_status,
)
from frontend.report import build_site_report

_VIEW_DETECTION_REVIEW = "Detection Review"
_VIEW_CUSTOMER_PDF = "Customer PDF"
_VIEW_OPTIONS = (_VIEW_DETECTION_REVIEW, _VIEW_CUSTOMER_PDF)

# ---------------------------------------------------------------------------
# Page config — must be the first Streamlit call.
# Wrapped in try/except because Streamlit raises
# ``StreamlitSetPageConfigMustBeFirstCommandError`` on script reruns when the
# page config was already set in an earlier run; the error is harmless and
# would otherwise crash the whole render.
# ---------------------------------------------------------------------------
try:
    st.set_page_config(
        page_title="TerranovaDrones — Detection Review",
        page_icon=":satellite:",
        layout="wide",
    )
except Exception:
    pass


# ---------------------------------------------------------------------------
# View-switcher (added 2026-06-04 alongside the customer-PDF intake flow).
# The Detection Review surface is the default; the Customer PDF surface
# is a separate page rendered by frontend.customer_pdf_review.render.
# The switcher is at the top of the sidebar so it's always visible without
# scrolling past the existing filter widgets.
# ---------------------------------------------------------------------------
_view = st.sidebar.radio(
    "View",
    _VIEW_OPTIONS,
    index=0,
    key="frontend_view_switcher",
)
if _view == _VIEW_CUSTOMER_PDF:
    from frontend.customer_pdf_review import render as _render_customer_pdf

    _render_customer_pdf(_REPO_ROOT)
    st.stop()

# ---------------------------------------------------------------------------
# Soft-import streamlit-folium + folium (optional at import time so the app
# still loads with a degraded-map message if the packages are missing).
# ---------------------------------------------------------------------------
try:
    import folium
    from streamlit_folium import st_folium

    _FOLIUM_AVAILABLE = True
except ImportError:
    _FOLIUM_AVAILABLE = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _truncate_id(uid: str, n: int = 8) -> str:
    """Return the first n characters of a detection_id UUID string."""
    return uid[:n] if uid else ""


def _fmt_float(val: object, decimals: int = 2) -> str:
    if val is None:
        return "—"
    try:
        return f"{float(val):.{decimals}f}"
    except (TypeError, ValueError):
        return str(val)


def _status_badge_html(status: str) -> str:
    """Return a small HTML badge string for inline display in st.markdown."""
    colours = {
        "approved": ("background:#27ae60;color:#fff", "APPROVED"),
        "rejected": ("background:#c0392b;color:#fff", "REJECTED"),
        "pending":  ("background:#95a5a6;color:#fff", "PENDING"),
    }
    style, label = colours.get(status, ("background:#95a5a6;color:#fff", status.upper()))
    return (
        f'<span style="{style};padding:2px 10px;border-radius:10px;'
        f'font-size:0.75rem;font-weight:700;letter-spacing:0.04em;">{label}</span>'
    )


def _default_reviewer() -> str:
    """Return the OS username or a safe fallback."""
    return os.environ.get("USERNAME") or os.environ.get("USER") or "operator"


def _build_map(detections: list[dict], selected_id: str | None) -> "folium.Map | None":
    """Build a Folium map centred on the detection bounding box."""
    if not _FOLIUM_AVAILABLE:
        return None

    # Filter to records with valid centroids.
    plottable = [
        d for d in detections
        if d.get("centroid_lat") is not None and d.get("centroid_lon") is not None
    ]
    if not plottable:
        return None

    lats = [d["centroid_lat"] for d in plottable]
    lons = [d["centroid_lon"] for d in plottable]
    centre_lat = (min(lats) + max(lats)) / 2.0
    centre_lon = (min(lons) + max(lons)) / 2.0

    m = folium.Map(
        location=[centre_lat, centre_lon],
        zoom_start=14,
        tiles="OpenStreetMap",
    )

    domain_colours = {k: v.marker_colour for k, v in DOMAIN_CONFIGS.items()}

    for det in plottable:
        domain = det.get("domain", "methane")
        colour = domain_colours.get(domain, "gray")
        det_id = det.get("detection_id", "")
        is_selected = det_id == selected_id

        # Slightly larger radius + different fill for the selected marker.
        radius = 14 if is_selected else 9
        fill_opacity = 0.95 if is_selected else 0.7

        review_status = det.get("_review_status", "pending")
        popup_lines = [
            f"<b>{det_id[:8]}</b>",
            f"Domain: {domain}",
            f"Status: {review_status}",
        ]
        # Domain-specific quick info in the popup.
        if domain == "methane":
            popup_lines.append(f"Class: {det.get('regulatory_class', '—')}")
            popup_lines.append(f"Conf: {_fmt_float(det.get('confidence'))}")
        elif domain == "solar":
            popup_lines.append(f"Head: {det.get('head_key', '—')}")
            popup_lines.append(f"ΔT: {_fmt_float(det.get('delta_t_c'))} °C")
        elif domain == "substation":
            popup_lines.append(f"Component: {det.get('component_class', '—')}")
            popup_lines.append(f"Severity: {det.get('severity_tier', '—')}")
        elif domain == "agriculture":
            popup_lines.append(f"Vigor: {det.get('vigor_class', '—')}")
            popup_lines.append(f"NDVI: {_fmt_float(det.get('mean_ndvi'), 3)}")

        folium.CircleMarker(
            location=[det["centroid_lat"], det["centroid_lon"]],
            radius=radius,
            color=colour,
            fill=True,
            fill_color=colour,
            fill_opacity=fill_opacity,
            tooltip=det_id[:8],
            popup=folium.Popup("<br>".join(popup_lines), max_width=220),
        ).add_to(m)

    return m


def _build_table_row(det: dict) -> dict:
    """
    Flatten a detection record into the unified table row dict.

    The 'class_or_type' column carries whichever domain-specific class field
    is non-null: regulatory_class, head_key, severity_tier, or vigor_class.
    primary_metric carries delta_t_c / delta_t_phase_c / estimated_leak_rate_kg_hr / mean_ndvi.
    """
    domain = det.get("domain", "")
    class_val = (
        det.get("regulatory_class")
        or det.get("head_key")
        or det.get("severity_tier")
        or det.get("vigor_class")
        or "—"
    )
    metric_val = (
        det.get("delta_t_c")
        if domain == "solar"
        else det.get("delta_t_phase_c")
        if domain == "substation"
        else det.get("estimated_leak_rate_kg_hr")
        if domain == "methane"
        else det.get("mean_ndvi")
        if domain == "agriculture"
        else None
    )
    return {
        "detection_id": _truncate_id(det.get("detection_id", "")),
        "full_id": det.get("detection_id", ""),
        "domain": domain,
        "class_or_type": class_val,
        "confidence": det.get("confidence"),
        "primary_metric": metric_val,
        "model_version": det.get("model_version", ""),
        "created_at_utc": det.get("created_at_utc", ""),
        "review_status": det.get("_review_status", "pending"),
    }


# ---------------------------------------------------------------------------
# Report generation helper
# ---------------------------------------------------------------------------

def _do_generate_report(
    site_dir: Path,
    summaries: dict,
    site_is_unpublishable: bool,
    include_rejected: bool = False,
) -> None:
    """
    Build the HTML report, write it to disk, and render a download button
    plus a status message in the Streamlit main panel.

    This function is the ONLY place that handles file I/O for the report and
    the Streamlit download button — report.py is kept free of Streamlit calls.

    Also copies each domain's <domain>_review.json sidecar (if it exists) into
    the deliverable directory so the audit trail travels with the report.
    """
    import re as _re
    import shutil as _shutil

    # Derive the site short_id for the filename; also read masking policy.
    short_id = site_dir.name
    toml_data: dict = {}
    toml_path = site_dir / "site.toml"
    if toml_path.exists():
        try:
            try:
                import tomllib  # type: ignore[import]
            except ImportError:
                import tomli as tomllib  # type: ignore[import,no-redef]
            toml_data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            short_id = toml_data.get("site", {}).get("short_id", short_id)
        except Exception:
            pass

    # Read masking policy from site.toml [masking] block.
    masking_policy = MaskingPolicy.from_site_toml(toml_data)

    # Sanitise short_id so it is safe as a filename component.
    safe_id = _re.sub(r"[^\w\-]", "_", short_id)
    filename = f"{safe_id}-review-report.html"

    # Decide output directory based on publishability gate.
    if site_is_unpublishable:
        out_dir = site_dir / "deliverable_unpublishable"
    else:
        out_dir = site_dir / "deliverable"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / filename

    # Load detections for all domains (already enriched with centroid fields).
    detections_by_domain: dict[str, list[dict]] = {}
    from frontend.review_data import _centroid_from_geometry
    for domain in DOMAIN_ORDER:
        domain_dets = load_detections(site_dir, domain)
        enriched: list[dict] = []
        for rec in domain_dets:
            rec = dict(rec)
            rec["domain"] = domain
            if "centroid_lat" not in rec or rec.get("centroid_lat") is None:
                rec["centroid_lat"], rec["centroid_lon"] = _centroid_from_geometry(
                    rec.get("geometry")
                )
            enriched.append(rec)
        detections_by_domain[domain] = enriched

    # Load review states for all domains.
    review_states_by_domain: dict[str, dict] = {}
    for domain in DOMAIN_ORDER:
        review_states_by_domain[domain] = load_review_states(site_dir, domain)

    # Build the HTML (pass masking policy when non-noop).
    with st.spinner("Building report…"):
        try:
            html_bytes = build_site_report(
                site_dir=site_dir,
                summaries=summaries,
                detections_by_domain=detections_by_domain,
                review_states_by_domain=review_states_by_domain,
                include_rejected=include_rejected,
                include_pending=True,
                masking_policy=masking_policy if not masking_policy.is_noop else None,
            )
        except Exception as exc:
            st.error(f"Report generation failed: {exc}")
            return

    # Write to disk (overwrite if exists — intentional).
    try:
        out_path.write_bytes(html_bytes)
    except OSError as exc:
        st.error(f"Could not write report to {out_path}: {exc}")
        return

    # Audit log: deliverable.written for the HTML report.
    _site_summary = next(iter(summaries.values()), {}) if summaries else {}
    _audit_emit(
        site_dir=site_dir,
        event_type="deliverable.written",
        severity="info",
        tenant_id=_site_summary.get("tenant_id", ""),
        site_id=_site_summary.get("site_id", ""),
        mission_id=_site_summary.get("mission_id", ""),
        domain="frontend",
        actor="frontend.app._do_generate_report",
        details={
            "path": str(out_path),
            "publishable_or_unpublishable": (
                "unpublishable" if site_is_unpublishable else "publishable"
            ),
            "export_key": "html_report",
            "filename": filename,
        },
    )

    # Copy each domain's review sidecar JSON into the deliverable directory
    # so the audit trail travels with the customer-facing report.
    # When masking_policy.pseudonymise_reviewer is True, apply pseudonymisation
    # to the reviewer field of every state entry + history entry in the COPY
    # only. The original analysis/<domain>_review.json is NEVER modified.
    analysis_dir = site_dir / "analysis"
    for domain in DOMAIN_ORDER:
        sidecar_src = analysis_dir / f"{domain}_review.json"
        if not sidecar_src.exists():
            continue
        sidecar_dst = out_dir / f"{domain}_review.json"
        try:
            if not masking_policy.is_noop and (
                masking_policy.pseudonymise_reviewer
                or masking_policy.redact_review_history_reviewer
                or masking_policy.redact_review_history_notes
            ):
                # Load, apply sidecar masking (reviewer pseudonymisation +
                # history deep-walk), write masked copy.
                # The original analysis/<domain>_review.json is NEVER modified.
                raw = sidecar_src.read_text(encoding="utf-8")
                doc = json.loads(raw)
                masked_doc = _apply_to_sidecar(doc, masking_policy)
                states = masked_doc.get("states", {})
                masked_json = json.dumps(masked_doc, indent=2, default=str)
                sidecar_dst.write_text(masked_json, encoding="utf-8")
                # Emit data.masked audit event for the sidecar copy.
                _site_summary = next(iter(summaries.values()), {}) if summaries else {}
                _audit_emit(
                    site_dir=site_dir,
                    event_type="data.masked",
                    severity="notice",
                    tenant_id=_site_summary.get("tenant_id", ""),
                    site_id=_site_summary.get("site_id", ""),
                    mission_id=_site_summary.get("mission_id", ""),
                    domain=domain,
                    actor="frontend.app._do_generate_report",
                    details={
                        "deliverable_path": str(sidecar_dst),
                        "policy_summary": {
                            "coordinate_precision_m": masking_policy.coordinate_precision_m,
                            "pseudonymise_tenant_id": masking_policy.pseudonymise_tenant_id,
                            "pseudonymise_reviewer": masking_policy.pseudonymise_reviewer,
                            "redact_review_history_reviewer": masking_policy.redact_review_history_reviewer,
                            "redact_review_history_notes": masking_policy.redact_review_history_notes,
                            "redact_metadata_keys": list(masking_policy.redact_metadata_keys),
                            "salt_hash": _pseudonymise(masking_policy.salt, salt="audit-witness")[:8],
                        },
                        "records_masked_count": len(states),
                    },
                )
            else:
                _shutil.copy2(sidecar_src, sidecar_dst)
        except OSError as exc:
            st.warning(f"Could not copy {sidecar_src.name} to deliverable dir: {exc}")
        except Exception as exc:
            st.warning(f"Could not apply masking to {sidecar_src.name}: {exc}")

    # Emit data.masked audit event for the HTML report itself when masking is active.
    if not masking_policy.is_noop:
        _site_summary = next(iter(summaries.values()), {}) if summaries else {}
        _audit_emit(
            site_dir=site_dir,
            event_type="data.masked",
            severity="notice",
            tenant_id=_site_summary.get("tenant_id", ""),
            site_id=_site_summary.get("site_id", ""),
            mission_id=_site_summary.get("mission_id", ""),
            domain="frontend",
            actor="frontend.app._do_generate_report",
            details={
                "deliverable_path": str(out_path),
                "policy_summary": {
                    "coordinate_precision_m": masking_policy.coordinate_precision_m,
                    "pseudonymise_tenant_id": masking_policy.pseudonymise_tenant_id,
                    "pseudonymise_reviewer": masking_policy.pseudonymise_reviewer,
                    "redact_metadata_keys": list(masking_policy.redact_metadata_keys),
                    "salt_hash": _pseudonymise(masking_policy.salt, salt="audit-witness")[:8],
                },
                "records_masked_count": sum(
                    len(detections_by_domain.get(d, [])) for d in DOMAIN_ORDER
                ),
            },
        )

    # ------------------------------------------------------------------
    # Audit-log masked export — copy <site_dir>/analysis/audit_log.jsonl
    # into the deliverable directory as a masked JSONL, then emit one
    # audit_log.exported_masked event recording the operation.
    # The source audit_log.jsonl is NEVER modified.
    # Best-effort: a failure logs at ERROR and writes a sentinel file;
    # it does NOT crash the report-generation flow.
    # ------------------------------------------------------------------
    _audit_log_src = site_dir / "analysis" / "audit_log.jsonl"
    if _audit_log_src.exists():
        _audit_log_dst = out_dir / "audit_log.jsonl"
        try:
            _audit_summary = _mask_audit_log_file(
                source_path=_audit_log_src,
                output_path=_audit_log_dst,
                policy=masking_policy,
            )
            # Emit audit_log.exported_masked — policy_summary carries
            # witness fields only (salt_witness hash, never the salt itself).
            _site_summary = next(iter(summaries.values()), {}) if summaries else {}
            _audit_emit(
                site_dir=site_dir,
                event_type="audit_log.exported_masked",
                severity="notice",
                tenant_id=_site_summary.get("tenant_id", ""),
                site_id=_site_summary.get("site_id", ""),
                mission_id=_site_summary.get("mission_id", ""),
                domain="frontend",
                actor="frontend.app._do_generate_report",
                details={
                    "source_path": _audit_summary["source_path"],
                    "output_path": _audit_summary["output_path"],
                    "total_lines_read": _audit_summary["total_lines_read"],
                    "lines_masked": _audit_summary["lines_masked"],
                    "lines_skipped_malformed": _audit_summary["lines_skipped_malformed"],
                    "policy_summary": _audit_summary["policy_summary"],
                },
            )
        except Exception as exc:
            logger.error(
                "frontend.app._do_generate_report: audit-log masking failed for %s: %s",
                _audit_log_src,
                exc,
            )
            try:
                (_audit_log_dst.parent / "audit_log.MASK_FAILED.txt").write_text(
                    f"Audit-log masked export failed: {exc}\n"
                    f"Source: {_audit_log_src}\n"
                    f"Target: {_audit_log_dst}\n",
                    encoding="utf-8",
                )
            except OSError:
                pass

    # Status messages.
    if site_is_unpublishable:
        st.error(
            f"Report written to **unpublishable** path: `{out_path}`  \n"
            "Do **NOT** deliver this file to the customer."
        )
    else:
        st.success(f"Report written to: `{out_path}`")

    # Download button — operator can also pull the file directly.
    st.download_button(
        label="Download report HTML",
        data=html_bytes,
        file_name=filename,
        mime="text/html",
    )


# ---------------------------------------------------------------------------
# Main app
# ---------------------------------------------------------------------------

def main() -> None:
    # ------------------------------------------------------------------
    # Sidebar — site + filter controls
    # ------------------------------------------------------------------
    with st.sidebar:
        st.title("TerranovaDrones")
        st.caption("Detection Review UI")
        st.divider()

        if st.button("Refresh site list"):
            st.cache_data.clear()

        sites = discover_sites(_REPO_ROOT)
        if not sites:
            st.error(
                "No qualifying sites found under sites/. "
                "Run scripts/generate_review_demo_data.py first."
            )
            st.stop()

        site_labels = [label for label, _ in sites]
        selected_label = st.selectbox("Site", site_labels, index=0)
        site_dir = next(p for label, p in sites if label == selected_label)

        st.divider()
        st.subheader("Filters")

        all_domain_labels = ["(all domains)"] + [
            DOMAIN_CONFIGS[d].label for d in DOMAIN_ORDER
        ]
        selected_domain_label = st.selectbox("Domain", all_domain_labels, index=0)
        if selected_domain_label == "(all domains)":
            active_domains = DOMAIN_ORDER
        else:
            active_domains = [
                d for d in DOMAIN_ORDER
                if DOMAIN_CONFIGS[d].label == selected_domain_label
            ]

        conf_min = st.slider(
            "Min confidence", min_value=0.0, max_value=1.0, value=0.0, step=0.05
        )

        st.caption(
            "Class filter applies to: regulatory_class (methane), "
            "head_key (solar), severity_tier (substation), vigor_class (ag)."
        )
        class_filter_text = st.text_input(
            "Class / tier contains", value="", placeholder="e.g. high, critical"
        )

        # Review-status filter.
        st.divider()
        st.subheader("Review status filter")
        review_status_options = st.multiselect(
            "Show detections with status",
            options=["approved", "pending", "rejected"],
            default=["approved", "pending", "rejected"],
        )

        # Reviewer name widget.
        st.divider()
        _default_name = _default_reviewer()
        st.caption(
            f"Reviewer name auto-set to `$env:USERNAME` (`{_default_name}`) — override below."
        )
        reviewer_name = st.text_input(
            "Reviewer name", value=_default_name
        )

        # ------------------------------------------------------------------
        # Bulk actions expander — placed BELOW filters, ABOVE report button.
        # The actual write loop fires in the main body after `filtered` is
        # computed; here we only capture intent into session_state.
        # ------------------------------------------------------------------
        st.divider()
        with st.expander("Bulk actions", expanded=False):
            # We cannot reference `filtered` yet (data loads after the sidebar
            # block), so we replicate the filter logic here on a lightweight
            # version to compute the count.  We do this by reading the widget
            # values that were already captured above (active_domains,
            # conf_min, class_filter_text, review_status_options).
            # The preview count uses load_all_detections if data is cached,
            # but falls back gracefully to 0.
            try:
                _preview_raw = load_all_detections(site_dir, domains=DOMAIN_ORDER)
                _preview_states: dict[str, dict] = {
                    d: load_review_states(site_dir, d) for d in DOMAIN_ORDER
                }
                _preview: list[dict] = []
                for _det in _preview_raw:
                    _d = _det.get("domain", "")
                    _st = _preview_states.get(_d, {})
                    _annotated = dict(_det)
                    _annotated["_review_status"] = get_review_status(_st, _det.get("detection_id", ""))
                    _preview.append(_annotated)
                _preview = [x for x in _preview if x.get("domain") in active_domains]
                _preview = [x for x in _preview if (x.get("confidence") or 0.0) >= conf_min]
                if class_filter_text.strip():
                    _needle = class_filter_text.strip().lower()
                    _preview = [
                        x for x in _preview
                        if any(
                            _needle in str(x.get(f, "") or "").lower()
                            for f in ("regulatory_class", "head_key", "severity_tier", "vigor_class")
                        )
                    ]
                if review_status_options:
                    _preview = [
                        x for x in _preview
                        if x.get("_review_status", "pending") in review_status_options
                    ]
                _bulk_count = len(_preview)
            except Exception:
                _bulk_count = 0

            st.markdown(
                "Bulk actions apply to the currently filtered set of "
                f"**{_bulk_count}** detections "
                "(top-down: domain filter → confidence slider → class filter → "
                "review-state filter). Each detection's state change is recorded "
                "individually with the reviewer name and timestamp; history is preserved."
            )
            st.caption(f"Will affect {_bulk_count} detections.")

            # Notes input for the bulk action.
            _bulk_notes = st.text_area(
                "Notes (applied to every detection in the bulk action)",
                value="",
                height=80,
                key="_bulk_notes_input",
                placeholder="Optional notes applied to every detection in this bulk action…",
            )

            # Determine which button was clicked and gate on confirmation.
            _bulk_disabled = _bulk_count == 0
            if _bulk_disabled:
                st.caption("No detections match the current filters.")

            # We render three buttons and a confirmation checkbox.
            # The checkbox label changes dynamically based on which button
            # is pending (we track intent via session_state).
            _pending_bulk_status: str | None = st.session_state.get("_bulk_pending_status")
            _checkbox_label = (
                f"Yes, I understand this will mark {_bulk_count} detections as "
                f"{_pending_bulk_status.upper()}"
                if _pending_bulk_status
                else f"Yes, I understand this will mark {_bulk_count} detections"
            )
            _bulk_confirmed = st.checkbox(
                _checkbox_label,
                value=False,
                key="_bulk_confirm_checkbox",
                disabled=_bulk_disabled,
            )

            _btn_col1, _btn_col2, _btn_col3 = st.columns(3)
            with _btn_col1:
                if st.button(
                    "Approve all",
                    type="primary",
                    disabled=_bulk_disabled or not _bulk_confirmed,
                    key="_bulk_approve_btn",
                ):
                    st.session_state["_bulk_action"] = {
                        "status": "approved",
                        "notes": _bulk_notes,
                        "reviewer": reviewer_name,
                    }
                    st.session_state["_bulk_pending_status"] = None

            with _btn_col2:
                if st.button(
                    "Reject all",
                    type="secondary",
                    disabled=_bulk_disabled or not _bulk_confirmed,
                    key="_bulk_reject_btn",
                ):
                    st.session_state["_bulk_action"] = {
                        "status": "rejected",
                        "notes": _bulk_notes,
                        "reviewer": reviewer_name,
                    }
                    st.session_state["_bulk_pending_status"] = None

            with _btn_col3:
                if st.button(
                    "Reset to pending",
                    disabled=_bulk_disabled or not _bulk_confirmed,
                    key="_bulk_reset_btn",
                ):
                    st.session_state["_bulk_action"] = {
                        "status": "pending",
                        "notes": _bulk_notes,
                        "reviewer": reviewer_name,
                    }
                    st.session_state["_bulk_pending_status"] = None

        # ------------------------------------------------------------------
        # Generate report + refresh buttons — placed BELOW bulk expander.
        # ------------------------------------------------------------------
        st.divider()
        if st.button("Generate report", type="primary"):
            st.session_state["_generate_report"] = True

        # Checkbox to include rejected detections in the report (audit mode).
        include_rejected_in_report = st.checkbox(
            "Include rejected detections (audit-only)",
            value=False,
            help="Flip this on for internal reviews / regulator-facing audit reports.",
        )

    # ------------------------------------------------------------------
    # Load data for the selected site
    # ------------------------------------------------------------------
    all_detections_raw = load_all_detections(site_dir, domains=DOMAIN_ORDER)

    # Load review states for all domains, then annotate each detection.
    review_states_by_domain: dict[str, dict] = {}
    for domain in DOMAIN_ORDER:
        review_states_by_domain[domain] = load_review_states(site_dir, domain)

    # Annotate each detection with its review status.
    all_detections: list[dict] = []
    for det in all_detections_raw:
        domain = det.get("domain", "")
        states = review_states_by_domain.get(domain, {})
        annotated = dict(det)
        annotated["_review_status"] = get_review_status(states, det.get("detection_id", ""))
        all_detections.append(annotated)

    # Load all summaries (we show them all in the cards).
    summaries: dict[str, dict] = {}
    for domain in DOMAIN_ORDER:
        s = load_summary(site_dir, domain)
        if s:
            summaries[domain] = s

    # Determine overall unpublishable status: any domain that has a summary
    # with unpublishable=True makes the whole site banner red.
    unpublishable_entries: list[tuple[str, list[str]]] = []
    for domain, s in summaries.items():
        if s.get("unpublishable"):
            reasons = s.get("unpublishable_reasons") or []
            unpublishable_entries.append((domain, reasons))

    site_is_unpublishable = bool(unpublishable_entries)

    # ------------------------------------------------------------------
    # Unpublishable banner
    # ------------------------------------------------------------------
    if site_is_unpublishable:
        banner_lines = ["**UNPUBLISHABLE — DO NOT DELIVER TO CUSTOMER**", ""]
        for domain, reasons in unpublishable_entries:
            banner_lines.append(f"**{DOMAIN_CONFIGS[domain].label}:**")
            for r in reasons:
                banner_lines.append(f"- {r}")
        st.error("\n".join(banner_lines))
    else:
        st.success("All loaded domains are publishable.")

    # ------------------------------------------------------------------
    # Summary metric cards
    # ------------------------------------------------------------------
    st.subheader(f"Site: {selected_label}")

    total_detections = sum(s.get("detection_count", 0) for s in summaries.values())
    total_extractions = sum(s.get("total_extractions", 0) for s in summaries.values())
    all_model_versions: set[str] = set()
    for s in summaries.values():
        for mv in s.get("model_versions") or []:
            all_model_versions.add(mv)

    # completed_at: take the most recent across all domains
    completed_ats = [
        s["completed_at_utc"] for s in summaries.values() if "completed_at_utc" in s
    ]
    completed_at_display = max(completed_ats) if completed_ats else "—"

    # Compute review state counts across ALL detections (across all domains).
    _n_approved = sum(1 for d in all_detections if d.get("_review_status") == "approved")
    _n_rejected = sum(1 for d in all_detections if d.get("_review_status") == "rejected")
    _n_pending  = sum(1 for d in all_detections if d.get("_review_status") == "pending")

    cols = st.columns(4)
    cols[0].metric("Detections", total_detections)
    cols[1].metric("Total extractions", total_extractions)
    cols[2].metric("Model versions", len(all_model_versions))
    cols[3].metric("Completed at (UTC)", completed_at_display[:16] if completed_at_display != "—" else "—")

    # Review-state count chips (mini metrics row).
    chip_cols = st.columns(3)
    chip_cols[0].markdown(
        f"<div style='background:#eafaf1;border-radius:6px;padding:8px 12px;text-align:center;'>"
        f"<span style='font-size:1.5rem;font-weight:700;color:#27ae60;'>{_n_approved}</span><br>"
        f"<span style='font-size:0.72rem;color:#6b7280;text-transform:uppercase;'>Approved</span></div>",
        unsafe_allow_html=True,
    )
    chip_cols[1].markdown(
        f"<div style='background:#fdedec;border-radius:6px;padding:8px 12px;text-align:center;'>"
        f"<span style='font-size:1.5rem;font-weight:700;color:#c0392b;'>{_n_rejected}</span><br>"
        f"<span style='font-size:0.72rem;color:#6b7280;text-transform:uppercase;'>Rejected</span></div>",
        unsafe_allow_html=True,
    )
    chip_cols[2].markdown(
        f"<div style='background:#f4f6f7;border-radius:6px;padding:8px 12px;text-align:center;'>"
        f"<span style='font-size:1.5rem;font-weight:700;color:#95a5a6;'>{_n_pending}</span><br>"
        f"<span style='font-size:0.72rem;color:#6b7280;text-transform:uppercase;'>Pending</span></div>",
        unsafe_allow_html=True,
    )

    # Domain-level breakdown in an expander.
    with st.expander("Domain summaries", expanded=False):
        for domain in DOMAIN_ORDER:
            s = summaries.get(domain)
            if s is None:
                st.caption(f"{DOMAIN_CONFIGS[domain].label}: no summary file found.")
                continue
            st.write(f"**{DOMAIN_CONFIGS[domain].label}**")
            dcols = st.columns(3)
            dcols[0].metric("Detections", s.get("detection_count", 0), label_visibility="visible")
            dcols[1].metric("Extractions", s.get("total_extractions", 0), label_visibility="visible")
            dcols[2].metric(
                "Unpublishable",
                "YES" if s.get("unpublishable") else "no",
                label_visibility="visible",
            )

    # ------------------------------------------------------------------
    # Report generation
    # ------------------------------------------------------------------
    if st.session_state.pop("_generate_report", False):
        _do_generate_report(
            site_dir=site_dir,
            summaries=summaries,
            site_is_unpublishable=site_is_unpublishable,
            include_rejected=include_rejected_in_report,
        )

    st.divider()

    # ------------------------------------------------------------------
    # Apply sidebar filters to detections
    # ------------------------------------------------------------------
    filtered = [d for d in all_detections if d.get("domain") in active_domains]
    filtered = [d for d in filtered if (d.get("confidence") or 0.0) >= conf_min]
    if class_filter_text.strip():
        needle = class_filter_text.strip().lower()
        filtered = [
            d for d in filtered
            if any(
                needle in str(d.get(f, "") or "").lower()
                for f in ("regulatory_class", "head_key", "severity_tier", "vigor_class")
            )
        ]
    # Apply review-status filter.
    if review_status_options:
        filtered = [
            d for d in filtered
            if d.get("_review_status", "pending") in review_status_options
        ]

    # ------------------------------------------------------------------
    # Bulk action execution — fires here after `filtered` is computed.
    # The sidebar expander captured intent into session_state; we pop it
    # now, run the per-detection loop, then rerun so the new states show.
    # ------------------------------------------------------------------
    _bulk_intent: dict | None = st.session_state.pop("_bulk_action", None)
    if _bulk_intent is not None:
        _bulk_status: str = _bulk_intent["status"]
        _bulk_reviewer: str = _bulk_intent["reviewer"]
        _bulk_notes_val: str = _bulk_intent["notes"]
        _n_to_change = len(filtered)

        if _n_to_change == 0:
            st.warning("Bulk action triggered but no detections match the current filters — nothing changed.")
        else:
            with st.spinner(f"Updating {_n_to_change} detections…"):
                _n_changed = 0
                for _det in filtered:
                    _det_id = _det.get("detection_id", "")
                    _det_domain = _det.get("domain", "")
                    if not _det_id or not _det_domain:
                        continue
                    update_review_state(
                        site_dir,
                        _det_domain,
                        _det_id,
                        status=_bulk_status,  # type: ignore[arg-type]
                        reviewer=_bulk_reviewer,
                        notes=_bulk_notes_val,
                        summary_for_seed=summaries.get(_det_domain),
                    )
                    _n_changed += 1

            st.success(
                f"Bulk action complete: {_n_changed} detections marked {_bulk_status}."
            )
            st.cache_data.clear()
            st.rerun()

    # ------------------------------------------------------------------
    # Map + detail panel side-by-side
    # ------------------------------------------------------------------
    map_col, detail_col = st.columns([2, 1])

    with map_col:
        st.subheader("Map")

        if not _FOLIUM_AVAILABLE:
            st.warning(
                "folium / streamlit-folium not installed. "
                "Install them with: pip install folium streamlit-folium"
            )
        elif not filtered:
            st.info("No detections match the current filters.")
        else:
            # Track which marker was last clicked via session state.
            if "selected_detection_id" not in st.session_state:
                st.session_state["selected_detection_id"] = None

            fmap = _build_map(filtered, st.session_state.get("selected_detection_id"))
            if fmap is not None:
                map_result = st_folium(fmap, width=None, height=480, returned_objects=["last_object_clicked_popup"])
                # streamlit-folium returns the popup HTML when clicked; extract the
                # detection_id (first 8 chars) by matching against our records.
                clicked_popup = (map_result or {}).get("last_object_clicked_popup")
                if clicked_popup:
                    import re
                    m = re.search(r"<b>([0-9a-f]{8})</b>", clicked_popup)
                    if m:
                        prefix = m.group(1)
                        match = next(
                            (d for d in filtered if d.get("detection_id", "").startswith(prefix)),
                            None,
                        )
                        if match:
                            st.session_state["selected_detection_id"] = match.get("detection_id")

    with detail_col:
        st.subheader("Selected detection")
        sel_id = st.session_state.get("selected_detection_id")
        # Look up the detection from the full un-filtered list so the detail
        # panel stays visible even if the current review-status filter hides it.
        sel_det = None
        if sel_id:
            sel_det = next(
                (d for d in all_detections if d.get("detection_id") == sel_id), None
            )

        if sel_det is None:
            st.info("Click a map marker to see full detection details here.")
        else:
            domain = sel_det.get("domain", "")
            cfg = DOMAIN_CONFIGS.get(domain)
            st.write(f"**Domain:** {cfg.label if cfg else domain}")
            st.write(f"**ID:** `{sel_det.get('detection_id', '')}`")
            st.write(f"**Confidence:** {_fmt_float(sel_det.get('confidence'))}")
            if domain == "methane":
                st.write(f"**Regulatory class:** {sel_det.get('regulatory_class', '—')}")
                st.write(f"**Leak rate (kg/hr):** {_fmt_float(sel_det.get('estimated_leak_rate_kg_hr'))}")
            elif domain == "solar":
                st.write(f"**Head key:** {sel_det.get('head_key', '—')}")
                st.write(f"**Delta-T:** {_fmt_float(sel_det.get('delta_t_c'))} °C")
                st.write(f"**Pattern hint:** {sel_det.get('pattern_hint', '—')}")
            elif domain == "substation":
                st.write(f"**Component class:** {sel_det.get('component_class', '—')}")
                st.write(f"**Severity tier:** {sel_det.get('severity_tier', '—')}")
                st.write(f"**Delta-T phase:** {_fmt_float(sel_det.get('delta_t_phase_c'))} °C")
            elif domain == "agriculture":
                st.write(f"**Vigor class:** {sel_det.get('vigor_class', '—')}")
                st.write(f"**Mean NDVI:** {_fmt_float(sel_det.get('mean_ndvi'), 3)}")
            st.write(f"**Model:** `{sel_det.get('model_version', '—')}`")

            # ----------------------------------------------------------
            # Review state section
            # ----------------------------------------------------------
            st.markdown("---")
            st.markdown("**Review state**")

            current_status = sel_det.get("_review_status", "pending")
            states_for_domain = review_states_by_domain.get(domain, {})
            state_entry = states_for_domain.get(sel_id, {})

            # Coloured badge + reviewer meta.
            badge_html = _status_badge_html(current_status)
            reviewer_display = state_entry.get("reviewer", "")
            reviewed_at = state_entry.get("reviewed_at_utc", "")
            notes_existing = state_entry.get("notes", "")

            badge_line = badge_html
            if reviewer_display:
                badge_line += f"&nbsp;&nbsp;<small style='color:#6b7280;'>{reviewer_display}"
                if reviewed_at:
                    badge_line += f" · {reviewed_at[:16]}"
                badge_line += "</small>"
            st.markdown(badge_line, unsafe_allow_html=True)

            if notes_existing:
                st.caption(f"Notes: {notes_existing}")

            # Notes text area — pre-filled with existing notes.
            review_notes = st.text_area(
                "Notes",
                value=notes_existing,
                height=80,
                key=f"notes_{sel_id}",
                placeholder="Optional notes for this review decision…",
            )

            # Action buttons.
            btn_col1, btn_col2, btn_col3 = st.columns(3)
            _wrote_state = False

            with btn_col1:
                if st.button("Approve", key=f"approve_{sel_id}", type="primary"):
                    update_review_state(
                        site_dir,
                        domain,
                        sel_id,
                        status="approved",
                        reviewer=reviewer_name,
                        notes=review_notes,
                        summary_for_seed=summaries.get(domain),
                    )
                    _wrote_state = True

            with btn_col2:
                if st.button("Reject", key=f"reject_{sel_id}"):
                    update_review_state(
                        site_dir,
                        domain,
                        sel_id,
                        status="rejected",
                        reviewer=reviewer_name,
                        notes=review_notes,
                        summary_for_seed=summaries.get(domain),
                    )
                    _wrote_state = True

            with btn_col3:
                if st.button("Reset", key=f"reset_{sel_id}"):
                    update_review_state(
                        site_dir,
                        domain,
                        sel_id,
                        status="pending",
                        reviewer=reviewer_name,
                        notes=review_notes,
                        summary_for_seed=summaries.get(domain),
                    )
                    _wrote_state = True

            if _wrote_state:
                # Clear any cached data so the re-read picks up the new sidecar.
                st.cache_data.clear()
                st.rerun()

            # History expander — compact view (timestamp + reviewer + status).
            history = state_entry.get("history", [])
            if history:
                with st.expander(f"History ({len(history)} prior state{'s' if len(history) != 1 else ''})"):
                    for entry in reversed(history):
                        e_status = entry.get("status", "pending")
                        e_reviewer = entry.get("reviewer", "")
                        e_at = entry.get("reviewed_at_utc", "")[:16]
                        st.markdown(
                            f"{_status_badge_html(e_status)} "
                            f"<small style='color:#6b7280;'>{e_reviewer} · {e_at}</small>",
                            unsafe_allow_html=True,
                        )

            with st.expander("Full JSON record"):
                # Exclude geometry from display to keep it readable.
                display_rec = {k: v for k, v in sel_det.items() if k not in ("geometry", "_review_status")}
                st.json(display_rec)

    st.divider()

    # ------------------------------------------------------------------
    # Detection table
    # ------------------------------------------------------------------
    st.subheader(f"Detections ({len(filtered)} shown)")

    if not filtered:
        st.info("No detections match the current filters.")
        return

    rows = [_build_table_row(d) for d in filtered]
    df = pd.DataFrame(rows)

    # Provide display-friendly column names.
    rename_map = {
        "detection_id": "ID (8 chars)",
        "full_id": "Full ID",
        "domain": "Domain",
        "class_or_type": "Class / type",
        "confidence": "Confidence",
        "primary_metric": "Primary metric",
        "model_version": "Model version",
        "created_at_utc": "Created at (UTC)",
        "review_status": "Review status",
    }
    df = df.rename(columns=rename_map)

    # Hide full_id from display but keep it for row-selection lookup.
    display_cols = [c for c in df.columns if c != "Full ID"]

    st.dataframe(
        df[display_cols],
        use_container_width=True,
        hide_index=True,
    )

    # Row-level detail expander: operator clicks a row in the table, then
    # uses the selectbox below to pull up the full record JSON.
    st.caption(
        "To view the full JSON record, select a detection ID from the list below."
    )
    id_options = ["— select —"] + [r["detection_id"] for r in rows]
    chosen_short = st.selectbox("Select detection", id_options, index=0, label_visibility="collapsed")
    if chosen_short and chosen_short != "— select —":
        chosen_rec = next(
            (d for d in filtered if d.get("detection_id", "").startswith(chosen_short)),
            None,
        )
        if chosen_rec:
            with st.expander("Full record JSON", expanded=True):
                display_rec = {k: v for k, v in chosen_rec.items() if k not in ("geometry", "_review_status")}
                st.json(display_rec)


# Streamlit re-executes this module on every interaction (rerun model).
# Call main() unconditionally — both ``__main__`` (direct streamlit run) and
# module-import contexts should produce the same page.
main()

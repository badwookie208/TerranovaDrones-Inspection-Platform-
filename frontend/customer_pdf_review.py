from __future__ import annotations

"""Customer-PDF review view for the Streamlit app (PR E of the
customer_pdf arc).

Mounted by :mod:`frontend.app` when the sidebar view-switcher is set
to "Customer PDF". Owns no global state; everything is keyed on the
selected site directory + Streamlit's session_state. The pure-Python
helpers (persistence, dataframe projection, manual placement) live
in :mod:`frontend.customer_pdf_io` so they're unit-testable without
spinning a Streamlit AppTest.

Five panels:

1. Site picker + status header — which site we're operating on,
   plus the mtime of any existing ``extracted.json`` / ``resolved.json``
   so the operator can tell what's stale.
2. Upload zone — drag-and-drop multiple PDFs; they land in
   ``<site>/customer_pdf/uploads/``.
3. Extraction — runs :func:`tnv.customer_pdf.extractors.extract_findings`
   on every uploaded PDF; results merged + written to
   ``extracted.json``.
4. Review table — every finding with severity / confidence / source
   tag highlighted. Unplaced rows (UNRESOLVED OR no pixel_position)
   surfaced in a separate panel for operator manual placement.
5. Map view — if a labeled PNG exists under ``rendered/``, display
   it inline. The operator runs the render step from the CLI (or a
   future button) — PR E doesn't auto-render so the explicit-action
   surface stays predictable.
"""

import logging
from pathlib import Path

import streamlit as st

from frontend import customer_pdf_chat
from frontend.customer_pdf_io import (
    REVIEW_STATE_CHOICES,
    apply_and_snap_placement,
    apply_review_state_edits,
    coord_label,
    extracted_findings_path,
    file_mtime_utc,
    find_ortho,
    findings_to_dataframe,
    list_site_dirs,
    list_uploaded_pdfs,
    persist_uploaded_pdf,
    placement_map_center,
    rendered_dir,
    resolved_findings_path,
    split_unplaced,
)

# streamlit_folium is already pinned alongside the existing detection-
# review map; we soft-import so the placement panel falls back to plain
# number inputs if the install is broken (and the AppTest smoke can
# still validate the rest of the view).
try:
    import folium
    from streamlit_folium import st_folium

    _FOLIUM_AVAILABLE = True
except ImportError:
    _FOLIUM_AVAILABLE = False

from tnv.customer_pdf.extractors import extract_findings
from tnv.customer_pdf.schema import (
    Finding,
    dump_findings,
    load_findings,
)

logger = logging.getLogger(__name__)


def render(repo_root: Path) -> None:
    """Top-level entry: draw every panel of the customer-PDF view."""
    st.title("Customer PDF intake")
    st.caption(
        "Drop customer-supplied inspection PDFs for a site, extract "
        "findings, and review them against Terra Nova's own data."
    )

    site_dir = _site_picker(repo_root)
    if site_dir is None:
        st.info(
            "No sites under `sites/` — onboard a site through the "
            "operator GUI first, then return here to ingest customer PDFs."
        )
        return

    _status_header(site_dir)
    _upload_panel(site_dir)
    _extraction_panel(site_dir)
    _review_panel(site_dir)
    _manual_placement_panel(site_dir)
    _map_panel(site_dir)
    _chat_panel(site_dir)


# ---------------------------------------------------------------------------
# Panel 0 — site picker / status
# ---------------------------------------------------------------------------


def _site_picker(repo_root: Path) -> Path | None:
    sites = list_site_dirs(repo_root)
    if not sites:
        return None
    labels = [s.name for s in sites]
    selected_name = st.sidebar.selectbox(
        "Site",
        labels,
        index=0,
        key="customer_pdf_selected_site",
    )
    return sites[labels.index(selected_name)]


def _status_header(site_dir: Path) -> None:
    extracted_at = file_mtime_utc(extracted_findings_path(site_dir))
    resolved_at = file_mtime_utc(resolved_findings_path(site_dir))
    cols = st.columns(3)
    cols[0].metric("Site", site_dir.name)
    cols[1].metric(
        "Extracted",
        extracted_at if extracted_at else "—",
    )
    cols[2].metric(
        "Resolved",
        resolved_at if resolved_at else "—",
    )


# ---------------------------------------------------------------------------
# Panel 1 — upload zone
# ---------------------------------------------------------------------------


def _upload_panel(site_dir: Path) -> None:
    st.subheader("1 · Upload customer PDFs")
    files = st.file_uploader(
        "Drop one or more PDFs",
        type=["pdf"],
        accept_multiple_files=True,
        key=f"customer_pdf_uploader_{site_dir.name}",
    )
    if files:
        for upload in files:
            try:
                persist_uploaded_pdf(site_dir, upload.name, upload.getvalue())
            except ValueError as exc:
                st.error(f"{upload.name}: {exc}")
        st.success(f"Saved {len(files)} file(s).")

    existing = list_uploaded_pdfs(site_dir)
    if existing:
        st.caption(f"{len(existing)} PDF(s) on disk:")
        for path in existing:
            st.write(f"• `{path.name}`")


# ---------------------------------------------------------------------------
# Panel 2 — extraction
# ---------------------------------------------------------------------------


def _extraction_panel(site_dir: Path) -> None:
    st.subheader("2 · Extract findings")
    if not list_uploaded_pdfs(site_dir):
        st.info("Upload at least one PDF above before running extraction.")
        return
    if not st.button("Run extraction", key=f"customer_pdf_extract_{site_dir.name}"):
        return
    with st.spinner("Extracting…"):
        all_findings: list[Finding] = []
        for pdf in list_uploaded_pdfs(site_dir):
            all_findings.extend(extract_findings(pdf))
    out = extracted_findings_path(site_dir)
    dump_findings(all_findings, out)
    st.success(
        f"Extracted {len(all_findings)} finding(s) → `{out.relative_to(site_dir)}`"
    )


# ---------------------------------------------------------------------------
# Panel 3 — review table
# ---------------------------------------------------------------------------


def _review_panel(site_dir: Path) -> None:
    st.subheader("3 · Review extracted findings")
    findings = _load_current(site_dir)
    if not findings:
        st.info("No findings on disk yet. Run extraction (panel 2) first.")
        return
    df = findings_to_dataframe(findings)

    form_key = f"customer_pdf_review_state_form_{site_dir.name}"
    with st.form(form_key):
        editor_key = f"customer_pdf_review_editor_{site_dir.name}"
        edited = st.data_editor(
            df,
            use_container_width=True,
            hide_index=True,
            key=editor_key,
            disabled=[c for c in df.columns if c != "review_state"],
            column_config={
                "review_state": st.column_config.SelectboxColumn(
                    "Review",
                    help=(
                        "Operator verdict. `dismissed` keeps the row in the "
                        "audit trail but flags it as known-good / false "
                        "positive."
                    ),
                    options=list(REVIEW_STATE_CHOICES),
                    required=True,
                ),
            },
        )
        submitted = st.form_submit_button("Save review-state changes")
    if not submitted:
        return

    edits = {
        str(row["finding_id"]): str(row["review_state"])
        for _, row in edited.iterrows()
    }
    changed = apply_review_state_edits(findings, edits)
    if changed == 0:
        st.info("No review-state changes to save.")
        return
    path = _current_findings_path(site_dir)
    dump_findings(findings, path)
    st.success(
        f"Saved {changed} review-state update(s) → `{path.relative_to(site_dir)}`."
    )


# ---------------------------------------------------------------------------
# Panel 4 — manual placement
# ---------------------------------------------------------------------------


def _manual_placement_panel(site_dir: Path) -> None:
    st.subheader("4 · Manual placement")
    findings = _load_current(site_dir)
    if not findings:
        return
    placed, unplaced = split_unplaced(findings)
    st.caption(f"{len(placed)} placed · {len(unplaced)} need manual placement")
    if not unplaced:
        return

    label_for_index: dict[str, int] = {}
    options: list[str] = []
    for idx, f in enumerate(unplaced):
        label = f"{f.component_id or '(no id)'} — {f.severity or 'no severity'}"
        options.append(label)
        label_for_index[label] = idx
    chosen = st.selectbox(
        "Pick an unplaced finding",
        options,
        key=f"customer_pdf_unplaced_pick_{site_dir.name}",
    )
    idx = label_for_index[chosen]
    target = unplaced[idx]

    captured_key = f"customer_pdf_captured_{site_dir.name}_{target.finding_id}"
    captured: tuple[float, float] | None = st.session_state.get(captured_key)

    if _FOLIUM_AVAILABLE:
        clicked = _placement_map(site_dir, target, placed, captured)
        if clicked is not None and clicked != captured:
            st.session_state[captured_key] = clicked
            st.rerun()

    cols = st.columns([2, 2, 2])
    default_lat = (
        captured[0]
        if captured is not None
        else (float(target.coordinates.y) if target.coordinates else 0.0)
    )
    default_lon = (
        captured[1]
        if captured is not None
        else (float(target.coordinates.x) if target.coordinates else 0.0)
    )
    lat = cols[0].number_input(
        "Latitude (°)",
        value=default_lat,
        format="%.6f",
        key=f"customer_pdf_lat_{site_dir.name}_{target.finding_id}",
    )
    lon = cols[1].number_input(
        "Longitude (°)",
        value=default_lon,
        format="%.6f",
        key=f"customer_pdf_lon_{site_dir.name}_{target.finding_id}",
    )
    if _FOLIUM_AVAILABLE:
        cols[2].markdown(
            f"**Captured:** `{coord_label(captured[0] if captured else None, captured[1] if captured else None)}`"
        )

    if st.button(
        "Apply placement",
        key=f"customer_pdf_apply_{site_dir.name}_{target.finding_id}",
        type="primary",
    ):
        ortho_path = find_ortho(site_dir)
        result = apply_and_snap_placement(target, lat, lon, ortho_path)
        path = _current_findings_path(site_dir)
        dump_findings(findings, path)
        st.session_state.pop(captured_key, None)
        prefix = (
            f"Marked {target.component_id} as MANUAL at ({lat:.6f}, {lon:.6f})"
        )
        if result.snapped and target.pixel_position is not None:
            st.success(
                f"{prefix}; snapped to pixel ({target.pixel_position.col}, "
                f"{target.pixel_position.row}) on `{ortho_path.name}`."
            )
        elif result.error:
            st.warning(
                f"{prefix}. Couldn't open `{ortho_path.name}` to snap: "
                f"{result.error}."
            )
        elif result.out_of_footprint:
            st.warning(
                f"{prefix}, but the click lay outside `{ortho_path.name}` — "
                "no pixel position recorded."
            )
        elif not result.ortho_found:
            st.info(
                f"{prefix}. No ortho on disk for this site yet; pixel "
                "position will fill in once the resolver runs."
            )


def _placement_map(
    site_dir: Path,
    target: "Finding",
    placed: list["Finding"],
    captured: tuple[float, float] | None,
) -> tuple[float, float] | None:
    """Render a Folium map for the placement panel; return the
    ``(lat, lon)`` of the most-recent click or ``None``.

    Centred on the target's existing coords → centroid of placed
    findings → ``(0, 0)``. Target shown as an orange marker; placed
    findings shown as small navy dots (capped at 50 for performance);
    captured click (if any) shown as a green pin.
    """
    centre = placement_map_center(target, placed)
    folium_map = folium.Map(location=list(centre), zoom_start=18, tiles="OpenStreetMap")

    if target.coordinates is not None:
        folium.Marker(
            [target.coordinates.y, target.coordinates.x],
            tooltip=f"{target.component_id or '(no id)'} (current)",
            icon=folium.Icon(color="orange", icon="info-sign"),
        ).add_to(folium_map)

    for finding in placed[:50]:
        if finding.coordinates is None:
            continue
        folium.CircleMarker(
            [finding.coordinates.y, finding.coordinates.x],
            radius=4,
            color="#1B2A4A",
            fill=True,
            fillColor="#1B2A4A",
            fillOpacity=0.6,
            tooltip=finding.component_id or "(no id)",
        ).add_to(folium_map)

    if captured is not None:
        folium.Marker(
            [captured[0], captured[1]],
            tooltip="Captured click — Apply to save",
            icon=folium.Icon(color="green", icon="ok"),
        ).add_to(folium_map)

    map_state = st_folium(
        folium_map,
        width=720,
        height=420,
        key=f"placement_map_{site_dir.name}_{target.finding_id}",
        returned_objects=["last_clicked"],
    )
    last_clicked = (map_state or {}).get("last_clicked")
    if last_clicked and "lat" in last_clicked and "lng" in last_clicked:
        return (float(last_clicked["lat"]), float(last_clicked["lng"]))
    return None


# ---------------------------------------------------------------------------
# Panel 5 — map (labeled-ortho preview)
# ---------------------------------------------------------------------------


def _map_panel(site_dir: Path) -> None:
    st.subheader("5 · Labeled ortho")
    ortho = find_ortho(site_dir)
    if ortho is None:
        st.info(
            "No `*.tif` orthomosaic under `exports/` for this site yet — "
            "the labeled PNG will appear here once the render step runs."
        )
        return
    png = rendered_dir(site_dir) / f"{ortho.stem}-labeled.png"
    if not png.is_file():
        st.info(
            "No labeled PNG yet. Run "
            "`python -m tnv.customer_pdf render --findings-in "
            f"{resolved_findings_path(site_dir)} --ortho {ortho} "
            f"--out-dir {rendered_dir(site_dir)}` to produce it."
        )
        return
    st.image(str(png), caption=f"{ortho.stem}-labeled.png", use_container_width=True)


# ---------------------------------------------------------------------------
# Panel 6 — NL chat over the structured findings (PR F)
# ---------------------------------------------------------------------------


def _chat_panel(site_dir: Path) -> None:
    st.subheader("6 · Ask the findings")
    if not customer_pdf_chat.is_available():
        st.info(
            "The chat needs the `anthropic` Python SDK and an "
            "`ANTHROPIC_API_KEY` environment variable. With both in "
            "place, ask questions like *which components have no "
            "coordinate yet*, *show me critical findings from the "
            "customer PDF*, or *how many panels did the customer flag "
            "vs. ours*."
        )
        return
    findings = _load_current(site_dir)
    if not findings:
        st.info("Run extraction (panel 2) first; the chat answers over the structured findings.")
        return

    history_key = f"customer_pdf_chat_history_{site_dir.name}"
    history: list[customer_pdf_chat.ChatMessage] = st.session_state.setdefault(
        history_key, []
    )

    cols = st.columns([5, 1])
    cols[0].caption(f"Chat operates over {len(findings)} finding(s) currently on disk.")
    if cols[1].button("Clear chat", key=f"customer_pdf_chat_clear_{site_dir.name}"):
        history.clear()
        st.rerun()

    for msg in history:
        with st.chat_message(msg.role):
            st.write(msg.content)

    question = st.chat_input(
        "Ask about the findings…",
        key=f"customer_pdf_chat_input_{site_dir.name}",
    )
    if not question:
        return
    history.append(customer_pdf_chat.ChatMessage(role="user", content=question))
    with st.chat_message("user"):
        st.write(question)
    with st.spinner("Thinking…"):
        # C8 gap-review: thread site_dir + tenant_id so the review
        # chat is DLP-compliant — customer_pdf_chat.ask now redacts
        # (strips `notes` + non-allow-listed fields), routes via
        # tnv.ai.get_client_for (BCSI/CEII → local, no cloud call),
        # and emits the #32/#33 audit events. site_dir is the audit
        # target; tenant_id (best-effort = the site slug) is audit
        # metadata for this operator-intake surface.
        #
        # tenant_dir is INTENTIONALLY omitted here: this surface runs
        # on sites/<name>/, not customers/<slug>/, so there is no
        # tenant dir to feed the per-tenant cloud opt-in check — it
        # falls back to the ANTHROPIC_API_KEY gate. The two gates that
        # prevent sensitive egress (redaction + BCSI/CEII→local) are
        # fully active regardless; only the softer per-tenant consent
        # gate is not enforced on this operator tool. Wiring it needs
        # a site→customer mapping this panel doesn't have — tracked as
        # a follow-up, not a data-leak path.
        reply = customer_pdf_chat.ask(
            findings,
            question,
            history=history[:-1],
            site_dir=site_dir,
            tenant_id=site_dir.name,
        )
    if not reply:
        reply = "(no response — check ANTHROPIC_API_KEY and the run log)"
    history.append(customer_pdf_chat.ChatMessage(role="assistant", content=reply))
    with st.chat_message("assistant"):
        st.write(reply)


# ---------------------------------------------------------------------------
# Loaders — prefer resolved.json when present so the review reflects
# the post-resolution state.
# ---------------------------------------------------------------------------


def _current_findings_path(site_dir: Path) -> Path:
    """Resolved findings take priority over extracted ones — the
    operator sees post-resolution data when they re-open the review."""
    resolved = resolved_findings_path(site_dir)
    return resolved if resolved.is_file() else extracted_findings_path(site_dir)


def _load_current(site_dir: Path) -> list[Finding]:
    path = _current_findings_path(site_dir)
    if not path.is_file():
        return []
    return load_findings(path)

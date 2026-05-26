from __future__ import annotations

"""
TerranovaDrones — Customer Demo Streamlit App
=============================================

Walks a prospect through the platform's full lifecycle on SYNTHETIC data,
exercising the actual production code paths (flight_ops/targets, geofence,
tnv/flight_ops, frontend/customer_view) for everything that doesn't
require a real vendor SDK or customer authentication.

Per ADR-0031 §"Forward work": "Customer-facing Streamlit page consuming
customer_view + auth — Forward engineering; gated on geo pipelines
candidate-stage." This is the SYNTHETIC-DATA DEMO subset of that page;
the production-grade customer portal requires:
  - Real geo pipeline candidate-stage advancement (ADR-0030 forward work)
  - Real OIDC/SAML authentication (ADR-0031 forward work)
  - Real per-tenant data loaders (this demo uses sites/demo-review-2026-05-22/)

The demo is honest about its scope: every screen carries a banner
labeling synthetic vs production behavior.

Run:
    streamlit run frontend/customer_demo_app.py
Or via the launcher:
    .\\bin\\tnv-customer-demo.ps1
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# --------------------------------------------------------------------------- #
# Pure helper functions — testable independently of Streamlit
# --------------------------------------------------------------------------- #

DEMO_TENANT_ID = "terranova-demo"
DEMO_SITE_ID = "demo-review-2026-05-22"
DEMO_MISSION_ID = "mission-demo-001"

# Demo area near Midland-Odessa, TX (matches the existing demo data).
DEMO_CENTER_LAT = 32.0
DEMO_CENTER_LON = -102.1


def make_demo_solar_array_spec():
    """Build a SolarArrayMissionSpec for the demo solar farm boundary."""
    from flight_ops.targets.solar_array import SolarArrayMissionSpec

    boundary = {
        "type": "Polygon",
        "coordinates": [[
            [-102.1010, 31.9990],
            [-102.0990, 31.9990],
            [-102.0990, 32.0010],
            [-102.1010, 32.0010],
            [-102.1010, 31.9990],
        ]],
    }
    return SolarArrayMissionSpec(
        mission_id=DEMO_MISSION_ID,
        tenant_id=DEMO_TENANT_ID,
        site_id=DEMO_SITE_ID,
        boundary_geojson=boundary,
        altitude_m_agl=40.0,
        side_overlap=0.6,
        front_overlap=0.75,
        flight_speed_m_s=4.0,
        home_lat=DEMO_CENTER_LAT,
        home_lon=DEMO_CENTER_LON,
        home_alt_m_wgs84=820.0,
        rtk_required=True,
    )


def make_demo_substation_spec():
    """Build a SubstationMissionSpec for a demo substation bay."""
    from flight_ops.targets.substation import (
        SubstationInspectionTarget,
        SubstationMissionSpec,
    )

    targets = (
        SubstationInspectionTarget(
            drone_lat=32.0000, drone_lon=-102.0998, drone_alt_m_wgs84=840.0,
            component_lat=32.0000, component_lon=-102.0997, component_alt_m_wgs84=820.0,
            component_kind="bushing", voltage_kv=138.0, bay_id="Bay 1 / 138kV / Breaker 1-3",
        ),
        SubstationInspectionTarget(
            drone_lat=32.0001, drone_lon=-102.0996, drone_alt_m_wgs84=840.0,
            component_lat=32.0001, component_lon=-102.0995, component_alt_m_wgs84=820.0,
            component_kind="breaker", voltage_kv=138.0, bay_id="Bay 1 / 138kV / Breaker 1-3",
        ),
        SubstationInspectionTarget(
            drone_lat=32.0002, drone_lon=-102.0994, drone_alt_m_wgs84=840.0,
            component_lat=32.0002, component_lon=-102.0993, component_alt_m_wgs84=820.0,
            component_kind="transformer", voltage_kv=345.0, bay_id="Bay 2 / 345kV / Bank 1",
        ),
    )
    bay = {
        "type": "Polygon",
        "coordinates": [[
            [-102.1000, 31.9998],
            [-102.0990, 31.9998],
            [-102.0990, 32.0005],
            [-102.1000, 32.0005],
            [-102.1000, 31.9998],
        ]],
    }
    return SubstationMissionSpec(
        mission_id=DEMO_MISSION_ID,
        tenant_id=DEMO_TENANT_ID,
        site_id=DEMO_SITE_ID,
        inspection_targets=targets,
        flight_speed_m_s=4.0,
        home_lat=DEMO_CENTER_LAT,
        home_lon=DEMO_CENTER_LON,
        home_alt_m_wgs84=820.0,
        nerc_cip_classification_intent="public",
        bay_polygons_geojson=(bay,),
    )


def load_demo_detections(domain: str) -> list[dict[str, Any]]:
    """Load synthetic detection records for the given domain."""
    path = _REPO_ROOT / "sites" / DEMO_SITE_ID / "analysis" / f"{domain}_detections.json"
    if not path.exists():
        return []
    with open(path) as f:
        return json.load(f)


def synthesize_filterable_detections(domain: str, base_detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Augment base detections with deliberately-filterable entries so the customer-view policy fires visibly.

    Returns a copy with: original + 1 scaffold-stage + 1 diagnostic-stage +
    (substation only) 1 BCSI-classified + 1 cross-tenant. The customer-view
    policy excludes all 4 of these; the demo's job is to SHOW that filtering.
    """
    augmented = list(base_detections)
    if not augmented:
        return augmented
    template = dict(augmented[0])

    scaffold = dict(template)
    scaffold["detection_id"] = "demo-scaffold-1"
    scaffold["model_version"] = "hotspot_unet-0.1.0-scaffold"
    scaffold["_demo_label"] = "scaffold-stage refusal"
    augmented.append(scaffold)

    diagnostic = dict(template)
    diagnostic["detection_id"] = "demo-diagnostic-1"
    diagnostic["model_version"] = "hotspot_unet-0.3.0a-diagnostic"
    diagnostic["_demo_label"] = "diagnostic-artifact refusal (ADR-0021 5th honesty pattern)"
    augmented.append(diagnostic)

    if domain == "substation":
        bcsi = dict(template)
        bcsi["detection_id"] = "demo-bcsi-1"
        bcsi["nerc_cip_classification"] = "BCSI"
        bcsi["_demo_label"] = "BCSI refusal (ADR-0027 §6.4)"
        augmented.append(bcsi)

    cross_tenant = dict(template)
    cross_tenant["detection_id"] = "demo-cross-tenant-1"
    cross_tenant["tenant_id"] = "different-tenant"
    cross_tenant["_demo_label"] = "tenant-isolation refusal (working agreement #2)"
    augmented.append(cross_tenant)

    return augmented


def make_audit_trail_entries(domain: str, mission_id: str, n_detections: int) -> list[dict[str, Any]]:
    """Synthesize an audit trail for the demo lifecycle."""
    now = datetime.now(timezone.utc).isoformat()
    return [
        {"timestamp_utc": now, "actor": "operator-it-lead", "event": "mission_spec_authored",
         "details": f"{domain} mission_id={mission_id}"},
        {"timestamp_utc": now, "actor": "tnv/flight_ops.py", "event": "pre_flight_gate_validated",
         "details": "geofence + LAANC + adapter-stage checks"},
        {"timestamp_utc": now, "actor": "vendor-adapter (scaffold)", "event": "mission_upload_attempted",
         "details": "scaffold-stage: NotImplementedError raised; demo simulates success here"},
        {"timestamp_utc": now, "actor": "drone (simulated)", "event": "flight_executed",
         "details": "synthetic — no real flight; in prod, vendor SDK reports waypoint progress + telemetry"},
        {"timestamp_utc": now, "actor": f"ml/inference/{domain}/detect.py", "event": "detections_emitted",
         "details": f"{n_detections} detection records produced"},
        {"timestamp_utc": now, "actor": "tnv/<domain>.py", "event": "publishability_gate_evaluated",
         "details": "post-gate filters scaffold + non-public + diagnostic"},
        {"timestamp_utc": now, "actor": "frontend/customer_view.py", "event": "customer_view_filter_applied",
         "details": "tenant isolation + scaffold + diagnostic + NERC CIP gates"},
    ]


# --------------------------------------------------------------------------- #
# Streamlit page (thin wrapper around helpers)
# --------------------------------------------------------------------------- #


def _check_streamlit_available():
    try:
        import streamlit as st  # noqa: F401
        import folium  # noqa: F401
        import streamlit_folium  # noqa: F401
        return True
    except ImportError:
        return False


def main():
    """Streamlit page entrypoint. Run via `streamlit run frontend/customer_demo_app.py`."""
    if not _check_streamlit_available():
        print("Streamlit + folium + streamlit-folium not installed; this app is "
              "GUI-only. Install: pip install streamlit folium streamlit-folium")
        return

    import folium
    import pandas as pd
    import streamlit as st
    from streamlit_folium import st_folium

    from flight_ops.adapters.dji_msdk import DjiMsdkExporter
    from flight_ops.geofence import StubLaancLookup
    from flight_ops.targets.solar_array import build_solar_array_mission
    from flight_ops.targets.substation import build_substation_mission
    from frontend.auth import StubAuthenticator
    from frontend.customer_view import (
        CustomerViewPolicy,
        customer_view_summary,
        filter_detections_for_customer,
    )
    from tnv.flight_ops import validate_mission_for_upload

    st.set_page_config(page_title="TerranovaDrones Customer Demo", layout="wide")

    # --- Sidebar ---
    with st.sidebar:
        st.markdown("# TerranovaDrones")
        st.markdown("### Customer Demo")
        st.markdown(f"**Tenant**: `{DEMO_TENANT_ID}`")
        st.markdown(f"**Site**: `{DEMO_SITE_ID}`")
        st.markdown("---")
        domain = st.radio("Inspection domain", ["substation", "solar"])
        st.markdown("---")
        step = st.radio(
            "Demo step",
            [
                "Welcome",
                "1. Asset",
                "2. Mission plan",
                "3. Pre-flight gate",
                "4. Flight + detection",
                "5. Customer view",
                "Audit trail",
            ],
        )
        st.markdown("---")
        st.caption(
            "Synthetic data. Real vendor SDK + customer authentication "
            "are scaffold-tier; this demo simulates them honestly."
        )
        st.caption("ADRs: 0025 → 0031. Full ADR history under `docs/adr/`.")

    # --- Main ---
    if step == "Welcome":
        st.title("TerranovaDrones Customer Demo")
        st.write("This demo walks through the platform's full inspection lifecycle on "
                 "synthetic data for a sample utility site. Each step exercises real "
                 "platform code where possible + clearly labels what's synthetic.")
        st.info("**The demo's discipline**: every step shows the actual production code "
                "being called. Scaffold-stage components (vendor SDKs, real authentication) "
                "are explicitly labeled — no vapor.")
        st.write("### What gets shown")
        st.markdown("""
1. **Asset** — utility asset (solar array / substation bay) plotted on a map
2. **Mission plan** — live invocation of `flight_ops.targets.<domain>` to produce a Mission
3. **Pre-flight gate** — live invocation of `tnv.flight_ops.validate_mission_for_upload`
4. **Flight + detection** — simulated; loads synthetic detections from `sites/demo-review-2026-05-22/`
5. **Customer view** — live invocation of `frontend.customer_view.filter_detections_for_customer`
6. **Audit trail** — synthesized audit entries showing each platform layer's involvement
""")
        st.write(f"**Selected domain**: `{domain}`. Switch in the sidebar.")

    elif step == "1. Asset":
        st.title(f"Step 1 — Asset: {domain}")
        st.info("This is the customer's inspection asset. Source of truth for "
                "the boundary/bay-polygon GeoJSON is the per-tenant DPA addendum's "
                "`sites_in_scope` field (NERC CIP playbook §5 / solar onboarding §5).")
        m = folium.Map(location=[DEMO_CENTER_LAT, DEMO_CENTER_LON], zoom_start=17)
        if domain == "solar":
            spec = make_demo_solar_array_spec()
            boundary = spec.boundary_geojson
            folium.GeoJson(boundary, name="Solar boundary",
                           style_function=lambda _: {"color": "#ff8c00", "fillOpacity": 0.2}).add_to(m)
        else:
            spec = make_demo_substation_spec()
            for bay in spec.bay_polygons_geojson:
                folium.GeoJson(bay, name="Substation bay",
                               style_function=lambda _: {"color": "#1f77b4", "fillOpacity": 0.2}).add_to(m)
            for t in spec.inspection_targets:
                folium.Marker(
                    [t.component_lat, t.component_lon],
                    tooltip=f"{t.component_kind} — {t.voltage_kv}kV — {t.bay_id}",
                    icon=folium.Icon(color="blue", icon="bolt", prefix="fa"),
                ).add_to(m)
        st_folium(m, height=500, width=900, returned_objects=[])

    elif step == "2. Mission plan":
        st.title(f"Step 2 — Mission planning: {domain}")
        if domain == "solar":
            spec = make_demo_solar_array_spec()
            mission = build_solar_array_mission(spec)
            st.success(f"`build_solar_array_mission()` produced {len(mission.waypoints)} "
                       f"waypoints + {len(mission.gimbal_actions)} gimbal action(s).")
        else:
            spec = make_demo_substation_spec()
            mission = build_substation_mission(spec)
            st.success(f"`build_substation_mission()` produced {len(mission.waypoints)} "
                       f"waypoints + {len(mission.gimbal_actions)} gimbal actions "
                       f"(one per inspection target).")

        st.session_state["demo_mission"] = mission
        # Map showing waypoints
        m = folium.Map(location=[DEMO_CENTER_LAT, DEMO_CENTER_LON], zoom_start=17)
        if mission.geofence_geojson:
            folium.GeoJson(json.loads(mission.geofence_geojson), name="Geofence",
                           style_function=lambda _: {"color": "#cc0000", "fillOpacity": 0.1}).add_to(m)
        for i, wp in enumerate(mission.waypoints):
            folium.CircleMarker(
                [wp.lat, wp.lon], radius=4, color="#444444", fill=True,
                tooltip=f"WP {i}: heading {wp.heading_deg:.0f}°, alt {wp.alt_m_wgs84:.0f}m",
            ).add_to(m)
        if len(mission.waypoints) > 1:
            folium.PolyLine([[wp.lat, wp.lon] for wp in mission.waypoints],
                            color="#444444", weight=2, opacity=0.7).add_to(m)
        st_folium(m, height=500, width=900, returned_objects=[])
        with st.expander("Mission JSON (what the vendor adapter consumes)"):
            st.json(mission.to_dict())

    elif step == "3. Pre-flight gate":
        st.title("Step 3 — Pre-flight gate")
        mission = st.session_state.get("demo_mission")
        if mission is None:
            st.warning("No mission constructed yet — visit Step 2 first.")
        else:
            exporter = DjiMsdkExporter(vendor_sdk_version="V5")
            result = validate_mission_for_upload(
                mission, exporter, laanc_lookup=StubLaancLookup()
            )
            if result.is_publishable:
                st.success(f"GATE: {result.adapter_version} → PUBLISHABLE")
            else:
                st.error(f"GATE: {result.adapter_version} → BLOCKED (expected at scaffold-stage)")
                st.write("Blocking reasons:")
                for r in result.blocking_reasons:
                    st.write(f"- {r}")
            if result.warnings:
                st.write("Warnings:")
                for w in result.warnings:
                    st.write(f"- {w}")
            with st.expander("Full FlightOpsPublishabilityResult"):
                st.code(result.summary())
            st.info("In production: candidate-stage DJI MSDK / Skydio / MAVLink adapter "
                    "would unblock this step (per ADR-0026 §Forward work). "
                    "The platform's pre-gate is forward-compatible — the same code path runs.")

    elif step == "4. Flight + detection":
        st.title(f"Step 4 — Flight + detection: {domain}")
        st.warning("**SIMULATED**: real flight requires candidate-stage vendor SDK integration. "
                   "This step loads pre-recorded synthetic detections to show what gets "
                   "produced AFTER a real flight + detection-inference run.")
        base = load_demo_detections(domain)
        augmented = synthesize_filterable_detections(domain, base)
        st.session_state["demo_detections"] = augmented
        st.success(f"`ml/inference/{domain}/detect.py` emitted {len(base)} real detections; "
                   f"{len(augmented) - len(base)} synthesized demo entries added to "
                   "demonstrate the customer-view filtering policy in Step 5.")
        df = pd.DataFrame([{
            "detection_id": d.get("detection_id", "")[:12],
            "model_version": d.get("model_version", "(unspecified)"),
            "nerc_cip": d.get("nerc_cip_classification", "n/a"),
            "tenant_id": d.get("tenant_id", ""),
            "kind": d.get("component_class") or d.get("defect_class") or d.get("class", ""),
            "_demo_label": d.get("_demo_label", ""),
        } for d in augmented])
        st.dataframe(df, width="stretch")

    elif step == "5. Customer view":
        st.title("Step 5 — Customer view (the discipline gate)")
        detections = st.session_state.get("demo_detections")
        if not detections:
            st.warning("No detections loaded — visit Step 4 first.")
        else:
            policy = CustomerViewPolicy()
            filtered = filter_detections_for_customer(
                detections, tenant_id=DEMO_TENANT_ID, policy=policy
            )
            summary = customer_view_summary(filtered, tenant_id=DEMO_TENANT_ID)
            col1, col2 = st.columns(2)
            with col1:
                st.subheader(f"Operator sees ({len(detections)})")
                st.caption("All detections, including scaffold/diagnostic/non-public/cross-tenant.")
                op_df = pd.DataFrame([{
                    "id": d.get("detection_id", "")[:12],
                    "stage_clue": d.get("model_version", ""),
                    "nerc": d.get("nerc_cip_classification", "n/a"),
                    "tenant": d.get("tenant_id", ""),
                } for d in detections])
                st.dataframe(op_df, width="stretch")
            with col2:
                st.subheader(f"Customer sees ({len(filtered)})")
                st.caption("Filtered per CustomerViewPolicy: scaffold + diagnostic + "
                           "non-public + cross-tenant ALL refused.")
                cust_df = pd.DataFrame([{
                    "id": d.get("detection_id", "")[:12],
                    "kind": d.get("component_class") or d.get("defect_class", ""),
                    "severity": d.get("severity_tier", "n/a"),
                } for d in filtered])
                st.dataframe(cust_df, width="stretch")
            st.markdown("### Customer-safe summary (no `model_version` exposed)")
            st.json(summary)
            with st.expander("CustomerViewPolicy defaults (4 gates; all strict)"):
                st.code(
                    "CustomerViewPolicy(\n"
                    f"    exclude_scaffold={policy.exclude_scaffold},\n"
                    f"    exclude_diagnostic_artifacts={policy.exclude_diagnostic_artifacts},\n"
                    f"    nerc_cip_only_public={policy.nerc_cip_only_public},\n"
                    f"    tenant_isolation_required={policy.tenant_isolation_required},\n"
                    ")"
                )

    elif step == "Audit trail":
        st.title("Audit trail")
        detections = st.session_state.get("demo_detections", [])
        entries = make_audit_trail_entries(domain, DEMO_MISSION_ID, len(detections))
        st.info("Per-mission audit log per `compliance/frameworks/monitoring_activities.md` §4. "
                "Retained per DPA; default 7 years.")
        st.dataframe(pd.DataFrame(entries), width="stretch")
        st.caption("In production: audit entries written to the tenant's specified "
                   "audit-log destination (SIEM / immutable store) — destination "
                   "is per-tenant DPA addendum.")


if __name__ == "__main__":
    main()

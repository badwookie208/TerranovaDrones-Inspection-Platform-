# Drone Inspection Platform — Agent Context

This file is auto-loaded into every Claude Code session in this repo. It gives all agents
shared context about the platform.

## What this platform does

A multi-domain drone inspection platform serving:

- **Solar farms** — thermal hotspot and visual defect detection at panel granularity.
- **Electrical substations** — component thermal inspection, corona/arcing, vegetation encroachment.
- **Oil & gas** — methane leak detection (OGI), corrosion, gauge reading, tank inspection.
- **Agriculture** — NDVI/NDRE, crop stress, plant count, weed mapping.

## Architectural shape

```
┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│ Mission  │→ │  Drone   │→ │ Field    │→ │ Ingest   │
│ Planner  │  │ Flight   │  │ Uploader │  │ Service  │
└──────────┘  └──────────┘  └──────────┘  └────┬─────┘
                                               ▼
                                          ┌─────────┐
                                          │  Queue  │ (Temporal/Celery)
                                          └────┬────┘
              ┌──────────────────────┬─────────┼──────────────┬───────────────┐
              ▼                      ▼         ▼              ▼               ▼
        ┌──────────┐          ┌──────────┐ ┌────────┐  ┌────────────┐  ┌─────────────┐
        │  Photo-  │          │ ML       │ │ Geo-   │  │  Detection │  │  Audit /    │
        │ grammetry│          │Inference │ │referenc│  │   Store    │  │  Compliance │
        └────┬─────┘          └────┬─────┘ └───┬────┘  │ (PostGIS)  │  │   Log       │
             └────────┬────────────┘           │       └──────┬─────┘  └─────────────┘
                      ▼                        │              ▼
                ┌──────────────────────────────┘       ┌────────────┐
                │  Object Storage (S3): raw, processed,│   Review   │
                │  ortho (COG), thermal, point cloud   │     UI     │
                └──────────────────────────────────────┴────────────┘
```

## Agent roster

| Agent | When to use | Model |
|---|---|---|
| `architect` | Design decisions, ADRs, data flow | opus |
| `flight-ops` | Mission planning, drone SDK, geofencing | sonnet |
| `thermography` | Radiometric extraction, ε/Trefl compensation, ΔT severity per NETA/IEC | opus |
| `cv-ml` | Inspection models, training, inference | opus |
| `geospatial` | Orthos, photogrammetry, CRS, GIS exports | sonnet |
| `backend` | APIs, queues, schemas, integration | sonnet |
| `frontend` | Review UI, maps, mission planner UI | sonnet |
| `compliance` | Part 107, NERC CIP, BVLOS, data classification | opus |
| `reviewer` | Pre-merge security + correctness review | opus |

**Thermal workflow handoff:** `thermography` extracts °C arrays from raw radiometric → `cv-ml` runs detection on the temperature array → `thermography` applies the severity standard (NETA / IEC) → `geospatial` georeferences → `backend` persists with the full parameter set.

## Working agreements for all agents

1. **Read before write.** Always inspect existing code/schema before adding to it.
2. **Tenant isolation is non-negotiable.** Every query, every storage path, every export.
3. **Geolocation is mandatory** on every detection, every capture, every artifact.
4. **Model version + CRS** must be recorded with every derived artifact.
5. **Long jobs go through the queue.** Never block a request handler on a multi-minute job.
6. **Audit log everything** that touches client data — utility clients will ask for the records.
7. **Run `reviewer` before declaring work done.** Critical findings block.
8. **Candidate-promotion checklist** at `docs/templates/candidate-promotion-checklist.md` MUST be satisfied before any commit that ships a new `*-candidate.pt`. Operationalises agreements #1-#7 at the promotion moment; per 70th-follow-up workstream C.
9. **Phase A inspection checklist** at `docs/templates/phase-a-inspection-checklist.md` MUST be satisfied before any bulk download of a new training corpus. Gates adoption-time discipline at the source-authority + structural-fitness + compliance-gate axes; per 78th-follow-up.

## Repo layout (assumed — adjust to match yours)

```
.claude/agents/        # The agent definitions
docs/adr/              # Architecture decision records
ml/{training,inference,eval,cards}/<domain>/
thermography/{extract,classify,render,standards,calibration}/
geo/pipelines/<domain>/
backend/{api,jobs,models,migrations}/
frontend/{src,public,tests}/
missions/<site>/
compliance/{jurisdictions,agreements}/
clearances/<site>.yaml # Substation entry clearances
```

## Things this platform is NOT

- Not a consumer drone app.
- Not a real-time video streaming service (live telemetry, yes; live HD video, no).
- Not a fleet management or maintenance tracking system (yet).

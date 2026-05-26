"""Terranova Drones — PV Inspection Platform core package.

Discipline pattern: pre-gates vs post-gates
-------------------------------------------

Modules under ``tnv/`` enforce publishability discipline at two distinct
points in the inspection lifecycle. Per the 2026-06-30 reviewer-agent
findings on the post-pivot 7-day arc (D2), this distinction is documented
here so future agents reading ``tnv/`` don't assume uniform semantics.

**Post-gates (the established majority pattern)**: run AFTER data ingestion
to produce customer deliverables. Each module:

  1. Reads a ``site.toml`` declaring a domain block.
  2. Iterates the upstream extraction generator (``thermography.extract.<domain>``).
  3. Invokes the inference orchestrator (``ml.inference.<domain>.detect``).
  4. Accumulates detection records into ``analysis/<domain>_detections.json``
     + ``analysis/<domain>_summary.json``.
  5. Routes output to ``deliverable/`` (publishable runs) OR
     ``deliverable_unpublishable/`` (when scaffold-tag refusal or
     quality-gate or domain-specific gate fires — e.g. NERC CIP
     classification ≠ "public" for substation).

  Members of this pattern:
   - ``tnv/detect.py`` — solar PV thermography deliverables (bridges
     into pre-existing ``tnv/analyze.py``-style pipeline)
   - ``tnv/substation.py`` — substation deliverables (greenfield;
     adds NERC CIP publishability gate per ADR-0027 §6.4)
   - ``tnv/methane.py`` — methane deliverables (greenfield; stewarded
     per ADR-0025)
   - Plus the per-domain punchlist modules
     (``tnv/<domain>_punchlist.py``) which produce XLSX/KML/GeoJSON
     exports as part of the post-gate flow.

**Pre-gates (single member, established 2026-06-24 per ADR-0026)**: run
BEFORE the data exists — specifically before a mission is uploaded to a
vendor adapter. Refuses uploads from ``-scaffold`` vendor adapters and
missions that violate geofence or LAANC ceiling.

  Member:
   - ``tnv/flight_ops.py`` — flight-ops publishability gate (ADR-0026 +
     ADR-0030 + ADR-0031). Gates ``Exporter`` instances + ``Mission``
     specifications + optional ``LaancAirspaceLookup`` BEFORE the
     vendor adapter's ``serialize()`` is called. Returns a
     ``FlightOpsPublishabilityResult`` with structured reasoning.

**Why the split matters**:

  - Post-gates protect the customer from seeing detections produced by
    scaffold/diagnostic-stage heads OR data that violates per-tenant
    confidentiality classification.
  - Pre-gates protect the platform (and the customer) from attempting
    to fly a mission against a vendor adapter that can't produce real
    output, or against a geofence/airspace constraint that would put
    the drone outside its sanctioned envelope.

The two gate semantics are NOT interchangeable: a post-gate cannot
prevent a flight from being attempted, and a pre-gate cannot prevent
delivery of detections from a prior flight. Future ``tnv/`` modules
should explicitly identify which pattern they implement in their
docstring; the reviewer-agent grep-enforces this convention at
candidate-stage promotion per the 2026-06-30 D2 finding.

Cross-references:
  - ADR-0026: flight-ops module scaffold (establishes the pre-gate
    pattern with ``tnv/flight_ops.py``)
  - ADR-0027: NERC CIP customer playbook (substation post-gate
    enforces the playbook's §6.4 customer-deliverable refusal)
  - ADR-0031: customer-facing review UI scaffold (the
    ``frontend.customer_view`` policy is the FRONTEND analog to the
    ``tnv/`` post-gate discipline)
  - ``docs/templates/candidate-promotion-checklist.md``: enumerates
    the scaffold-publishability discipline that post-gates enforce.
  - ``docs/reviews/post-pivot-7-day-arc-review-2026-06-30.md`` §D2:
    the reviewer-agent finding that motivated this documentation.
"""

__version__ = "0.1.0"
__author__ = "Terranova Drones"

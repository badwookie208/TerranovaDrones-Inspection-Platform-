"""Find values that DRIFTED between site.toml files, or never varied at all.

`sites/` is gitignored (#557 — those directories hold real customer records), so
site configs get no diff, no review and no CI. That is not a policy problem; it
is why a wrong default survives. Measured 2026-09-01: `module_w_dc = 400` sat in
THIRTEEN Permian site.toml files while exactly one carried the nameplate
correction to 405, applied weeks earlier and never propagated. Nothing could
have shown that, because nothing looks across sites.

This looks across sites. Two failure shapes, opposite in form:

* **DRIFT** — the same physical block described differently in different files.
  Segments of one flight disagreeing about module wattage is not a judgement
  call, it is one of them being wrong.

* **UNIFORMITY WHERE THERE SHOULD BE NONE** — a value byte-identical across
  sites that are physically different. `capacity_mw = 3.11` appears in all 14
  Permian files covering blocks 066/072/085/086/087, which the as-built shows
  have different footprints and different combiner counts (12A072 is 15 LBD
  zones in 3x5; 11B087 is 16 in 2x8). Two differently shaped blocks cannot both
  be 3.11 MW to three significant figures. A number that never varies across
  things that do is a placeholder wearing a measurement's clothes.

⛔ It reports. It does not edit, and it must not: the correct value comes from
the customer's as-built, not from anything derivable here. Substituting a guess
is how the 400 survived.

    python scripts/check_site_config_drift.py
    python scripts/check_site_config_drift.py --json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from collections import defaultdict
from pathlib import Path

#: Fields that describe PHYSICAL HARDWARE, so segments of one block must agree
#: and different blocks generally should not.
#: 🔴 THESE NAMES MUST MATCH THE FILES. The first cut listed
#: `module_long_m` / `module_short_m`, which appear in ZERO of 26 site.toml
#: files -- the real keys are `module_width_m` / `module_length_m`. So the
#: checker whose own headline example is "module_w_dc = 400 in thirteen files"
#: COULD NOT SEE THAT FIELD, and shipped inert against the exact drift it was
#: built for. Found by review 2026-09-04, not by the checker.
_HARDWARE_FIELDS = ("module_w_dc", "capacity_mw", "module_length_m",
                    "module_width_m", "module_gap_m", "gsd_calibration")

#: A block key from a site directory name: `permian-block072-seg2-2026-07-31`
#: and `permian-block072-2026-07-31` are the same hardware.
_BLOCK = re.compile(r"(block[-_]?\d+)")


def block_key(site_dir: Path) -> "str | None":
    m = _BLOCK.search(site_dir.name)
    return m.group(1).replace("_", "").replace("-", "") if m else None


def _get(cfg: dict, field: str):
    # `loss_model` included: `module_w_dc` lives there, not in `[array]`.
    for table in ("array", "site", "acquisition", "detect", "loss_model"):
        v = (cfg.get(table) or {}).get(field)
        if v is not None:
            return v
    return cfg.get(field)


def scan(sites: Path) -> dict:
    per_block: dict = defaultdict(lambda: defaultdict(dict))
    per_value: dict = defaultdict(lambda: defaultdict(list))
    for f in sorted(sites.glob("*/site.toml")):
        try:
            cfg = tomllib.load(open(f, "rb"))
        except Exception as exc:                      # a broken file is a finding
            per_block["_unparseable"][f.parent.name] = str(exc)
            continue
        bk = block_key(f.parent)
        for field in _HARDWARE_FIELDS:
            v = _get(cfg, field)
            if v is None:
                continue
            if bk:
                per_block[bk][field][f.parent.name] = v
            per_value[field][v].append((bk, f.parent.name))

    drift = []
    for bk, fields in per_block.items():
        if bk == "_unparseable":
            continue
        for field, seen in fields.items():
            if len(set(seen.values())) > 1:
                drift.append({"block": bk, "field": field, "values": seen})

    uniform = []
    for field, byval in per_value.items():
        for v, rows in byval.items():
            blocks = {b for b, _ in rows if b}
            if len(blocks) > 1 and field in ("capacity_mw",):
                uniform.append({"field": field, "value": v,
                                "blocks": sorted(blocks),
                                "n_sites": len(rows)})
    return {"drift": drift, "uniform": uniform,
            "unparseable": dict(per_block.get("_unparseable", {}))}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", type=Path, default=Path("sites"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = scan(a.sites)
    if a.json:
        print(json.dumps(r, indent=2, default=str))
        return 1 if (r["drift"] or r["uniform"] or r["unparseable"]) else 0

    for name, exc in r["unparseable"].items():
        print("UNPARSEABLE  %s: %s" % (name, exc))
    for d in r["drift"]:
        print("DRIFT        %s.%s disagrees across segments of one block:"
              % (d["block"], d["field"]))
        for site, v in sorted(d["values"].items()):
            print("                 %-42s %s" % (site, v))
        print("             One of these is wrong. They are the same hardware.")
    for u in r["uniform"]:
        print("PLACEHOLDER? %s = %s is identical across %d sites spanning %d "
              "different blocks: %s" % (u["field"], u["value"], u["n_sites"],
                                        len(u["blocks"]), ", ".join(u["blocks"])))
        print("             A value that never varies across things that do is "
              "not a measurement. Check the as-built.")
    if not (r["drift"] or r["uniform"] or r["unparseable"]):
        print("no cross-site drift or suspicious uniformity found")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

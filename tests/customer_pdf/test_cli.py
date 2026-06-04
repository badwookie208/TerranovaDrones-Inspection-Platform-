from __future__ import annotations

"""Tests for the tnv.customer_pdf CLI."""

import json
from pathlib import Path

import pytest

from tests.customer_pdf.conftest import (
    SYNTH_ORTHO_CRS,
    SYNTH_ORTHO_ORIGIN_X,
    SYNTH_ORTHO_ORIGIN_Y,
)

from tnv.customer_pdf.cli import main
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
    dump_findings,
    load_findings,
)


_CENTER_X = SYNTH_ORTHO_ORIGIN_X + 50.0
_CENTER_Y = SYNTH_ORTHO_ORIGIN_Y - 50.0


def test_resolve_subcommand_end_to_end(
    synth_ortho_path: Path, tmp_path: Path, capsys
):
    findings_in = tmp_path / "findings.json"
    findings_out = tmp_path / "resolved.json"

    findings = [
        Finding.new(
            source=FindingSource.CUSTOMER_PDF,
            component_id="INV-01",
            coordinates=Coordinates(x=_CENTER_X, y=_CENTER_Y, crs=SYNTH_ORTHO_CRS),
        ),
        Finding.new(source=FindingSource.OWN_INSPECTION),  # unresolved
    ]
    dump_findings(findings, findings_in)

    rc = main([
        "resolve",
        "--findings-in", str(findings_in),
        "--findings-out", str(findings_out),
        "--ortho", str(synth_ortho_path),
    ])
    assert rc == 0
    assert findings_out.is_file()

    out_findings = load_findings(findings_out)
    assert len(out_findings) == 2
    assert out_findings[0].confidence_tier == ConfidenceTier.STANDARD_GPS_M
    assert out_findings[1].confidence_tier == ConfidenceTier.UNRESOLVED
    # Provenance survives the round-trip.
    assert out_findings[0].source == FindingSource.CUSTOMER_PDF
    assert out_findings[1].source == FindingSource.OWN_INSPECTION

    captured = capsys.readouterr()
    assert "resolved 2 finding(s)" in captured.out
    assert "standard_gps_m" in captured.out
    assert "unresolved" in captured.out


def test_resolve_subcommand_with_asset_db(
    synth_ortho_path: Path, tmp_path: Path
):
    asset_db_path = tmp_path / "assets.json"
    asset_db_path.write_text(
        json.dumps({
            "INV-99": {
                "x": _CENTER_X,
                "y": _CENTER_Y,
                "crs": SYNTH_ORTHO_CRS,
            },
        }),
        encoding="utf-8",
    )
    findings_in = tmp_path / "findings.json"
    findings_out = tmp_path / "resolved.json"
    dump_findings(
        [Finding.new(source=FindingSource.CUSTOMER_PDF, component_id="INV-99")],
        findings_in,
    )
    rc = main([
        "resolve",
        "--findings-in", str(findings_in),
        "--findings-out", str(findings_out),
        "--ortho", str(synth_ortho_path),
        "--asset-db", str(asset_db_path),
    ])
    assert rc == 0
    out = load_findings(findings_out)
    assert out[0].confidence_tier == ConfidenceTier.DB_APPROX


def test_extract_subcommand_is_stubbed(capsys, tmp_path: Path):
    pdf = tmp_path / "fake.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    rc = main(["extract", "--pdf", str(pdf)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "not implemented" in err
    assert "PR C" in err


def test_render_subcommand_is_stubbed(capsys, synth_ortho_path: Path, tmp_path: Path):
    findings_in = tmp_path / "findings.json"
    dump_findings([], findings_in)
    rc = main([
        "render",
        "--findings-in", str(findings_in),
        "--ortho", str(synth_ortho_path),
        "--out-dir", str(tmp_path / "out"),
    ])
    assert rc == 2
    err = capsys.readouterr().err
    assert "not implemented" in err
    assert "PR D" in err

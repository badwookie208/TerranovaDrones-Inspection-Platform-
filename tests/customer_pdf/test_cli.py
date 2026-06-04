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


def test_extract_subcommand_writes_findings_json(
    tmp_path: Path, capsys, monkeypatch
):
    """End-to-end extract on a real (matplotlib-built) PDF."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pdf = tmp_path / "report.pdf"
    fig = plt.figure(figsize=(8.5, 11))
    ax = fig.add_subplot(111)
    ax.axis("off")
    ax.text(
        0.1,
        0.8,
        "Panel MOD-08 with bypass diode failure at 31.6, -103.5.",
        fontsize=10,
    )
    fig.savefig(pdf, format="pdf")
    plt.close(fig)

    out = tmp_path / "findings.json"
    rc = main([
        "extract",
        "--pdf", str(pdf),
        "--findings-out", str(out),
    ])
    assert rc == 0
    assert out.is_file()

    findings = load_findings(out)
    assert len(findings) >= 1
    assert findings[0].source == FindingSource.CUSTOMER_PDF
    msg = capsys.readouterr().out
    assert "extracted" in msg
    assert "1 PDF(s)" in msg


def test_render_subcommand_end_to_end(
    capsys, synth_ortho_path: Path, tmp_path: Path
):
    """Render against the synthetic ortho with one placed finding."""
    from tnv.customer_pdf.schema import PixelPosition

    placed = Finding.new(
        source=FindingSource.OWN_INSPECTION,
        component_id="MOD-09",
        component_type="panel",
        severity="critical",
    )
    placed.pixel_position = PixelPosition(col=50, row=50)
    unplaced = Finding.new(
        source=FindingSource.CUSTOMER_PDF, component_id="MOD-X"
    )
    findings_in = tmp_path / "findings.json"
    dump_findings([placed, unplaced], findings_in)
    out_dir = tmp_path / "deliverable"

    rc = main([
        "render",
        "--findings-in", str(findings_in),
        "--ortho", str(synth_ortho_path),
        "--out-dir", str(out_dir),
    ])
    assert rc == 0
    assert (out_dir / f"{synth_ortho_path.stem}-labeled.png").is_file()
    assert (out_dir / f"{synth_ortho_path.stem}-labeled.tif").is_file()

    output = capsys.readouterr().out
    assert "rendered 1 of 2" in output
    assert "1 unplaced" in output

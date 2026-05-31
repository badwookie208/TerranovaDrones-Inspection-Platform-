"""
Unit tests for tnv.ingest_scrub.

The module is a security-critical control (PII scrub at ingest, A.8.11
adjacent). It had zero focused tests; this PR adds them.

Coverage:
  - Deny-list constants match the documented compliance contract.
  - _deny_tag_ids: reverse-map lookup + caching for the default deny list.
  - _sha256_file: hex digest correctness + stability.
  - scrub_file:
      * Removes deny-list tags from the output.
      * Preserves critical tags (DateTime, Make, Model) that are NOT
        on the deny list.
      * NEVER modifies the source (verified by SHA-256 before/after).
      * Writes atomically via .tmp + os.replace (no .tmp left behind).
      * Manifest fields_stripped / preserved / sha256 / sizes populated.
      * Source with no deny-list tags -> manifest.fields_stripped is empty.
      * Custom deny-list parameter honoured.
  - scrub_directory:
      * Walks the glob, processes each file, returns aggregate counts.
      * Preserves relative subdirectory structure under output_dir.
      * Emits one `ingest.exif_scrubbed` audit event per file with
        sha256_before / sha256_after / fields_stripped in details.
      * Per-file scrub failure is logged + skipped (does NOT crash).
      * Creates output_dir if absent.
  - CLI: required args, exit codes, default actor, --glob honoured.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from PIL import Image
from PIL.ExifTags import TAGS

from tnv import ingest_scrub as scrub_mod
from tnv.ingest_scrub import (
    DENY_LIST_EXIF_FIELDS,
    DENY_LIST_IPTC_FIELDS,
    DENY_LIST_XMP_FIELDS,
    ScrubManifest,
    ScrubResult,
    _critical_fields_present,
    _deny_tag_ids,
    _sha256_file,
    cli,
    scrub_directory,
    scrub_file,
)


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #


_NAME_TO_TAG_ID: dict[str, int] = {name: tag_id for tag_id, name in TAGS.items()}


def _make_jpeg_with_exif(path: Path, **tag_name_to_value) -> None:
    """Mint a tiny JPEG with the given EXIF tags (by name) populated."""
    img = Image.new("RGB", (10, 10), color="white")
    exif = img.getexif()
    for name, value in tag_name_to_value.items():
        tag_id = _NAME_TO_TAG_ID.get(name)
        assert tag_id is not None, f"Unknown EXIF tag name: {name}"
        exif[tag_id] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="JPEG", exif=exif.tobytes())


def _read_exif_tag_names(path: Path) -> set[str]:
    with Image.open(path) as img:
        exif = img.getexif()
        return {TAGS.get(tag_id, f"tag_{tag_id}") for tag_id in exif.keys()}


# --------------------------------------------------------------------------- #
# Deny-list constants — drift guard                                            #
# --------------------------------------------------------------------------- #


def test_deny_list_exif_matches_documented_six_plus_makernote() -> None:
    """The compliance audit (per_tenant_trigger_surface §6.1) identified six
    name-like EXIF tags, plus MakerNote for FLIR/DJI firmware. Drift here
    is a compliance-policy change that needs explicit sign-off."""
    assert DENY_LIST_EXIF_FIELDS == frozenset({
        "Author", "Copyright", "Artist", "OwnerName",
        "CameraOwnerName", "BodySerialNumber", "MakerNote",
    })


def test_deny_list_iptc_matches_documented() -> None:
    assert DENY_LIST_IPTC_FIELDS == frozenset({"Byline", "Credit", "Contact"})


def test_deny_list_xmp_matches_documented() -> None:
    assert DENY_LIST_XMP_FIELDS == frozenset({"dc:creator", "dc:rights"})


# --------------------------------------------------------------------------- #
# _deny_tag_ids                                                                #
# --------------------------------------------------------------------------- #


def test_deny_tag_ids_resolves_known_names() -> None:
    ids = _deny_tag_ids(DENY_LIST_EXIF_FIELDS)
    # Artist (315) and Copyright (33432) are well-known stable IDs.
    assert _NAME_TO_TAG_ID["Artist"] in ids
    assert _NAME_TO_TAG_ID["Copyright"] in ids


def test_deny_tag_ids_silently_drops_unknown_names() -> None:
    """Forward-compat: a Pillow rename shouldn't crash the scrubber."""
    ids = _deny_tag_ids(frozenset({"DefinitelyNotARealEXIFTagName"}))
    assert ids == frozenset()


def test_deny_tag_ids_caches_default_set(monkeypatch) -> None:
    """Second call with the default deny list should reuse the cache."""
    # Reset the module-level cache so this test is deterministic.
    monkeypatch.setattr(scrub_mod, "_DENY_TAG_IDS", None)
    first = _deny_tag_ids(DENY_LIST_EXIF_FIELDS)
    cached = scrub_mod._DENY_TAG_IDS
    assert cached is not None
    second = _deny_tag_ids(DENY_LIST_EXIF_FIELDS)
    assert first is second  # same frozenset object => cached


def test_deny_tag_ids_does_not_cache_custom_set(monkeypatch) -> None:
    monkeypatch.setattr(scrub_mod, "_DENY_TAG_IDS", None)
    custom = frozenset({"Artist"})
    _deny_tag_ids(custom)
    assert scrub_mod._DENY_TAG_IDS is None  # cache untouched for non-default


# --------------------------------------------------------------------------- #
# _sha256_file                                                                 #
# --------------------------------------------------------------------------- #


def test_sha256_file_hex_digest(tmp_path) -> None:
    p = tmp_path / "x.bin"
    p.write_bytes(b"hello world")
    # Known SHA-256 of "hello world".
    assert _sha256_file(p) == (
        "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"
    )


def test_sha256_file_stable_across_calls(tmp_path) -> None:
    p = tmp_path / "x.bin"
    p.write_bytes(b"abc")
    assert _sha256_file(p) == _sha256_file(p)


# --------------------------------------------------------------------------- #
# scrub_file: strip / preserve / atomic / source-immutable                     #
# --------------------------------------------------------------------------- #


def test_scrub_file_removes_deny_list_tags(tmp_path) -> None:
    src = tmp_path / "src" / "DJI_0001.JPG"
    out = tmp_path / "out" / "DJI_0001.JPG"
    _make_jpeg_with_exif(
        src,
        Artist="alice@operator.example",
        Copyright="(c) 2026 Operator Co",
        DateTime="2026:05:31 12:00:00",
    )
    manifest = scrub_file(src, out)
    out_tags = _read_exif_tag_names(out)
    assert "Artist" not in out_tags
    assert "Copyright" not in out_tags
    # Non-deny-list tag survives.
    assert "DateTime" in out_tags
    # Manifest reflects what was removed.
    assert "Artist" in manifest.fields_stripped
    assert "Copyright" in manifest.fields_stripped


def test_scrub_file_passthrough_when_no_deny_list_tags(tmp_path) -> None:
    src = tmp_path / "src" / "clean.JPG"
    out = tmp_path / "out" / "clean.JPG"
    _make_jpeg_with_exif(src, DateTime="2026:05:31 12:00:00", Make="DJI")
    manifest = scrub_file(src, out)
    assert manifest.fields_stripped == ()
    # Critical fields still present and reported.
    assert "DateTime" in manifest.fields_preserved_critical
    assert "Make" in manifest.fields_preserved_critical


def test_scrub_file_never_modifies_source(tmp_path) -> None:
    """Hard contract: source file's bytes + size are bit-identical after scrub."""
    src = tmp_path / "src" / "x.JPG"
    out = tmp_path / "out" / "x.JPG"
    _make_jpeg_with_exif(src, Artist="alice", DateTime="2026:05:31 12:00:00")
    sha_before = _sha256_file(src)
    size_before = src.stat().st_size
    scrub_file(src, out)
    assert _sha256_file(src) == sha_before
    assert src.stat().st_size == size_before


def test_scrub_file_atomic_no_tmp_left_behind_on_success(tmp_path) -> None:
    src = tmp_path / "src" / "x.JPG"
    out = tmp_path / "out" / "x.JPG"
    _make_jpeg_with_exif(src, Artist="alice")
    scrub_file(src, out)
    assert out.exists()
    assert not out.with_suffix(".tmp").exists()


def test_scrub_file_manifest_sha256_distinct_when_stripped(tmp_path) -> None:
    """sha256_before != sha256_after when any deny-list tag was actually removed."""
    src = tmp_path / "src" / "x.JPG"
    out = tmp_path / "out" / "x.JPG"
    _make_jpeg_with_exif(src, Artist="alice", DateTime="2026:05:31 12:00:00")
    manifest = scrub_file(src, out)
    assert manifest.sha256_before != manifest.sha256_after
    assert manifest.file_size_before == src.stat().st_size
    assert manifest.file_size_after == out.stat().st_size


def test_scrub_file_creates_output_parent_directory(tmp_path) -> None:
    """scrub_file should mkdir(parents=True) for the output's parent."""
    src = tmp_path / "src" / "x.JPG"
    _make_jpeg_with_exif(src, Artist="alice")
    out = tmp_path / "deep" / "nested" / "missing" / "x.JPG"
    scrub_file(src, out)
    assert out.exists()


def test_scrub_file_honours_custom_deny_list(tmp_path) -> None:
    """A caller-supplied deny set should be used instead of the default."""
    src = tmp_path / "src" / "x.JPG"
    out = tmp_path / "out" / "x.JPG"
    _make_jpeg_with_exif(src, Artist="alice", Copyright="(c) 2026")
    # Strip ONLY Artist; Copyright should survive.
    manifest = scrub_file(src, out, deny_list_exif=frozenset({"Artist"}))
    out_tags = _read_exif_tag_names(out)
    assert "Artist" not in out_tags
    assert "Copyright" in out_tags
    assert "Artist" in manifest.fields_stripped
    assert "Copyright" not in manifest.fields_stripped


# --------------------------------------------------------------------------- #
# _critical_fields_present                                                     #
# --------------------------------------------------------------------------- #


def test_critical_fields_present_reports_set_tags(tmp_path) -> None:
    src = tmp_path / "src" / "x.JPG"
    _make_jpeg_with_exif(src, DateTime="2026:05:31", Make="DJI", Model="M3T")
    with Image.open(src) as img:
        exif = img.getexif()
        present = _critical_fields_present(exif)
    for name in ("DateTime", "Make", "Model"):
        assert name in present


def test_critical_fields_present_empty_when_no_critical_tags(tmp_path) -> None:
    src = tmp_path / "src" / "x.JPG"
    _make_jpeg_with_exif(src, Artist="alice")  # not a critical tag
    with Image.open(src) as img:
        exif = img.getexif()
        present = _critical_fields_present(exif)
    assert present == ()


# --------------------------------------------------------------------------- #
# scrub_directory                                                              #
# --------------------------------------------------------------------------- #


def _make_three_jpegs(src_dir: Path) -> None:
    src_dir.mkdir(parents=True, exist_ok=True)
    _make_jpeg_with_exif(src_dir / "DJI_0001.JPG", Artist="alice", DateTime="2026:05:31")
    _make_jpeg_with_exif(src_dir / "DJI_0002.JPG", Copyright="(c)", DateTime="2026:05:31")
    _make_jpeg_with_exif(src_dir / "DJI_0003.JPG", DateTime="2026:05:31")  # clean


def test_scrub_directory_counts_scrubbed_vs_passthrough(tmp_path) -> None:
    src_dir = tmp_path / "src"
    out_dir = tmp_path / "out"
    _make_three_jpegs(src_dir)
    result = scrub_directory(
        src_dir, out_dir,
        site_dir=tmp_path / "site",
        tenant_id="t", site_id="s", mission_id="m",
        actor="test",
    )
    assert result.total_files_scrubbed == 2  # 0001 (Artist) + 0002 (Copyright)
    assert result.total_files_passthrough == 1  # 0003 (clean)
    assert len(result.manifests) == 3
    for m in result.manifests:
        assert m.output_path.exists()


def test_scrub_directory_creates_output_dir_if_missing(tmp_path) -> None:
    src_dir = tmp_path / "src"
    out_dir = tmp_path / "does-not-exist-yet"
    _make_three_jpegs(src_dir)
    assert not out_dir.exists()
    scrub_directory(
        src_dir, out_dir,
        site_dir=tmp_path / "site",
        tenant_id="t", site_id="s", mission_id="m",
        actor="test",
    )
    assert out_dir.is_dir()


def test_scrub_directory_preserves_relative_structure(tmp_path) -> None:
    src_dir = tmp_path / "src"
    (src_dir / "panel-a").mkdir(parents=True)
    _make_jpeg_with_exif(src_dir / "panel-a" / "DJI_0001.JPG", Artist="alice")
    out_dir = tmp_path / "out"
    scrub_directory(
        src_dir, out_dir,
        site_dir=tmp_path / "site",
        tenant_id="t", site_id="s", mission_id="m",
        actor="test",
        glob_pattern="**/*.JPG",
    )
    assert (out_dir / "panel-a" / "DJI_0001.JPG").exists()


def test_scrub_directory_emits_one_audit_event_per_file(tmp_path) -> None:
    src_dir = tmp_path / "src"
    out_dir = tmp_path / "out"
    site_dir = tmp_path / "site"
    _make_three_jpegs(src_dir)
    scrub_directory(
        src_dir, out_dir,
        site_dir=site_dir,
        tenant_id="tenant-x", site_id="site-x", mission_id="mis-1",
        actor="tnv.test",
    )
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    events = [
        json.loads(l) for l in audit_path.read_text(encoding="utf-8").splitlines() if l
    ]
    scrub_events = [e for e in events if e["event_type"] == "ingest.exif_scrubbed"]
    assert len(scrub_events) == 3
    for ev in scrub_events:
        assert ev["domain"] == "platform"
        assert ev["actor"] == "tnv.test"
        assert ev["tenant_id"] == "tenant-x"
        # Hash + path fields must be on every event for compliance replay.
        assert "sha256_before" in ev["details"]
        assert "sha256_after" in ev["details"]
        assert "fields_stripped" in ev["details"]


def test_scrub_directory_skips_failed_files(monkeypatch, tmp_path, caplog) -> None:
    """A scrub_file failure on one input must not crash the directory walk."""
    src_dir = tmp_path / "src"
    out_dir = tmp_path / "out"
    _make_three_jpegs(src_dir)

    real_scrub_file = scrub_mod.scrub_file
    call_count = {"n": 0}

    def fail_on_second(src, dst, **kw):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise OSError("synthetic disk failure")
        return real_scrub_file(src, dst, **kw)

    monkeypatch.setattr(scrub_mod, "scrub_file", fail_on_second)
    with caplog.at_level(logging.ERROR, logger="tnv.ingest_scrub"):
        result = scrub_directory(
            src_dir, out_dir,
            site_dir=tmp_path / "site",
            tenant_id="t", site_id="s", mission_id="m",
            actor="test",
        )
    # Two successful manifests survive (the second was dropped).
    assert len(result.manifests) == 2
    assert any("failed to scrub" in rec.message for rec in caplog.records)


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_happy_path_returns_zero(tmp_path, capsys) -> None:
    src_dir = tmp_path / "src"
    out_dir = tmp_path / "out"
    site_dir = tmp_path / "site"
    _make_three_jpegs(src_dir)
    rc = cli([
        "--source-dir", str(src_dir),
        "--output-dir", str(out_dir),
        "--site-dir", str(site_dir),
        "--tenant-id", "tenant-x",
        "--site-id", "site-x",
        "--mission-id", "mis-1",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "ingest_scrub:" in out
    assert "3 file(s) processed" in out


def test_cli_returns_1_on_internal_failure(monkeypatch, tmp_path) -> None:
    def boom(*a, **k):
        raise RuntimeError("explode")
    monkeypatch.setattr(scrub_mod, "scrub_directory", boom)
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    rc = cli([
        "--source-dir", str(src_dir),
        "--output-dir", str(tmp_path / "out"),
        "--site-dir", str(tmp_path / "site"),
        "--tenant-id", "t",
        "--site-id", "s",
        "--mission-id", "m",
    ])
    assert rc == 1


def test_cli_rejects_missing_required_args() -> None:
    with pytest.raises(SystemExit):
        cli([])  # argparse exits with SystemExit on missing required args


def test_cli_default_actor_is_module_path(monkeypatch, tmp_path) -> None:
    captured: dict = {}

    def fake_scrub(**kwargs):
        captured.update(kwargs)
        return ScrubResult(
            site_dir=kwargs["site_dir"],
            source_dir=kwargs["source_dir"],
            output_dir=kwargs["output_dir"],
            manifests=(),
            total_files_scrubbed=0,
            total_files_passthrough=0,
            completed_at_utc=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ),
        )
    monkeypatch.setattr(scrub_mod, "scrub_directory", fake_scrub)
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    cli([
        "--source-dir", str(src_dir),
        "--output-dir", str(tmp_path / "out"),
        "--site-dir", str(tmp_path / "site"),
        "--tenant-id", "t",
        "--site-id", "s",
        "--mission-id", "m",
    ])
    assert captured["actor"] == "tnv.ingest_scrub.cli"


def test_cli_custom_glob_pattern_is_passed_through(monkeypatch, tmp_path) -> None:
    captured: dict = {}

    def fake_scrub(**kwargs):
        captured.update(kwargs)
        return ScrubResult(
            site_dir=kwargs["site_dir"],
            source_dir=kwargs["source_dir"],
            output_dir=kwargs["output_dir"],
            manifests=(),
            total_files_scrubbed=0,
            total_files_passthrough=0,
            completed_at_utc=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ),
        )
    monkeypatch.setattr(scrub_mod, "scrub_directory", fake_scrub)
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    cli([
        "--source-dir", str(src_dir),
        "--output-dir", str(tmp_path / "out"),
        "--site-dir", str(tmp_path / "site"),
        "--tenant-id", "t",
        "--site-id", "s",
        "--mission-id", "m",
        "--glob", "**/IR_*.JPG",
    ])
    assert captured["glob_pattern"] == "**/IR_*.JPG"


# --------------------------------------------------------------------------- #
# Manifest + Result dataclass behaviour                                        #
# --------------------------------------------------------------------------- #


def test_scrub_manifest_is_immutable() -> None:
    """frozen=True locks the manifest so callers can't tamper with audit fields."""
    m = ScrubManifest(
        source_path=Path("/x"), output_path=Path("/y"),
        fields_stripped=("Artist",), fields_preserved_critical=("DateTime",),
        file_size_before=1, file_size_after=1,
        sha256_before="a", sha256_after="b",
    )
    with pytest.raises(Exception):  # FrozenInstanceError subclasses AttributeError
        m.sha256_after = "tampered"  # type: ignore[misc]


def test_scrub_result_carries_all_manifests() -> None:
    import datetime as dt
    result = ScrubResult(
        site_dir=Path("/s"), source_dir=Path("/in"), output_dir=Path("/out"),
        manifests=(),
        total_files_scrubbed=0, total_files_passthrough=0,
        completed_at_utc=dt.datetime.now(dt.timezone.utc),
    )
    assert result.manifests == ()
    assert result.total_files_scrubbed == 0

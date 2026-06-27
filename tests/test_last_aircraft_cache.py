"""Tests for ``tnv.last_aircraft_cache`` — the per-OS-user cache
of the most-recently-picked aircraft serial.

PR γ of the G7 arc. Covers:

* ``resolve_cache_path`` returns ``~/.tnv/last_aircraft.toml``
* ``load_last_aircraft_serial`` returns empty when file missing
* ``load_last_aircraft_serial`` returns empty on malformed TOML
* ``load_last_aircraft_serial`` returns the serial on happy path
* ``save_last_aircraft`` creates the parent directory + writes
  atomic (no .tmp leftover)
* Round-trip: save + load returns the same serial
* Empty-string save clears the cache (operator picked "(none)")
* ``save_last_aircraft`` never raises on disk failure (logs only)
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from tnv.last_aircraft_cache import (
    load_last_aircraft_serial,
    resolve_cache_path,
    save_last_aircraft,
)


def test_resolve_cache_path_is_under_user_home():
    path = resolve_cache_path()
    assert path.parent.name == ".tnv"
    assert path.name == "last_aircraft.toml"
    # Lives under home directory (anywhere on the path is fine; on
    # Windows it could be C:\Users\<name>\.tnv\last_aircraft.toml).
    assert path.is_absolute()


def test_load_returns_empty_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert load_last_aircraft_serial() == ""


def test_load_returns_empty_when_malformed_toml(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".tnv").mkdir()
    (tmp_path / ".tnv" / "last_aircraft.toml").write_text(
        "this is not = valid TOML [ at all", encoding="utf-8",
    )
    assert load_last_aircraft_serial() == ""


def test_load_returns_empty_when_serial_key_not_a_string(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".tnv").mkdir()
    (tmp_path / ".tnv" / "last_aircraft.toml").write_text(
        "serial = 12345\n", encoding="utf-8",
    )
    assert load_last_aircraft_serial() == ""


def test_save_then_load_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_last_aircraft("SN-12345")
    assert load_last_aircraft_serial() == "SN-12345"


def test_save_creates_tnv_dir_if_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert not (tmp_path / ".tnv").exists()
    save_last_aircraft("SN-1")
    assert (tmp_path / ".tnv").is_dir()
    assert (tmp_path / ".tnv" / "last_aircraft.toml").is_file()


def test_save_is_atomic_no_tmp_leftover(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_last_aircraft("SN-1")
    leftover = list((tmp_path / ".tnv").glob(".last_aircraft.*.toml.tmp"))
    assert leftover == []


def test_save_empty_string_clears_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_last_aircraft("SN-1")
    save_last_aircraft("")
    assert load_last_aircraft_serial() == ""


def test_save_strips_whitespace(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_last_aircraft("  SN-1  ")
    assert load_last_aircraft_serial() == "SN-1"


def test_save_does_not_raise_on_disk_failure(tmp_path, monkeypatch):
    """Cache failures must NOT propagate to the panel — the cache
    is an optimization, not a correctness gate."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    with patch("tomli_w.dump", side_effect=OSError("disk full")):
        save_last_aircraft("SN-1")  # must not raise


def test_save_does_not_raise_when_mkdir_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    with patch.object(Path, "mkdir", side_effect=OSError("permission denied")):
        save_last_aircraft("SN-1")  # must not raise


def test_save_writes_timestamp_field(tmp_path, monkeypatch):
    """The on-disk format carries `last_used_utc` so future audits
    can show when the cache was last refreshed (debugging aid)."""
    import tomllib

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_last_aircraft("SN-1")
    path = tmp_path / ".tnv" / "last_aircraft.toml"
    with open(path, "rb") as f:
        doc = tomllib.load(f)
    assert doc["serial"] == "SN-1"
    assert "last_used_utc" in doc
    assert doc["last_used_utc"].endswith("Z")

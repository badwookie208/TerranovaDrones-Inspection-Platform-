from __future__ import annotations

"""error_presenter: map worker failures to plain language, keep the trace in a file.

No Qt needed — this is the pure mapping/logging layer behind the panels' C6
(no-traceback-to-operator) behaviour.
"""

import terranova_operator.error_presenter as ep


_TRACE = (
    "Traceback (most recent call last):\n"
    '  File "x.py", line 3, in run\n'
    "ValueError: boom internal detail"
)


def test_present_failure_returns_plain_language_no_trace(monkeypatch, tmp_path):
    monkeypatch.setattr(ep, "ERROR_LOG_PATH", tmp_path / "operator-errors.log")
    headline, action = ep.present_failure("ValueError", _TRACE, stage="pipeline")
    for s in (headline, action):
        assert "Traceback" not in s
        assert "boom internal detail" not in s
    # Unknown type falls to the generic (still safe) message.
    assert headline == ep._GENERIC[0]


def test_present_failure_maps_known_type(monkeypatch, tmp_path):
    monkeypatch.setattr(ep, "ERROR_LOG_PATH", tmp_path / "operator-errors.log")
    headline, _ = ep.present_failure("PermissionError", "trace", stage="ship")
    assert headline == "A file couldn't be opened."


def test_present_failure_writes_full_trace_to_the_log_file(monkeypatch, tmp_path):
    log = tmp_path / "sub" / "operator-errors.log"
    monkeypatch.setattr(ep, "ERROR_LOG_PATH", log)
    _, action = ep.present_failure("ValueError", _TRACE, stage="pipeline")
    assert log.exists()
    contents = log.read_text(encoding="utf-8")
    # The FULL trace is preserved in the file (that's where the detail belongs).
    assert "Traceback" in contents
    assert "boom internal detail" in contents
    assert "stage=pipeline" in contents
    # And the UI action cites where the operator can find it.
    assert str(log) in action


def test_present_failure_never_raises_when_the_log_write_fails(monkeypatch, tmp_path):
    # Parent is a FILE, so mkdir/open must fail — present_failure has to swallow it
    # (the error path must not raise a second error) and omit the path citation.
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file", encoding="utf-8")
    monkeypatch.setattr(ep, "ERROR_LOG_PATH", blocker / "nested" / "errors.log")
    headline, action = ep.present_failure("ValueError", _TRACE, stage="x")
    assert headline == ep._GENERIC[0]  # returned safely, did not raise
    assert "Technical details saved" not in action  # no path cited on write failure

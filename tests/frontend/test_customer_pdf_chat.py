from __future__ import annotations

"""Tests for the NL chat helpers (PR F).

The Anthropic client is mocked everywhere — the tests verify the
call shape and the response parsing, never make a real API call. The
``ANTHROPIC_API_KEY`` env var is set / cleared via monkeypatch so
:func:`is_available` can be exercised in both states.
"""

import json
from types import SimpleNamespace

import pytest

from frontend import customer_pdf_chat
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
)


@pytest.fixture(autouse=True)
def _clear_lru_cache():
    """is_available is lru_cached; reset between tests so env-var
    monkey-patches actually take effect."""
    customer_pdf_chat.is_available.cache_clear()
    yield
    customer_pdf_chat.is_available.cache_clear()


def _findings() -> list[Finding]:
    customer = Finding.new(
        source=FindingSource.CUSTOMER_PDF,
        component_id="MOD-01",
        defect_type="bypass diode",
        severity="critical",
        coordinates=Coordinates(x=-103.5, y=31.6),
    )
    customer.confidence_tier = ConfidenceTier.STANDARD_GPS_M
    own = Finding.new(
        source=FindingSource.OWN_INSPECTION,
        component_id="MOD-02",
        defect_type="hot spot",
        severity="high",
    )
    return [customer, own]


# ---------------------------------------------------------------------------
# is_available
# ---------------------------------------------------------------------------


def test_is_available_false_when_no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert customer_pdf_chat.is_available() is False


def test_is_available_true_when_key_set_and_sdk_importable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-fixture-1234")
    assert customer_pdf_chat.is_available() is True


def test_is_available_false_when_sdk_missing(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __builtins__.__import__

    def _fail_anthropic(name, *args, **kwargs):
        if name == "anthropic":
            raise ImportError("simulated missing SDK")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", _fail_anthropic)
    assert customer_pdf_chat.is_available() is False


# ---------------------------------------------------------------------------
# build_system_prompt
# ---------------------------------------------------------------------------


def test_system_prompt_carries_finding_count():
    prompt = customer_pdf_chat.build_system_prompt(_findings())
    assert "Findings (2 total)" in prompt


def test_system_prompt_serialises_findings_as_json():
    prompt = customer_pdf_chat.build_system_prompt(_findings())
    # Lift the JSON payload out of the template — it sits after the
    # "Findings (...)" header.
    _, _, json_part = prompt.partition("Findings (2 total):\n")
    payload = json.loads(json_part)
    assert isinstance(payload, list)
    assert len(payload) == 2
    sources = {entry["source"] for entry in payload}
    assert sources == {"customer_pdf", "own_inspection"}


def test_system_prompt_documents_source_distinction():
    """Provenance discipline — Claude must be told the two source
    values are distinct claims and filter accordingly."""
    prompt = customer_pdf_chat.build_system_prompt([])
    assert "customer_pdf" in prompt
    assert "own_inspection" in prompt
    assert "provenance" in prompt.lower()


# ---------------------------------------------------------------------------
# History trim
# ---------------------------------------------------------------------------


def test_history_serialisation_caps_at_max_turns():
    history = [
        customer_pdf_chat.ChatMessage(role="user", content=f"q{i}")
        for i in range(20)
    ]
    out = customer_pdf_chat._serialize_history(history)
    assert len(out) == customer_pdf_chat.HISTORY_TURNS_MAX
    # Tail is preserved (most-recent turns kept).
    assert out[-1] == {"role": "user", "content": "q19"}


def test_history_serialisation_handles_none():
    assert customer_pdf_chat._serialize_history(None) == []


# ---------------------------------------------------------------------------
# ask — mocked anthropic client
# ---------------------------------------------------------------------------


class _StubAnthropic:
    """Mimics the shape of ``anthropic.Anthropic().messages.create``
    sufficient for the call site under test."""

    def __init__(self, reply_text: str = "stub reply"):
        self.reply_text = reply_text
        self.last_kwargs: dict | None = None

    def _create(self, **kwargs):
        self.last_kwargs = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=self.reply_text)]
        )

    def __call__(self, *args, **kwargs):
        return self

    @property
    def messages(self):
        return SimpleNamespace(create=self._create)


def test_ask_returns_empty_when_not_available(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert customer_pdf_chat.ask(_findings(), "any question") == ""


def test_ask_returns_empty_for_blank_question(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert customer_pdf_chat.ask(_findings(), "   ") == ""


def test_ask_calls_anthropic_with_findings_prompt(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    stub = _StubAnthropic(reply_text="There are 2 findings.")
    import anthropic as _anthropic_mod

    monkeypatch.setattr(_anthropic_mod, "Anthropic", stub)
    reply = customer_pdf_chat.ask(_findings(), "how many findings?")
    assert reply == "There are 2 findings."
    assert stub.last_kwargs is not None
    assert "Findings (2 total)" in stub.last_kwargs["system"]
    assert stub.last_kwargs["messages"][-1] == {
        "role": "user",
        "content": "how many findings?",
    }


def test_ask_includes_history_in_messages(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    stub = _StubAnthropic()
    import anthropic as _anthropic_mod

    monkeypatch.setattr(_anthropic_mod, "Anthropic", stub)
    history = [
        customer_pdf_chat.ChatMessage(role="user", content="first turn"),
        customer_pdf_chat.ChatMessage(role="assistant", content="first answer"),
    ]
    customer_pdf_chat.ask(
        _findings(), "follow-up question", history=history
    )
    msgs = stub.last_kwargs["messages"]
    assert msgs[0] == {"role": "user", "content": "first turn"}
    assert msgs[1] == {"role": "assistant", "content": "first answer"}
    assert msgs[-1] == {"role": "user", "content": "follow-up question"}


def test_ask_returns_empty_when_api_raises(monkeypatch, caplog):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    import anthropic as _anthropic_mod

    class _BoomClient:
        @property
        def messages(self):
            class _Inner:
                @staticmethod
                def create(**kwargs):
                    raise RuntimeError("simulated API down")

            return _Inner()

    monkeypatch.setattr(_anthropic_mod, "Anthropic", lambda *a, **kw: _BoomClient())
    caplog.set_level("WARNING")
    assert customer_pdf_chat.ask(_findings(), "anything") == ""
    assert any("Anthropic call failed" in r.message for r in caplog.records)


def test_ask_skips_non_text_response_blocks(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    import anthropic as _anthropic_mod

    class _MultiPartClient:
        @property
        def messages(self):
            class _Inner:
                @staticmethod
                def create(**kwargs):
                    return SimpleNamespace(content=[
                        SimpleNamespace(type="text", text="hello "),
                        SimpleNamespace(type="image", text=None),
                        SimpleNamespace(type="text", text="world"),
                    ])

            return _Inner()

    monkeypatch.setattr(_anthropic_mod, "Anthropic", lambda *a, **kw: _MultiPartClient())
    assert customer_pdf_chat.ask(_findings(), "x") == "hello world"

from __future__ import annotations

from pathlib import Path

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Register custom pytest markers.

    The ``stewardship`` marker is documented in the stewardship-
    mode enforcement arc (PR #130 memo). Tests in stewarded
    domains (methane, agriculture) added AFTER the
    ``_EXISTING_STEWARDSHIP_TEST_FILES`` allowlist captured by
    :mod:`tests.test_stewardship_marker_discipline` must apply
    this marker, signalling a deliberate acknowledgement that
    the new investment is reviewable against ADR-0025.
    """
    config.addinivalue_line(
        "markers",
        "stewardship: mark a test as touching a stewarded domain "
        "(methane / agriculture) per ADR-0025. Required on NEW "
        "tests in stewarded domains; existing test files are "
        "grandfathered via the allowlist in "
        "tests/test_stewardship_marker_discipline.py.",
    )


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Return the platform root directory (the directory containing CLAUDE.md)."""
    return Path(__file__).parent.parent

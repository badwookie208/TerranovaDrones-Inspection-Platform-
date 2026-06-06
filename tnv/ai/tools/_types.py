"""Tool-def types — kept in a separate module so tool implementations
can import :class:`ToolDef` without triggering a circular import
through :mod:`tnv.ai.tools.__init__` (which itself imports the
tool implementations).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ToolDef:
    """Definition of one tool the AI assistance can invoke.

    See :mod:`tnv.ai.tools.__init__` for the field-by-field
    documentation.
    """

    name: str
    description: str
    input_schema: dict[str, Any]
    callable: Callable[..., dict]
    allowed_sensitivity_classes: tuple[str, ...]
    side_effects: bool = False
    summarise_output: Callable[[dict], dict] | None = None

    def is_allowed_for(self, sensitivity_class: str) -> bool:
        """True iff *sensitivity_class* is in the tool's allow-list."""
        return sensitivity_class in self.allowed_sensitivity_classes

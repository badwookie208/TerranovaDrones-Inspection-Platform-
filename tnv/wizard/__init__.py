"""Operator wizards for guided TOML editing.

The package is the v1 surface for the operator-wizard arc (scoped
2026-06-06 in ``docs/scoping/operator-wizard-arc-2026-06-06.md``).
Each wizard walks an operator through a paper-form-equivalent
question flow + writes the matching ``site.toml`` / ``customer.toml``
block.

PR α ships :mod:`tnv.wizard.preflight` — the pre-flight gate wizard
that satisfies the gate PR #105 introduced. Future arcs add
``tnv.wizard.site`` (full site bootstrap), ``tnv.wizard.customer``
(customer onboarding), etc.; the package layout reserves the room.

Stdlib-only; no new runtime dependencies. Interactive prompts via
``input()``; TOML write via ``tomli_w`` (already in the platform's
dev surface).
"""

__all__: list[str] = []

from __future__ import annotations

from terranova_operator.screens._placeholder import build_placeholder


def CustomersScreen():
    return build_placeholder(
        "Customers",
        "List, create, and edit customers. Reads sites/<customer>/customer.toml. "
        "Lands in PR #2 (feat(hmi): customers and sites screens).",
    )

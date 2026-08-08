from __future__ import annotations

"""What autogenerate and the drift check must NOT compare.

Lives here rather than in ``alembic/env.py`` because ``env.py`` cannot be
imported outside an Alembic run — it touches ``context.config`` at module scope.
The drift checker needs the same exclusions, and two copies of a filter list is
how the checker and the generator end up disagreeing about what counts.

🔴 THE FIRST VERSION OF THIS ENUMERATED POSTGIS TABLES BY NAME, AND CI PROVED IT
WRONG. Locally the comparison found 34 differences; in CI it found 98. The
`postgis/postgis:15-3.4` image loads the **TIGER geocoder**, which creates about
sixty more tables (`addr`, `addrfeat`, `county`, `edges`, `cousub`, the
`*_lookup` set …) that my five-name list knew nothing about. A baseline built
against a local Postgres had quietly encoded *which extensions that particular
machine happened to have installed*.

So the rule is no longer a list of names. **Only tables the models declare are
compared.** Nothing a Postgres extension creates can affect the result, on any
machine, whichever extensions are loaded.

⚠️ THE TRADE-OFF, STATED: this cannot detect "a table exists in the database but
has been deleted from the models". That is deliberate — the alternative is a
check whose output depends on the host's extension set, which is not a check.
Dropping a table is never something to let autogenerate decide anyway; it is a
migration somebody writes on purpose. Everything else still compares: columns,
types, nullability and indexes on every table the models own.
"""

from app.db.models import Base


def include_object(object_, name, type_, reflected, compare_to):
    """Compare only the tables ``Base.metadata`` declares.

    ``reflected=True`` means the object came from the database. A reflected
    table absent from the models belongs to somebody else — PostGIS, the TIGER
    geocoder, a future extension — and comparing it produces noise that varies
    by host.
    """
    if type_ == "table" and reflected and name not in Base.metadata.tables:
        return False
    # The TIGER noise arrived as INDEX diffs (`remove_index:addr.idx_tiger_*`),
    # so exclude those explicitly rather than trusting the table exclusion to
    # cascade. Belt and braces on the exact shape CI actually produced.
    if type_ == "index" and reflected:
        table = getattr(object_, "table", None)
        if table is not None and table.name not in Base.metadata.tables:
            return False
    return True

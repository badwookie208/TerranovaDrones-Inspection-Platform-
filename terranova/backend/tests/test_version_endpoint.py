"""`/version` must say what code and schema this instance is actually running.

🔴 WHY IT EXISTS. `/health` returns 200 from a container running ANY version, so
a failed deploy is invisible from outside — the backend once sat in
`Failed deploy` for **seven days** while `/health` answered 200 from the
previous image. Nothing served over HTTP could distinguish "deployed and
healthy" from "healthy, and three weeks stale".

Confirmed by probing production on 2026-09-08, before this existed:

    /health          200  {"status":"ok"}
    /version         404
    /health/detail   404
    /openapi.json    404

⛔ THE CENTRAL RULE HERE IS THAT AN ABSENT VALUE IS `null`. Off Render there is
no commit to report, and a friendly `"unknown"` / `"dev"` / `"local"` would make
an un-instrumented deploy indistinguishable from a stale one — the exact
confusion this endpoint exists to end. `null` is checkable by a monitor; a
string is not.
"""

import pytest


@pytest.mark.asyncio
async def test_version_is_served_at_all(client):
    """It was a 404 in production, which is the whole problem."""
    r = await client.get("/version")
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_it_reports_the_render_commit(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "10be477f9c2b41aa")
    r = await client.get("/version")
    assert r.json()["commit"] == "10be477f9c2b41aa"


@pytest.mark.asyncio
async def test_the_commit_is_not_truncated(client, monkeypatch):
    """Render does not document the SHA's length, so it is returned verbatim.
    Slicing to an assumed width would silently corrupt a short SHA."""
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc1234")
    assert (await client.get("/version")).json()["commit"] == "abc1234"


@pytest.mark.asyncio
async def test_an_absent_commit_is_null_not_a_friendly_string(client,
                                                              monkeypatch):
    """⛔ THE ASSERTION THIS FILE IS FOR.

    A monitor asks "is prod on the commit I shipped?". `null` answers "I do not
    know" in a way a machine can branch on. `"unknown"` is a *value*: it
    compares unequal to every real SHA and equal to itself, so a permanently
    un-instrumented service looks exactly like a permanently stale one.
    """
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    body = (await client.get("/version")).json()
    assert body["commit"] is None
    assert body["commit"] not in ("unknown", "dev", "local", "")


@pytest.mark.asyncio
async def test_an_empty_commit_is_also_null(client, monkeypatch):
    """An env var set to "" is how a misconfigured deploy presents. Empty
    string is falsy but would serialise as a value, so it must normalise."""
    monkeypatch.setenv("RENDER_GIT_COMMIT", "")
    assert (await client.get("/version")).json()["commit"] is None


@pytest.mark.asyncio
async def test_it_reports_the_applied_schema_revision(client):
    """⚠️ THE HALF THAT CATCHES A HALF-DEPLOY. An image can start correctly
    while its migrations never ran, and the container would still answer
    `/health` with 200 and report the right commit.

    Read from the DATABASE, not from the migration files: the files say what
    SHOULD be applied, and whether it was applied is the entire question. The
    test suite runs `alembic upgrade head`, so this is the real head.
    """
    rev = (await client.get("/version")).json()["schema_revision"]
    assert rev, "no alembic revision reported despite migrations having run"
    assert isinstance(rev, str)


@pytest.mark.asyncio
async def test_the_reported_revision_is_the_migrations_head(client):
    """Pins the reported value to the repo, so a stale test database or a
    half-applied chain shows up rather than passing as 'some string'."""
    import ast
    import pathlib

    versions = (pathlib.Path(__file__).resolve().parents[1]
                / "alembic" / "versions")
    revs, downs = set(), set()
    for path in versions.glob("0*.py"):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(node, ast.Assign):
                continue
            name = getattr(node.targets[0], "id", None)
            if name == "revision":
                revs.add(ast.literal_eval(node.value))
            elif name == "down_revision":
                downs.add(ast.literal_eval(node.value))
    heads = revs - downs
    assert len(heads) == 1, ("expected exactly one migration head", heads)
    assert (await client.get("/version")).json()["schema_revision"] == \
        heads.pop()


@pytest.mark.asyncio
async def test_the_other_render_fields_are_reported(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_BRANCH", "main")
    monkeypatch.setenv("RENDER_SERVICE_NAME", "terranova-backend")
    monkeypatch.setenv("RENDER_INSTANCE_ID", "srv-abc-123")
    body = (await client.get("/version")).json()
    assert body["branch"] == "main"
    assert body["service"] == "terranova-backend"
    assert body["instance"] == "srv-abc-123"


# --------------------------------------------------------------------------
# It must not become a second /health, or a source of audit noise
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_health_body_is_unchanged(client):
    """⛔ THE CONTROL ON SCOPE. `/health`'s body is minimal because a load
    balancer is its consumer. Growing it here would add a DB query for schema
    metadata to the probe that decides whether to recycle the instance."""
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_version_is_excluded_from_the_audit_log():
    """Both are ops probes, polled by monitors rather than driven by a user.
    Auditing them buries real customer activity under machine traffic."""
    from app.middleware.audit import _EXCLUDED_PATHS

    assert "/version" in _EXCLUDED_PATHS
    assert "/health" in _EXCLUDED_PATHS

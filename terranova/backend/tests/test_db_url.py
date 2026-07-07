from app.core.db_url import is_local_fallback, redact_db_url


def test_is_local_fallback_detects_localhost():
    assert is_local_fallback(
        "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova"
    )
    assert is_local_fallback("postgresql+asyncpg://u:p@127.0.0.1:5432/db")


def test_is_local_fallback_false_for_remote():
    assert not is_local_fallback(
        "postgresql+asyncpg://u:p@dpg-abc-a.oregon-postgres.render.com:5432/terranova_jroz"
    )
    assert not is_local_fallback("postgresql+asyncpg://u:p@dpg-abc-a:5432/terranova_jroz")


def test_redact_db_url_masks_password_keeps_host_and_db():
    red = redact_db_url("postgresql+asyncpg://terranova:s3cr3t@my-host:5432/terranova_jroz")
    assert "s3cr3t" not in red
    assert "***" in red
    assert "my-host" in red
    assert "terranova_jroz" in red


def test_redact_db_url_noop_without_credentials():
    # No password component → unchanged (nothing to mask).
    url = "postgresql+asyncpg://host:5432/db"
    assert redact_db_url(url) == url

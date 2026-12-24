"""Phase 1 verification tests: the package imports and config carries the spec constants.

These need no database, so they run anywhere.
"""


def test_package_imports() -> None:
    import orchestrator

    assert orchestrator.__version__ == "0.1.0"


def test_all_subpackages_importable() -> None:
    import importlib

    for pkg in (
        "core", "agents", "tools", "context", "api",
        "monitoring", "metrics", "workflows", "models",
    ):
        importlib.import_module(f"orchestrator.{pkg}")


def test_config_holds_spec_constants() -> None:
    from orchestrator.config import settings

    assert settings.agent_task_timeout_seconds == 120     # Req 1.5
    assert settings.agent_loop_max_iterations == 10       # Req 5.1
    assert settings.context_max_tokens == 128_000         # Req 4.3
    assert settings.context_retention_days == 30          # Req 4.4


def test_api_keys_parsed_from_csv() -> None:
    from orchestrator.config import Settings

    s = Settings(api_keys="a, b ,c")
    assert s.api_keys == ["a", "b", "c"]


def test_asyncpg_dsn_strips_driver() -> None:
    from orchestrator.config import Settings

    s = Settings(database_url="postgresql+asyncpg://u:p@h:5432/db")
    assert s.asyncpg_dsn == "postgresql://u:p@h:5432/db"

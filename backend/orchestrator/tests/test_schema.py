"""Phase 2 verification: the SQLAlchemy schema matches the design document's DDL.

Everything here compiles ``Base.metadata`` against the real PostgreSQL dialect, so
the exact types (JSONB, UUID, TIMESTAMPTZ, SERIAL) and the partial index predicate are
checked without needing a live database.
"""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from orchestrator.models.db import Base

PG = postgresql.dialect()

EXPECTED_TABLES = {
    "workflow_instances",
    "workflow_definitions",
    "workflow_context",
    "execution_metrics",
    "agent_loop_logs",
    "monitoring_events",
}

EXPECTED_INDEXES = {
    "idx_events_workflow_id",
    "idx_metrics_agent_role",
    "idx_context_workflow",
    "idx_context_expires",
    "idx_workflow_status",
    "idx_workflow_type",
    "idx_workflow_created",
}


def ddl(table_name: str) -> str:
    return str(CreateTable(Base.metadata.tables[table_name]).compile(dialect=PG))


# --------------------------------------------------------------------------- #
# Tables and columns
# --------------------------------------------------------------------------- #
def test_all_six_spec_tables_are_defined() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


@pytest.mark.parametrize(
    "table,columns",
    [
        (
            "workflow_instances",
            {
                "workflow_id", "workflow_type", "workflow_version", "status",
                "current_node", "state_data", "input_parameters", "output_document",
                "created_at", "updated_at",
            },
        ),
        (
            "workflow_definitions",
            {
                "id", "workflow_type", "version", "graph_definition",
                "required_agent_roles", "output_schema", "created_at",
            },
        ),
        (
            "workflow_context",
            {
                "id", "workflow_id", "step_id", "data", "token_count",
                "created_at", "expires_at",
            },
        ),
        (
            "execution_metrics",
            {
                "id", "workflow_id", "agent_role", "task_type", "duration_ms",
                "token_usage", "tool_call_count", "created_at",
            },
        ),
        (
            "agent_loop_logs",
            {
                "id", "workflow_id", "agent_role", "iteration", "input_data",
                "reasoning_trace", "selected_action", "output_data", "created_at",
            },
        ),
        (
            "monitoring_events",
            {"event_id", "workflow_id", "event_type", "payload", "created_at"},
        ),
    ],
)
def test_table_columns_match_spec(table: str, columns: set[str]) -> None:
    assert set(Base.metadata.tables[table].columns.keys()) == columns


def test_workflow_instances_uses_spec_types_and_defaults() -> None:
    sql = ddl("workflow_instances")
    assert "workflow_id UUID NOT NULL" in sql
    assert "workflow_type VARCHAR(100) NOT NULL" in sql
    assert "workflow_version VARCHAR(20) NOT NULL" in sql
    assert "status VARCHAR(20) DEFAULT 'running' NOT NULL" in sql
    assert "current_node VARCHAR(100)" in sql
    assert "state_data JSONB NOT NULL" in sql
    assert "input_parameters JSONB NOT NULL" in sql
    # output_document is the one nullable JSONB column
    assert "output_document JSONB, " in sql or "output_document JSONB\n" in sql
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in sql
    assert "PRIMARY KEY (workflow_id)" in sql


def test_serial_primary_keys_where_spec_says_serial() -> None:
    for table in ("workflow_definitions", "workflow_context", "execution_metrics",
                  "agent_loop_logs"):
        assert "id SERIAL NOT NULL" in ddl(table), table


def test_uuid_primary_key_on_monitoring_events() -> None:
    sql = ddl("monitoring_events")
    assert "event_id UUID NOT NULL" in sql
    assert "PRIMARY KEY (event_id)" in sql


def test_required_agent_roles_is_a_text_array() -> None:
    assert "required_agent_roles TEXT[] NOT NULL" in ddl("workflow_definitions")


def test_execution_metrics_column_types() -> None:
    sql = ddl("execution_metrics")
    assert "duration_ms FLOAT NOT NULL" in sql
    assert "token_usage INTEGER NOT NULL" in sql
    assert "tool_call_count INTEGER NOT NULL" in sql


def test_agent_loop_log_text_columns_are_not_null() -> None:
    """Property 18 relies on these being non-nullable at the storage layer."""
    sql = ddl("agent_loop_logs")
    assert "reasoning_trace TEXT NOT NULL" in sql
    assert "selected_action VARCHAR(200) NOT NULL" in sql
    assert "input_data JSONB NOT NULL" in sql
    assert "output_data JSONB NOT NULL" in sql


# --------------------------------------------------------------------------- #
# Constraints
# --------------------------------------------------------------------------- #
def test_workflow_definitions_unique_on_type_and_version() -> None:
    """Requirement 2.5 / Property 8: versions are addressable per workflow type."""
    assert "UNIQUE (workflow_type, version)" in ddl("workflow_definitions")


def test_workflow_context_unique_on_composite_key() -> None:
    """Property 12 round-trips context by (workflow_id, step_id)."""
    assert "UNIQUE (workflow_id, step_id)" in ddl("workflow_context")


@pytest.mark.parametrize(
    "table",
    ["workflow_context", "execution_metrics", "agent_loop_logs", "monitoring_events"],
)
def test_child_tables_reference_workflow_instances(table: str) -> None:
    assert (
        "FOREIGN KEY(workflow_id) REFERENCES workflow_instances (workflow_id)"
        in ddl(table)
    )


# --------------------------------------------------------------------------- #
# Indexes
# --------------------------------------------------------------------------- #
def test_all_seven_spec_indexes_are_defined() -> None:
    names = {ix.name for t in Base.metadata.tables.values() for ix in t.indexes}
    assert names == EXPECTED_INDEXES


def test_context_expires_index_is_partial() -> None:
    """The partial predicate keeps the 30-day retention sweep cheap."""
    index = next(
        ix
        for ix in Base.metadata.tables["workflow_context"].indexes
        if ix.name == "idx_context_expires"
    )
    sql = str(CreateIndex(index).compile(dialect=PG))
    assert "WHERE expires_at IS NOT NULL" in sql


def test_metrics_index_is_ordered_for_p95_lookup() -> None:
    """Bottleneck detection queries by (agent_role, task_type) over time."""
    index = next(
        ix
        for ix in Base.metadata.tables["execution_metrics"].indexes
        if ix.name == "idx_metrics_agent_role"
    )
    assert [c.name for c in index.columns] == ["agent_role", "task_type", "created_at"]


def test_events_index_supports_replay_range_scan() -> None:
    index = next(
        ix
        for ix in Base.metadata.tables["monitoring_events"].indexes
        if ix.name == "idx_events_workflow_id"
    )
    assert [c.name for c in index.columns] == ["workflow_id", "created_at"]


# --------------------------------------------------------------------------- #
# Migration
# --------------------------------------------------------------------------- #
def _load_migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0001_initial_schema.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0001", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_initial_migration_is_the_base_revision() -> None:
    module = _load_migration()
    assert module.revision == "0001"
    assert module.down_revision is None


def test_migration_creates_and_drops_every_table() -> None:
    module = _load_migration()
    path = Path(module.__file__).read_text(encoding="utf-8")
    for table in EXPECTED_TABLES:
        assert f'create_table(\n        "{table}"' in path, f"missing create: {table}"
        assert f'drop_table("{table}")' in path, f"missing drop: {table}"


def test_migration_creates_every_index() -> None:
    path = Path(_load_migration().__file__).read_text(encoding="utf-8")
    for index in EXPECTED_INDEXES:
        assert f'"{index}"' in path, f"missing index: {index}"


def test_alembic_target_metadata_points_at_the_schema() -> None:
    """Autogenerate in later phases diffs against these tables."""
    path = (
        Path(__file__).resolve().parents[1] / "migrations" / "env.py"
    ).read_text(encoding="utf-8")
    assert "target_metadata = Base.metadata" in path

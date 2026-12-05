from sqlalchemy import create_engine, inspect

from persistora_extract.db import Base, downgrade, migrate


def table_names(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_creates_schema_matching_models(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    migrate(url)
    engine = create_engine(url)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        assert {
            "api_keys",
            "documents",
            "schemas",
            "extractions",
            "idempotency_records",
            "review_events",
            "alembic_version",
        } <= tables
        for name, table in Base.metadata.tables.items():
            cols = {c["name"] for c in insp.get_columns(name)}
            assert cols == {c.name for c in table.columns}, name
    finally:
        engine.dispose()
    migrate(url)  # idempotent


def test_downgrade_to_base_and_back(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    migrate(url)
    downgrade(url, "base")
    assert table_names(url) <= {"alembic_version"}
    migrate(url)
    assert "extractions" in table_names(url)

from sqlalchemy import create_engine, inspect

from persistora_extract.db import Base, downgrade, migrate


def test_upgrade_creates_schema_matching_models(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    migrate(url)
    insp = inspect(create_engine(url))
    tables = set(insp.get_table_names())
    assert {
        "api_keys",
        "documents",
        "schemas",
        "extractions",
        "idempotency_records",
        "alembic_version",
    } <= tables
    for name, table in Base.metadata.tables.items():
        cols = {c["name"] for c in insp.get_columns(name)}
        assert cols == {c.name for c in table.columns}, name
    migrate(url)  # idempotent


def test_downgrade_to_base_and_back(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    migrate(url)
    downgrade(url, "base")
    assert set(inspect(create_engine(url)).get_table_names()) <= {"alembic_version"}
    migrate(url)
    assert "extractions" in inspect(create_engine(url)).get_table_names()

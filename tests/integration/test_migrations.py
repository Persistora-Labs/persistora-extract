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
            "batches",
            "batch_items",
            "clients",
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


def test_clients_migration_keeps_existing_batches(tmp_path):
    """0004 adds clients, batches.client_id and extractions.entered_data. On SQLite adding the
    foreign key rebuilds the batches table; the batch items (which cascade on delete) survive."""
    import sqlite3
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    import persistora_extract.db as db

    path = tmp_path / "m.db"
    url = f"sqlite:///{path.as_posix()}"
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(db.__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0003")
    con = sqlite3.connect(path)
    con.execute(
        "insert into batches (id, tenant_id, name, template, created_at, updated_at) "
        "values ('bat_1', 'default', 'November', 'invoice', '2026-12-01', '2026-12-01')"
    )
    con.execute(
        "insert into batch_items (id, tenant_id, batch_id, position, filename, retries, created_at, updated_at) "
        "values ('bit_1', 'default', 'bat_1', 1, 'a.pdf', 0, '2026-12-01', '2026-12-01')"
    )
    con.commit()
    con.close()

    migrate(url)
    con = sqlite3.connect(path)
    try:
        assert con.execute("select id, name, client_id from batches").fetchall() == [
            ("bat_1", "November", None)
        ]
        assert con.execute("select id, batch_id from batch_items").fetchall() == [("bit_1", "bat_1")]
        fks = con.execute("pragma foreign_key_list(batches)").fetchall()
        assert [(f[2], f[3], f[4]) for f in fks] == [("clients", "client_id", "id")]
    finally:
        con.close()

    downgrade(url, "0003")
    con = sqlite3.connect(path)
    try:
        assert "client_id" not in {r[1] for r in con.execute("pragma table_info(batches)")}
        assert con.execute("select id from batch_items").fetchall() == [("bit_1",)]
    finally:
        con.close()


# Every review event kind the code writes. SQLite ignores VARCHAR lengths, PostgreSQL does not:
# "duplicate_decision" once overflowed a VARCHAR(16) on PostgreSQL only.
REVIEW_EVENT_KINDS = ("correction", "approval", "duplicate_decision")


def test_review_event_kinds_fit_the_migrated_column(tmp_path):
    from persistora_extract.db import ReviewEvent

    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    migrate(url)
    engine = create_engine(url)
    try:
        [kind] = [c for c in inspect(engine).get_columns("review_events") if c["name"] == "kind"]
    finally:
        engine.dispose()
    longest = max(len(k) for k in REVIEW_EVENT_KINDS)
    assert kind["type"].length >= longest
    assert ReviewEvent.__table__.c.kind.type.length >= longest
    downgrade(url, "0004")
    migrate(url)

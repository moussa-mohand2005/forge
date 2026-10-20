"""Security boundaries use disposable databases, never application data."""

import hashlib
import json
import sqlite3

import pytest
from pydantic import BaseModel, ValidationError

from app import database_connector as connector


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "read fixture.db"
    with sqlite3.connect(path) as db:
        db.executescript('''
            CREATE TABLE items (id INTEGER, name TEXT, secret TEXT);
            CREATE TABLE hidden (value TEXT);
            CREATE VIEW disguised AS SELECT secret AS name FROM items;
        ''')
        db.executemany("INSERT INTO items VALUES (?, ?, ?)", [
            (i, "O'Reilly" if i == 1 else f"item {i}", "private")
            for i in range(150)
        ])
    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({
        "fixture": {"driver": "sqlite", "path": str(path),
                    "tables": {"items": ["id", "name"], "disguised": ["name"]}}
    }))
    before = hashlib.sha256(path.read_bytes()).digest()
    yield path
    assert hashlib.sha256(path.read_bytes()).digest() == before


def read(**kwargs):
    return connector.read_database(connector.DatabaseReadRequest(
        source="fixture", table="items", **kwargs))


def test_select_parameters_provenance_and_row_bound(database):
    result = read(filter={"name": "O'Reilly"})
    assert isinstance(result, BaseModel)
    assert result.ok and result.rows == [{"id": 1, "name": "O'Reilly"}]
    assert result.provenance.trust == "untrusted"
    assert result.provenance.source == "fixture"
    bounded = read(limit=100)
    assert len(bounded.rows) == 100 and bounded.truncated
    assert len(read().rows) == 20
    assert read(columns=["name"], filter={"id": 2}).rows == [{"name": "item 2"}]
    assert read(filter={"name": "' OR 1=1; DELETE FROM items; --"}).rows == []
    assert read(filter={"name": None}).rows == []


@pytest.mark.parametrize("field,value", [
    ("sql", "DELETE FROM items"), ("dsn", "postgres://secret"),
    ("path", "other.db"), ("limit", 101), ("limit", 0), ("limit", True),
    ("filter", {"id": [1]}), ("filter", {"id": float("nan")}),
    ("columns", []), ("filter", {"id": "x" * 4097}),
])
def test_request_rejects_sql_paths_and_unbounded_values(field, value):
    with pytest.raises(ValidationError):
        connector.DatabaseReadRequest(source="fixture", table="items", **{field: value})


@pytest.mark.parametrize("table,columns,filters", [
    ("hidden", None, {}), ("items; DROP TABLE items; --", None, {}),
    ("items", ["secret"], {}), ("items", ["load_extension('evil')"], {}),
    ("items", None, {"secret": "private"}),
    ("items", None, {'id" OR 1=1 --': 1}), ("disguised", None, {}),
])
def test_allowlist_and_view_denials(database, table, columns, filters):
    result = connector.read_database(connector.DatabaseReadRequest(
        source="fixture", table=table, columns=columns, filter=filters))
    assert not result.ok and not result.rows


def test_missing_invalid_config_and_metadata_never_leak(monkeypatch, database):
    status = connector.database_connector_status()
    assert status.available and isinstance(status, BaseModel)
    assert "items" in status.sources[0].tables
    assert str(database) not in status.model_dump_json()
    for raw in [None, "{}", "invalid-secret-dsn", '{"secret":{"driver":"oops"}}']:
        if raw is None:
            monkeypatch.delenv("FORGE_READ_DATABASES", raising=False)
        else:
            monkeypatch.setenv("FORGE_READ_DATABASES", raw)
        result = read()
        assert not result.ok and result.error_code.startswith("configuration_")
        assert "secret" not in result.model_dump_json()
        assert not connector.database_connector_status().available


def test_unknown_source_and_no_implicit_fallback(database):
    result = connector.read_database(connector.DatabaseReadRequest(source="conversation", table="items"))
    assert not result.ok and result.error_code == "source_not_allowed"


def test_missing_file_is_not_created(tmp_path, monkeypatch):
    path = tmp_path / "missing.db"
    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({"fixture": {
        "driver": "sqlite", "path": str(path), "tables": {"items": ["id"]}}}))
    assert not read().ok
    assert not path.exists()


def test_cell_and_result_byte_limits(tmp_path, monkeypatch):
    path = tmp_path / "large.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT)")
        db.executemany("INSERT INTO items VALUES (?)", [("x" * 4000,)] * 100)
    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({"fixture": {
        "driver": "sqlite", "path": str(path), "tables": {"items": ["name"]}}}))
    result = read(limit=100)
    assert result.ok and result.truncated and len(result.rows) < 100
    assert len(result.model_dump_json().encode()) <= connector.MAX_RESULT_BYTES
    with sqlite3.connect(path) as db:
        db.execute("UPDATE items SET name = ?", ("x" * 4097,))
    result = read(limit=1)
    assert not result.ok and result.error_code == "cell_limit_exceeded"


@pytest.mark.parametrize("value,expected", [
    ("Authorization: Bearer test-token-123", "Authorization: Bearer [REDACTED]"),
    ("password=fixture-password; keep", "password=[REDACTED]; keep"),
    ("ghp_fixture123456789", "[REDACTED]"),
    ("before\n-----BEGIN PRIVATE KEY-----\nfixture-key\n-----END PRIVATE KEY-----\nafter",
     "before\n[REDACTED]\nafter"),
    ("before\n-----BEGIN PRIVATE KEY-----\nfixture-key-without-end", "before\n[REDACTED]"),
])
def test_database_text_cells_are_redacted(tmp_path, monkeypatch, value, expected):
    path = tmp_path / "redaction.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (id INTEGER, name TEXT)")
        db.execute("INSERT INTO items VALUES (?, ?)", (7, value))
    before = path.read_bytes()
    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({"fixture": {
        "driver": "sqlite", "path": str(path), "tables": {"items": ["id", "name"]}}}))
    result = read()
    assert result.ok and result.rows == [{"id": 7, "name": expected}]
    assert result.provenance.trust == "untrusted"
    assert path.read_bytes() == before


def test_redaction_precedes_cell_and_json_caps(tmp_path, monkeypatch):
    path = tmp_path / "long-secrets.db"
    # Each raw cell exceeds the cell cap; all raw cells exceed the result cap.
    # Whole-cell redaction must happen first, preserving the complete safe result.
    value = "Bearer " + "fixture-secret-" * 500
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT)")
        db.executemany("INSERT INTO items VALUES (?)", [(value,)] * 30)
    before = path.read_bytes()
    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({"fixture": {
        "driver": "sqlite", "path": str(path), "tables": {"items": ["name"]}}}))
    result = read(limit=100)
    assert result.ok and not result.truncated
    assert result.rows == [{"name": "Bearer [REDACTED]"}] * 30
    assert "fixture-secret" not in result.model_dump_json()
    assert len(result.model_dump_json().encode()) <= connector.MAX_RESULT_BYTES
    assert path.read_bytes() == before


def test_sqlite_connection_enforces_read_only_and_authorizer(database):
    config = connector._load_sources()["fixture"]
    with connector._sqlite_connection(config) as db:
        for sql in ["DELETE FROM items", "CREATE TABLE evil (id)",
                    "PRAGMA query_only=OFF", "ATTACH DATABASE ':memory:' AS other",
                    "SELECT load_extension('evil')", "SELECT upper(name) FROM items",
                    "SELECT secret FROM items", "SELECT * FROM hidden"]:
            with pytest.raises(sqlite3.DatabaseError):
                db.execute(sql).fetchall()


def test_sqlite_timeout_interrupts_real_query(database, monkeypatch):
    monkeypatch.setattr(connector, "QUERY_TIMEOUT_SECONDS", 0)
    result = read()
    assert not result.ok and result.error_code == "query_failed"


def test_sqlite_readonly_flags_hold_without_authorizer(database):
    with connector._sqlite_connection(connector._load_sources()["fixture"]) as db:
        db.set_authorizer(None)
        assert db.execute("PRAGMA query_only").fetchone() == (1,)
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM items")
        db.execute("PRAGMA query_only=OFF")
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM items")


def test_mutated_request_cannot_bypass_limit(database):
    request = connector.DatabaseReadRequest(source="fixture", table="items")
    request.limit = 1000
    assert not connector.read_database(request).ok


def test_duplicate_config_and_wrong_driver_fields_are_unavailable(monkeypatch):
    for raw in ['{"fixture":{},"fixture":{}}', json.dumps({"fixture": {
        "driver": "sqlite", "path": "relative.db", "tables": {"items": ["id"]}}}),
        json.dumps({"fixture": {"driver": "postgresql", "dsn": "secret",
            "path": "secret", "tables": {"items": ["id"]}}})]:
        monkeypatch.setenv("FORGE_READ_DATABASES", raw)
        assert read().error_code == "configuration_invalid"


def test_postgresql_unavailable_and_errors_hide_credentials(monkeypatch):
    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({"fixture": {
        "driver": "postgresql", "dsn": "postgresql://private:password@host/db",
        "tables": {"items": ["id"]}}}))
    monkeypatch.setattr(connector, "_driver_available", lambda driver: False)
    assert read().error_code == "driver_unavailable"
    assert not connector.database_connector_status().available
    monkeypatch.setattr(connector, "_driver_available", lambda driver: True)
    import psycopg

    def unavailable(*args, **kwargs):
        raise psycopg.OperationalError("private password secret host/db")

    monkeypatch.setattr(psycopg, "connect", unavailable)
    result = read()
    assert not result.ok and result.error_code == "query_failed"
    assert not any(word in result.model_dump_json() for word in ["private", "password", "host/db"])
    assert "password" not in connector.database_connector_status().model_dump_json()


def test_postgresql_transaction_and_role_boundaries(monkeypatch):
    """Offline driver contract: no PostgreSQL server or application DSN is used."""
    import psycopg

    monkeypatch.setenv("FORGE_READ_DATABASES", json.dumps({"fixture": {
        "driver": "postgresql", "dsn": "postgresql://test-only.invalid/db",
        "tables": {"items": ["id"]}}}))
    calls = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params):
            calls.append((sql, params))

        def __iter__(self):
            return iter([(7,)])

    class Connection:
        unsafe = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params=None):
            calls.append((sql, params))
            self.sql = sql
            return self

        def fetchone(self):
            if "rolsuper" in self.sql:
                return (self.unsafe, False, False, False, False)
            if "c.oid, c.relkind" in self.sql:
                return (123, "r", False)
            if "has_table_privilege" in self.sql or "has_any_column_privilege" in self.sql:
                return (False,)
            if "relrowsecurity" in self.sql:
                return (True,)
            if "t.typname" in self.sql:
                return ("int4", "pg_catalog")
            raise AssertionError("Unexpected query")

        def cursor(self, **kwargs):
            return Cursor()

    connection = Connection()

    def connect(dsn, **kwargs):
        assert dsn == "postgresql://test-only.invalid/db"
        assert kwargs["connect_timeout"] == 3
        assert "default_transaction_read_only=on" in kwargs["options"]
        assert "statement_timeout=2000" in kwargs["options"]
        return connection

    monkeypatch.setattr(psycopg, "connect", connect)
    result = read(columns=["id"], filter={"id": 7}, limit=1)
    assert result.ok and result.rows == [{"id": 7}]
    assert calls[0][0] == "BEGIN READ ONLY"
    assert ("SET LOCAL statement_timeout = 2000", None) in calls
    assert ('SELECT "id" FROM "public"."items" WHERE "id" = %s LIMIT %s', [7, 2]) in calls
    assert calls[-1][0] == "ROLLBACK"
    calls.clear()
    connection.unsafe = True
    assert read().error_code == "unsafe_database_role"
    assert not any('FROM "public"' in sql for sql, _ in calls)
    assert calls[-1][0] == "ROLLBACK"

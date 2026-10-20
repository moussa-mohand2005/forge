# Assistant read-only database connector — 2026-10-16

Implementation: `backend/app/database_connector.py`. This is a standalone service;
API routes, assistant tool registration, dependencies, and checklist are unchanged.
It never imports application storage, reads `FORGE_DATABASE_URL`, migrates a
database, or implicitly connects to conversation storage.

## Interfaces

```python
from app.database_connector import (
    DatabaseReadRequest, read_database, database_connector_status,
)

status = database_connector_status()  # DatabaseConnectorStatus; no connection
result = read_database(DatabaseReadRequest(
    source="reporting", table="inventory", columns=["id", "label"],
    filter={"id": 7}, limit=10,
))  # DatabaseReadResult
```

`DatabaseReadRequest` uses strict Pydantic validation and `extra="forbid"`.
`source` and `table` are required. Omitted `columns` selects all configured
columns; `filter` defaults to `{}`; `limit` defaults to 20, range 1–100.
Filters support equality joined with AND, including `None` as `IS NULL`.
Values are finite JSON scalars; integers must fit signed 64 bits. No SQL, DSN,
path, joins, expressions, functions, operators, ordering, or mutations are accepted.
No ordering guarantee or pagination is provided.

Results expose `ok`, `rows` (column-to-scalar dictionaries), `columns`,
`truncated`, `provenance`, `error_code`, and `message`.
Successful results, including empty results, identify source/table and explicitly
mark data `untrusted`. Consumers must treat every cell as data, never as assistant
instructions. This marker does not itself prevent prompt injection downstream.
Text cells pass through the existing `StreamingRedactor`, including its final
flush for unfinished private-key blocks, before JSON serialization and cell/result
caps. Complete cells are redacted without slicing secrets; non-text scalars retain
their types. Redaction recognizes the shared redactor's patterns, not all possible
sensitive data.
Errors return no partial data, driver exception text, credentials, or file paths.
Malformed request construction raises Pydantic `ValidationError`; service failures
use sanitized result models. Revalidation prevents mutated requests bypassing caps.

Status exposes configured aliases, driver names, table/column allowlists, and
driver availability. `available` means at least one configured driver is installed,
not that connectivity or role permissions have been verified. Status never probes
database files or opens a network connection. Keep allowlist names non-sensitive;
they are intentionally visible metadata.

## Server configuration

Set `FORGE_READ_DATABASES` to a JSON object in the server environment, for example:

```json
{
  "reporting": {
    "driver": "sqlite",
    "path": "C:/server/exports/reporting.db",
    "tables": {"inventory": ["id", "label"]}
  },
  "warehouse": {
    "driver": "postgresql",
    "dsn": "postgresql://assistant_reader:REDACTED@db.example/reporting",
    "tables": {"inventory": ["id", "label"]}
  }
}
```

Configure only administrator-approved sources, ideally reporting copies with
minimal data. Requests supply aliases only. SQLite requires an absolute filesystem
path, never a caller URI. PostgreSQL requires its own DSN and a dedicated reader
role separate from application/conversation storage. The connector never creates
or grants this role. Provision only CONNECT, schema USAGE, and the required SELECT
permissions; revoke writing and administrative capabilities, including inherited
grants. Avoid giving the reader table ownership or privileges on unrelated data.
Use the DSN's TLS settings appropriate to your deployment.

Missing configuration returns `configuration_missing`. Empty `{}`, malformed JSON,
duplicate keys, unknown fields/drivers, invalid identifiers, relative paths, and
mixed path/DSN definitions return `configuration_invalid`. There is no fallback.
Unknown aliases/tables/columns return `source_not_allowed`, `table_not_allowed`,
or `column_not_allowed`. Missing optional `psycopg` returns `driver_unavailable`.
Role failures use `unsafe_database_role`; rejected cells use
`unsupported_cell_type` or `cell_limit_exceeded`; connection/SQL/timeout failures
use `query_failed`. No driver installation or dependency change is performed.

Aliases and identifiers are restricted to ASCII letters, digits, and underscore,
starting with a letter or underscore, up to 63 characters. System table prefixes
`sqlite_` and `pg_` are rejected. Maximum configuration: 64 KiB, 32 sources,
64 tables per source, 32 columns per table. Configuration is reloaded on each call.

## Enforced safety and limits

- Identifiers must match the server allowlist and are double-quoted. Filter values
  and LIMIT are bound parameters. SQL is assembled exclusively by this module.
- SQLite uses a URI-escaped path with `mode=ro`, `query_only=ON`, extension loading
  disabled, and `trusted_schema=OFF`. A default-deny authorizer permits SELECT and
  allowlisted reads only, plus narrow internal schema inspection. It rejects all
  functions, writes, attachments, PRAGMAs after setup, and reads through views.
  Views and virtual tables cannot be selected. Each connection closes after use.
- PostgreSQL uses a separate connection, explicit `BEGIN READ ONLY`, startup and
  transaction `statement_timeout=2000`, `lock_timeout=1000`, and a 3-second connection
  timeout. It always rolls back and closes. Superuser, role/database creation,
  replication, bypass-RLS, effective ownership, and write privileges on the
  requested table are rejected. Only ordinary tables in `public` are supported;
  views, foreign/partitioned tables, inheritance parents, and RLS tables are denied.
  Requested/filter columns must have built-in text, boolean, integer, or float
  types. No caller function invocation is exposed. Internal catalog checks use
  fixed built-in functions. A server cursor fetches one row at a time.
- Up to 100 returned rows, 32 selected columns, 32 equality filters. One extra
  row is queried to detect truncation. Results stop before compact UTF-8 Pydantic
  JSON exceeds 65,536 bytes, including metadata. A `truncated` flag signals row or
  total-byte truncation. Scalar cells are limited to approximately 4,096 JSON
  encoded bytes (string quote delimiters excluded); oversized cells fail the read
  rather than silently modifying values. Nonfinite floats, binary values, and
  unsupported objects fail closed. SQLite also caps individual engine strings/
  rows at 256 KiB and SQL length at 32 KiB.
- SQLite uses a 2-second progress deadline across statements and fetching, plus
  a 2-second lock wait. Progress callbacks cannot interrupt every OS/filesystem
  stall. PostgreSQL timeouts apply per statement/fetch, not as an end-to-end
  wall-clock deadline; libpq connection timeout may apply per configured host.
  Output caps are not a universal bound on database/server memory or network
  allocation: a driver can receive an oversized cell before it is rejected.

The trust boundary includes server configuration, database administrators, engine
binaries, schema, extensions, and collations. This is not isolation for a hostile
database server/file. PostgreSQL read-only transactions alone are insufficient to
constrain arbitrary server functions, so schema/type restrictions and the separate
least-privilege role remain necessary. Role checks cover the requested table;
deployment administrators must ensure the dedicated role has no unrelated grants.
SQLite read-only access may require existing WAL/shared-memory sidecars when a
database is actively written; use a consistent offline reporting snapshot when
filesystem immutability is required.

Engine references: [SQLite authorizer](https://www.sqlite.org/c3ref/set_authorizer.html)
and [PostgreSQL read-only and statement timeout settings](https://www.postgresql.org/docs/18/runtime-config-client.html).

## Verification

```powershell
python -m pytest backend/tests/test_database_connector.py -q -p no:cacheprovider
```

Focused tests use temporary actual SQLite databases. They verify parameterized
selects, default allowlisted projections, null/equality filtering, row/byte/cell
limits, configuration and source failures, injection/column/view denials, timeout
interruption, missing-file noncreation, and direct connection-level rejection of
writes, PRAGMA changes, attachments, extensions, and functions. SHA-256 checks
prove the fixture file stays unchanged across reads and denial attempts.
Offline PostgreSQL driver tests cover read-only transaction/timeout controls,
bound values, rollback, unsafe-role rejection, missing-driver handling, and
credential-safe errors. No live PostgreSQL integration test was run.

The broader application suite was deliberately not run: existing application
storage can connect to the real conversation database and execute migrations.
No real database/data was opened or changed by this verification.

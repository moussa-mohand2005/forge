"""Local PostgreSQL storage including opt-in repository index snapshots."""
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import psycopg
from psycopg.rows import dict_row

from app.errors import SafeAPIError

_ready = False
_lock = Lock()


@contextmanager
def database():
    global _ready
    try:
        with psycopg.connect(
            os.getenv('FORGE_DATABASE_URL', 'postgresql://postgres@127.0.0.1:5432/forg'),
            connect_timeout=3, row_factory=dict_row,
            options='-c statement_timeout=5000 -c lock_timeout=3000',
        ) as connection:
            with _lock:
                if not _ready:
                    connection.execute('SELECT pg_advisory_xact_lock(706031)')
                    for migration in sorted((Path(__file__).parent / 'migrations').glob('*.sql')):
                        connection.execute(migration.read_text(encoding='utf-8'))
                    connection.commit()
                    _ready = True
            yield connection
    except psycopg.Error as exc:
        raise SafeAPIError(503, 'database_unavailable',
                           'PostgreSQL storage is unavailable. Check backend/.env and restart the API.') from exc

import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional, Set
from .migrations import apply_migrations


def get_data_dir() -> Path:
    env_dir = os.environ.get('CSE_DATA_DIR')
    if env_dir:
        return Path(env_dir)
    return Path.cwd() / 'data'


def get_default_db_path() -> str:
    env_path = os.environ.get('CSE_DB_PATH')
    if env_path:
        return env_path
    return str(get_data_dir() / 'cse-analyst.db')


_thread_local = threading.local()
_test_db_override: Optional[sqlite3.Connection] = None
_init_lock = threading.Lock()
_write_lock = threading.RLock()
_migrated_paths: Set[str] = set()


def _configure_connection(conn: sqlite3.Connection, init_wal: bool = False) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA busy_timeout = 30000;')
    if init_wal:
        conn.execute('PRAGMA journal_mode = WAL;')
    conn.execute('PRAGMA foreign_keys = ON;')
    conn.execute('PRAGMA synchronous = NORMAL;')
    conn.execute('PRAGMA temp_store = MEMORY;')
    conn.execute('PRAGMA cache_size = -32000;')


def get_read_db() -> sqlite3.Connection:
    """Return a non-blocking read-only WAL snapshot connection (NEVER starts BEGIN IMMEDIATE)."""
    if _test_db_override is not None:
        return _test_db_override
    target = get_default_db_path()
    if target == ':memory:':
        return get_db()
    conn: Optional[sqlite3.Connection] = getattr(_thread_local, 'read_conn', None)
    conn_path: Optional[str] = getattr(_thread_local, 'read_db_path', None)
    if conn is not None and conn_path == target:
        return conn
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    # Ensure database exists & WAL initialized on primary path before opening read-only URI
    get_db()
    uri = f'file:{Path(target).resolve().as_posix()}?mode=ro'
    new_conn = sqlite3.connect(uri, uri=True, check_same_thread=False, isolation_level=None, timeout=30.0)
    new_conn.row_factory = sqlite3.Row
    new_conn.execute('PRAGMA busy_timeout = 30000;')
    new_conn.execute('PRAGMA temp_store = MEMORY;')
    new_conn.execute('PRAGMA cache_size = -32000;')
    _thread_local.read_conn = new_conn
    _thread_local.read_db_path = target
    return new_conn


def create_database(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = db_path or get_default_db_path()
    if target != ':memory:':
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False, isolation_level=None, timeout=30.0)
    if target == ':memory:':
        _configure_connection(conn, init_wal=True)
        apply_migrations(conn)
        _invalidate_sync_schema_cache()
    else:
        resolved = str(Path(target).resolve())
        with _init_lock:
            first_init = resolved not in _migrated_paths
            _configure_connection(conn, init_wal=first_init)
            if first_init:
                apply_migrations(conn)
                _migrated_paths.add(resolved)
                _invalidate_sync_schema_cache()
    return conn


def _invalidate_sync_schema_cache() -> None:
    try:
        from ..services.cloud_sync import invalidate_table_cols_cache
        invalidate_table_cols_cache()
    except Exception:
        pass


def get_db() -> sqlite3.Connection:
    if _test_db_override is not None:
        return _test_db_override
    target = get_default_db_path()
    conn: Optional[sqlite3.Connection] = getattr(_thread_local, 'conn', None)
    conn_path: Optional[str] = getattr(_thread_local, 'db_path', None)
    if conn is not None and conn_path == target:
        return conn
    if conn is not None:
        try:
            conn.close()
        except Exception as exc:
            logging.getLogger(__name__).debug('Failed closing previous sqlite connection: %s', exc)
    new_conn = create_database(target)
    _thread_local.conn = new_conn
    _thread_local.db_path = target
    return new_conn


def set_db_for_tests(db: Optional[sqlite3.Connection]) -> None:
    global _test_db_override
    _test_db_override = db


def close_db() -> None:
    global _test_db_override
    _test_db_override = None
    rconn: Optional[sqlite3.Connection] = getattr(_thread_local, 'read_conn', None)
    if rconn is not None:
        try:
            rconn.close()
        finally:
            _thread_local.read_conn = None
            _thread_local.read_db_path = None
    conn: Optional[sqlite3.Connection] = getattr(_thread_local, 'conn', None)
    if conn is not None:
        try:
            conn.close()
        finally:
            _thread_local.conn = None
            _thread_local.db_path = None


@contextmanager
def transaction(conn: Optional[sqlite3.Connection] = None) -> Iterator[sqlite3.Connection]:
    import time as _time
    with _write_lock:
        db = conn or get_db()
        in_tx = db.in_transaction
        if not in_tx:
            for attempt in range(5):
                try:
                    db.execute('BEGIN IMMEDIATE')
                    break
                except sqlite3.OperationalError as exc:
                    msg = str(exc).lower()
                    if ('locked' in msg or 'busy' in msg) and attempt < 4:
                        _time.sleep(0.05 * (attempt + 1))
                        continue
                    raise
        try:
            yield db
            if not in_tx:
                db.execute('COMMIT')
        except Exception:
            if not in_tx and db.in_transaction:
                db.execute('ROLLBACK')
            raise


write_transaction = transaction

"""Small transactional DB adapter. SQLite is default; PostgreSQL uses psycopg."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

class Database:
    def __init__(self, path: str, url: str | None = None):
        self.path, self.url = path, url
        if not url: Path(path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def transaction(self, write: bool = False):
        if self.url:
            import psycopg
            from psycopg.rows import dict_row
            conn = psycopg.connect(self.url, row_factory=dict_row)
        else:
            conn = sqlite3.connect(self.path, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
        try:
            if write and not self.url:
                conn.execute("BEGIN IMMEDIATE")
            yield Session(conn, bool(self.url))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

class Session:
    def __init__(self, conn, postgres: bool):
        self.conn, self.postgres = conn, postgres

    def execute(self, sql: str, params: tuple = ()):
        return self.conn.execute(sql.replace("?", "%s") if self.postgres else sql, params)

    def one(self, sql: str, params: tuple = ()):
        row = self.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def all(self, sql: str, params: tuple = ()):
        return [dict(row) for row in self.execute(sql, params).fetchall()]

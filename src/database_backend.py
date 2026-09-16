from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import urlparse


SQLITE_BACKEND = "sqlite"
TURSO_BACKEND = "turso"
BACKEND_ENV_NAME = "DATABASE_BACKEND"
TURSO_DATABASE_URL_ENV_NAME = "TURSO_DATABASE_URL"
TURSO_AUTH_TOKEN_ENV_NAME = "TURSO_AUTH_TOKEN"

EXPECTED_ANALYSIS_TABLES = frozenset(
    {
        "episodes",
        "episode_analyses",
        "daily_digests",
        "daily_digest_items",
        "daily_digest_deliveries",
        "synthesis_reports",
        "topic_mentions",
        "company_mentions",
        "source_references",
    }
)


class DatabaseConfigurationError(RuntimeError):
    pass


class DatabaseConnectionError(RuntimeError):
    pass


def raise_database_connection_error(message: str, exc: BaseException) -> NoReturn:
    if isinstance(exc, (KeyboardInterrupt, SystemExit, GeneratorExit)):
        raise exc
    raise DatabaseConnectionError(f"{message} ({type(exc).__name__}).") from None


@dataclass(frozen=True)
class DatabaseSettings:
    backend: str
    sqlite_path: Path
    turso_database_url: str | None = None
    turso_auth_token: str | None = None

    @property
    def is_turso(self) -> bool:
        return self.backend == TURSO_BACKEND

    @classmethod
    def from_environment(
        cls,
        sqlite_path: Path,
        environ: Mapping[str, str] | None = None,
    ) -> DatabaseSettings:
        values = os.environ if environ is None else environ
        backend = values.get(BACKEND_ENV_NAME, SQLITE_BACKEND).strip().lower()
        if backend not in {SQLITE_BACKEND, TURSO_BACKEND}:
            raise DatabaseConfigurationError(
                f"{BACKEND_ENV_NAME} must be either 'sqlite' or 'turso'."
            )
        if backend == SQLITE_BACKEND:
            return cls(backend=backend, sqlite_path=sqlite_path)

        database_url = values.get(TURSO_DATABASE_URL_ENV_NAME, "").strip()
        auth_token = values.get(TURSO_AUTH_TOKEN_ENV_NAME, "").strip()
        missing = [
            name
            for name, value in (
                (TURSO_DATABASE_URL_ENV_NAME, database_url),
                (TURSO_AUTH_TOKEN_ENV_NAME, auth_token),
            )
            if not value
        ]
        if missing:
            raise DatabaseConfigurationError(
                f"Turso backend requires: {', '.join(missing)}."
            )
        parsed = urlparse(database_url)
        if parsed.scheme not in {"libsql", "https"} or not parsed.netloc:
            raise DatabaseConfigurationError(
                f"{TURSO_DATABASE_URL_ENV_NAME} must be a valid libsql:// or https:// URL."
            )
        return cls(
            backend=backend,
            sqlite_path=sqlite_path,
            turso_database_url=database_url,
            turso_auth_token=auth_token,
        )


class DatabaseRow(Sequence[Any]):
    def __init__(self, values: Sequence[Any], columns: Sequence[str]) -> None:
        self._values = tuple(values)
        self._columns = tuple(columns)
        self._indexes = {name: index for index, name in enumerate(self._columns)}

    def __getitem__(self, key: int | slice | str) -> Any:
        if isinstance(key, str):
            return self._values[self._indexes[key]]
        return self._values[key]

    def __len__(self) -> int:
        return len(self._values)

    def keys(self) -> list[str]:
        return list(self._columns)


class CursorAdapter:
    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    @property
    def description(self):
        return self._cursor.description

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return getattr(self._cursor, "rowcount", -1)

    def _columns(self) -> list[str]:
        return [str(item[0]) for item in (self.description or ())]

    def _adapt(self, row):
        if row is None or isinstance(row, DatabaseRow):
            return row
        return DatabaseRow(row, self._columns())

    def fetchone(self):
        try:
            return self._adapt(self._cursor.fetchone())
        except BaseException as exc:
            raise_database_connection_error("Database fetch failed", exc)

    def fetchall(self) -> list[DatabaseRow]:
        try:
            return [self._adapt(row) for row in self._cursor.fetchall()]
        except BaseException as exc:
            raise_database_connection_error("Database fetch failed", exc)

    def __iter__(self) -> Iterator[DatabaseRow]:
        try:
            for row in self._cursor:
                yield self._adapt(row)
        except BaseException as exc:
            raise_database_connection_error("Database fetch failed", exc)

    def __getattr__(self, name: str):
        return getattr(self._cursor, name)


class ConnectionAdapter:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> CursorAdapter:
        try:
            return CursorAdapter(self._connection.execute(sql, parameters))
        except BaseException as exc:
            raise_database_connection_error("Database operation failed", exc)

    def executescript(self, sql_script: str):
        try:
            return self._connection.executescript(sql_script)
        except BaseException as exc:
            raise_database_connection_error("Database schema operation failed", exc)

    def commit(self) -> None:
        try:
            self._connection.commit()
        except BaseException as exc:
            raise_database_connection_error("Database commit failed", exc)

    def rollback(self) -> None:
        try:
            self._connection.rollback()
        except BaseException as exc:
            raise_database_connection_error("Database rollback failed", exc)

    def close(self) -> None:
        try:
            self._connection.close()
        except BaseException as exc:
            raise_database_connection_error("Database close failed", exc)

    def __enter__(self) -> ConnectionAdapter:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        try:
            if exc_type is None:
                self.commit()
            else:
                self.rollback()
        finally:
            self.close()
        return False

    def __getattr__(self, name: str):
        return getattr(self._connection, name)


ConnectionFactory = Callable[[], Any]


def build_connection_factory(
    settings: DatabaseSettings,
    *,
    turso_connect: Callable[..., Any] | None = None,
) -> ConnectionFactory:
    if settings.backend == SQLITE_BACKEND:
        settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)

        def connect_sqlite():
            connection = sqlite3.connect(settings.sqlite_path)
            connection.execute("PRAGMA foreign_keys = ON")
            return connection

        return connect_sqlite

    def connect_turso():
        try:
            connector = turso_connect
            if connector is None:
                import libsql

                connector = libsql.connect
            return connector(
                database=settings.turso_database_url,
                auth_token=settings.turso_auth_token,
            )
        except DatabaseConfigurationError:
            raise
        except BaseException as exc:
            raise_database_connection_error("Unable to connect to the Turso database", exc)

    return connect_turso


def open_connection(factory: ConnectionFactory) -> ConnectionAdapter:
    try:
        connection = factory()
    except (DatabaseConfigurationError, DatabaseConnectionError):
        raise
    except BaseException as exc:
        raise_database_connection_error("Unable to connect to the selected database", exc)
    return ConnectionAdapter(connection)


def check_analysis_schema(factory: ConnectionFactory) -> set[str]:
    try:
        with open_connection(factory) as connection:
            rows = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                """
            ).fetchall()
    except (DatabaseConfigurationError, DatabaseConnectionError):
        raise
    except BaseException as exc:
        raise_database_connection_error("Database health check failed", exc)

    available = {str(row[0]) for row in rows}
    return EXPECTED_ANALYSIS_TABLES - available

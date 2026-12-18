"""Połączenia z SQLite, transakcje i migracje schematu.

Wersja schematu jest przechowywana w ``PRAGMA user_version``. Przy każdym
uruchomieniu ``Database.initialize()`` wykonuje brakujące migracje w jednej
transakcji – nowa baza powstaje automatycznie, a starsza jest podnoszona do
bieżącej wersji bez utraty danych.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .errors import SchemaError, StorageError

logger = logging.getLogger(__name__)

# Białe znaki usuwane przez trim() w ograniczeniach CHECK: spacja, \t, \n, \r.
_WS = "char(32, 9, 10, 13)"

# Każdy element to jedna migracja (lista instrukcji SQL). Indeks + 1 = numer
# wersji schematu po jej wykonaniu. Istniejących migracji nie wolno zmieniać –
# zmiany schematu dopisujemy jako kolejne elementy.
MIGRATIONS: tuple[tuple[str, ...], ...] = (
    # v1 – notatki użytkownika
    (
        f"""
        CREATE TABLE notes (
            id          INTEGER PRIMARY KEY,
            title       TEXT NOT NULL
                        CHECK (length(trim(title, {_WS})) > 0 AND length(title) <= 200),
            content     TEXT NOT NULL
                        CHECK (length(trim(content, {_WS})) > 0),
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL CHECK (updated_at >= created_at)
        )
        """,
        "CREATE INDEX idx_notes_updated_at ON notes (updated_at DESC)",
    ),
    # v2 – wyniki wygenerowane przez lokalny model językowy, trzymane osobno,
    # aby nigdy nie nadpisywały treści notatki użytkownika.
    (
        f"""
        CREATE TABLE ai_results (
            id            INTEGER PRIMARY KEY,
            note_id       INTEGER NOT NULL
                          REFERENCES notes (id) ON DELETE CASCADE,
            kind          TEXT NOT NULL
                          CHECK (kind IN ('summary', 'tags', 'key_points')),
            content       TEXT NOT NULL
                          CHECK (length(trim(content, {_WS})) > 0),
            model         TEXT NOT NULL
                          CHECK (length(trim(model, {_WS})) > 0),
            generated_at  TEXT NOT NULL,
            UNIQUE (note_id, kind)
        )
        """,
    ),
)

SCHEMA_VERSION = len(MIGRATIONS)


def _casefold(value: object) -> object:
    """Funkcja SQL ``py_casefold`` – zmiana wielkości liter zgodna z Unicode.

    Wbudowane w SQLite ``lower()`` i ``LIKE`` ignorują wielkość liter tylko
    dla ASCII, więc „ŻÓŁW” nie zostałby znaleziony po wpisaniu „żółw”.
    """
    return value.casefold() if isinstance(value, str) else value


@contextmanager
def storage_errors() -> Iterator[None]:
    """Zamienia błędy SQLite i systemu plików na ``StorageError``.

    Używane jako dekorator publicznych operacji, aby GUI nie musiało znać
    wyjątków modułu ``sqlite3``. Pierwotny błąd pozostaje w ``__cause__``.
    """
    try:
        yield
    except (sqlite3.Error, OSError) as error:
        raise StorageError(f"Błąd bazy danych: {error}") from error


class Database:
    """Fabryka połączeń z plikiem bazy SQLite.

    Każda operacja otwiera własne połączenie i zawsze je zamyka – również
    w razie wyjątku – więc plik bazy nie pozostaje zablokowany.
    """

    def __init__(self, path: str | Path, timeout_seconds: float = 5.0) -> None:
        self.path = Path(path)
        self.timeout_seconds = timeout_seconds

    def _connect(self) -> sqlite3.Connection:
        # isolation_level=None: transakcje otwieramy jawnie (BEGIN/COMMIT),
        # dzięki czemu także instrukcje DDL w migracjach są atomowe.
        connection = sqlite3.connect(
            self.path, timeout=self.timeout_seconds, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("py_casefold", 1, _casefold, deterministic=True)
        return connection

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Połączenie do odczytu; zamykane po wyjściu z bloku ``with``."""
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Połączenie z otwartą transakcją.

        Po poprawnym zakończeniu bloku zmiany są zatwierdzane (COMMIT),
        a po wyjątku wycofywane (ROLLBACK). Połączenie jest zawsze zamykane.
        """
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def schema_version(self) -> int:
        with self.connection() as connection:
            return int(connection.execute("PRAGMA user_version").fetchone()[0])

    @storage_errors()
    def initialize(self) -> None:
        """Tworzy plik bazy i schemat albo wykonuje brakujące migracje."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as connection:
            current = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if current > SCHEMA_VERSION:
                raise SchemaError(
                    f"Baza {self.path.name} ma schemat w wersji {current}, "
                    f"a program obsługuje najwyżej wersję {SCHEMA_VERSION}. "
                    "Zaktualizuj program."
                )
            for version in range(current + 1, SCHEMA_VERSION + 1):
                for statement in MIGRATIONS[version - 1]:
                    connection.execute(statement)
                logger.info("Zastosowano migrację schematu do wersji %d", version)
            if current != SCHEMA_VERSION:
                # PRAGMA nie przyjmuje parametrów "?"; wstawiamy własną stałą
                # całkowitą, a nie dane od użytkownika, więc jest to bezpieczne.
                connection.execute(f"PRAGMA user_version = {int(SCHEMA_VERSION)}")

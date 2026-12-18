"""Repozytorium notatek – jedyne miejsce, w którym znajduje się SQL notatek.

GUI i usługa LLM korzystają wyłącznie z metod tej klasy. Wszystkie dane
użytkownika trafiają do zapytań jako parametry (``?``), nigdy przez
sklejanie tekstu SQL.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone

from .database import Database, storage_errors
from .errors import NoteNotFoundError
from .models import Note, validate_note

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]

_COLUMNS = "id, title, content, created_at, updated_at"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_db_time(moment: datetime) -> str:
    # Jeden stały format (UTC, mikrosekundy) – porównania i sortowanie
    # tekstowe w SQL dają wtedy ten sam wynik co porównanie dat.
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _row_to_note(row: sqlite3.Row) -> Note:
    return Note(
        id=int(row["id"]),
        title=row["title"],
        content=row["content"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


class NoteRepository:
    """Operacje CRUD i wyszukiwanie notatek."""

    def __init__(self, database: Database, clock: Clock = utc_now) -> None:
        self._db = database
        self._clock = clock

    def _now(self) -> str:
        return _to_db_time(self._clock())

    # --- Create -------------------------------------------------------------

    @storage_errors()
    def add(self, title: str, content: str) -> Note:
        """Dodaje notatkę i zwraca ją wraz z nadanym id i datami."""
        title, content = validate_note(title, content)
        now = self._now()
        with self._db.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO notes (title, content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (title, content, now, now),
            )
            note_id = int(cursor.lastrowid)
            row = self._fetch_row(connection, note_id)
        logger.info("Dodano notatkę id=%d", note_id)
        return _row_to_note(row)

    # --- Read ---------------------------------------------------------------

    @storage_errors()
    def get(self, note_id: int) -> Note:
        """Zwraca notatkę o podanym id albo zgłasza ``NoteNotFoundError``."""
        with self._db.connection() as connection:
            return _row_to_note(self._fetch_row(connection, note_id))

    @storage_errors()
    def list_notes(self) -> list[Note]:
        """Wszystkie notatki, od ostatnio zmienionej."""
        with self._db.connection() as connection:
            rows = connection.execute(
                f"SELECT {_COLUMNS} FROM notes ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        return [_row_to_note(row) for row in rows]

    @storage_errors()
    def search(self, phrase: str) -> list[Note]:
        """Notatki, których tytuł lub treść zawiera frazę.

        Wielkość liter nie ma znaczenia (także dla polskich znaków). Znaki
        ``%`` i ``_`` są traktowane dosłownie. Pusta fraza zwraca wszystkie
        notatki.
        """
        needle = phrase.strip().casefold()
        if not needle:
            return self.list_notes()
        with self._db.connection() as connection:
            rows = connection.execute(
                f"SELECT {_COLUMNS} FROM notes "
                "WHERE instr(py_casefold(title), ?) > 0 "
                "   OR instr(py_casefold(content), ?) > 0 "
                "ORDER BY updated_at DESC, id DESC",
                (needle, needle),
            ).fetchall()
        return [_row_to_note(row) for row in rows]

    @storage_errors()
    def count(self) -> int:
        with self._db.connection() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0])

    # --- Update -------------------------------------------------------------

    @storage_errors()
    def update(self, note_id: int, title: str, content: str) -> Note:
        """Zmienia tytuł i treść notatki.

        ``updated_at`` zmienia się tylko wtedy, gdy dane faktycznie się
        zmieniły; ``created_at`` pozostaje bez zmian.
        """
        title, content = validate_note(title, content)
        with self._db.transaction() as connection:
            current = self._fetch_row(connection, note_id)
            if current["title"] == title and current["content"] == content:
                return _row_to_note(current)
            # Gdyby zegar systemowy cofnął się, nie dopuszczamy daty
            # modyfikacji wcześniejszej niż data utworzenia.
            updated_at = max(self._now(), current["created_at"])
            connection.execute(
                "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
                (title, content, updated_at, note_id),
            )
            row = self._fetch_row(connection, note_id)
        logger.info("Zaktualizowano notatkę id=%d", note_id)
        return _row_to_note(row)

    # --- Delete -------------------------------------------------------------

    @storage_errors()
    def delete(self, note_id: int) -> None:
        """Usuwa notatkę (i jej wyniki AI); brak notatki to ``NoteNotFoundError``."""
        with self._db.transaction() as connection:
            cursor = connection.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            if cursor.rowcount == 0:
                raise NoteNotFoundError(note_id)
        logger.info("Usunięto notatkę id=%d", note_id)

    # --- Pomocnicze ---------------------------------------------------------

    @staticmethod
    def _fetch_row(connection: sqlite3.Connection, note_id: int) -> sqlite3.Row:
        row = connection.execute(
            f"SELECT {_COLUMNS} FROM notes WHERE id = ?", (note_id,)
        ).fetchone()
        if row is None:
            raise NoteNotFoundError(note_id)
        return row

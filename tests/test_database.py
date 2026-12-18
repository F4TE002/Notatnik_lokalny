"""Testy inicjalizacji bazy, migracji i ograniczeń schematu."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from notatnik.database import MIGRATIONS, SCHEMA_VERSION, Database
from notatnik.errors import SchemaError, StorageError

NOW = "2026-12-10T12:00:00.000000+00:00"


class DatabaseTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        # Plik w podkatalogu, którego jeszcze nie ma – initialize() ma go utworzyć.
        self.db_path = Path(self._tmp.name) / "dane" / "notatnik.db"
        self.db = Database(self.db_path)

    def tearDown(self) -> None:
        # Na Windows usunięcie katalogu nie powiedzie się, jeśli któreś
        # połączenie pozostało otwarte – to dodatkowo sprawdza ich zamykanie.
        self._tmp.cleanup()

    def table_names(self) -> set[str]:
        with self.db.connection() as connection:
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        return {row["name"] for row in rows}


class InitializeTests(DatabaseTestCase):
    def test_creates_file_and_schema(self) -> None:
        self.assertFalse(self.db_path.exists())
        self.db.initialize()
        self.assertTrue(self.db_path.exists())
        self.assertTrue({"notes", "ai_results"} <= self.table_names())
        self.assertEqual(self.db.schema_version(), SCHEMA_VERSION)

    def test_initialize_is_idempotent(self) -> None:
        self.db.initialize()
        with self.db.transaction() as connection:
            connection.execute(
                "INSERT INTO notes (title, content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                ("T", "Treść", NOW, NOW),
            )
        self.db.initialize()
        with self.db.connection() as connection:
            count = connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
        self.assertEqual(count, 1)

    def test_migrates_old_schema_without_losing_data(self) -> None:
        # Ręcznie budujemy bazę w wersji 1 (bez tabeli ai_results).
        self.db_path.parent.mkdir(parents=True)
        with self.db.transaction() as connection:
            for statement in MIGRATIONS[0]:
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 1")
            connection.execute(
                "INSERT INTO notes (title, content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                ("Stara", "Notatka sprzed migracji", NOW, NOW),
            )
        self.assertNotIn("ai_results", self.table_names())

        self.db.initialize()

        self.assertIn("ai_results", self.table_names())
        self.assertEqual(self.db.schema_version(), SCHEMA_VERSION)
        with self.db.connection() as connection:
            title = connection.execute("SELECT title FROM notes").fetchone()[0]
        self.assertEqual(title, "Stara")

    def test_refuses_newer_schema(self) -> None:
        self.db.initialize()
        with self.db.connection() as connection:
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
        with self.assertRaises(SchemaError):
            self.db.initialize()

    def test_corrupted_file_gives_storage_error(self) -> None:
        self.db_path.parent.mkdir(parents=True)
        self.db_path.write_bytes(b"to nie jest baza SQLite " * 50)
        with self.assertRaises(StorageError) as ctx:
            self.db.initialize()
        self.assertIsInstance(ctx.exception.__cause__, sqlite3.DatabaseError)


class TransactionTests(DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.db.initialize()

    def count_notes(self) -> int:
        with self.db.connection() as connection:
            return connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0]

    def test_rollback_on_exception(self) -> None:
        with self.assertRaises(RuntimeError):
            with self.db.transaction() as connection:
                connection.execute(
                    "INSERT INTO notes (title, content, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    ("T", "Treść", NOW, NOW),
                )
                raise RuntimeError("przerwanie w połowie operacji")
        self.assertEqual(self.count_notes(), 0)

    def test_commit_on_success(self) -> None:
        with self.db.transaction() as connection:
            connection.execute(
                "INSERT INTO notes (title, content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                ("T", "Treść", NOW, NOW),
            )
        self.assertEqual(self.count_notes(), 1)


class ConstraintTests(DatabaseTestCase):
    """Ograniczenia CHECK/FOREIGN KEY chronią dane także poza repozytorium."""

    def setUp(self) -> None:
        super().setUp()
        self.db.initialize()

    def insert_note(self, title: str, content: str, created: str = NOW,
                    updated: str = NOW) -> int:
        with self.db.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO notes (title, content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (title, content, created, updated),
            )
            return int(cursor.lastrowid)

    def test_blank_title_rejected(self) -> None:
        for title in ("", "   ", "\n\t"):
            with self.subTest(title=title), self.assertRaises(sqlite3.IntegrityError):
                self.insert_note(title, "Treść")

    def test_blank_content_rejected(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert_note("Tytuł", "  \n ")

    def test_too_long_title_rejected(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert_note("x" * 201, "Treść")

    def test_updated_before_created_rejected(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert_note("T", "Treść", created=NOW,
                             updated="2020-01-01T00:00:00.000000+00:00")

    def test_ai_result_requires_existing_note(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.transaction() as connection:
                connection.execute(
                    "INSERT INTO ai_results (note_id, kind, content, model, generated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (999, "summary", "Streszczenie", "llama3.2", NOW),
                )

    def test_ai_result_kind_restricted(self) -> None:
        note_id = self.insert_note("T", "Treść")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.transaction() as connection:
                connection.execute(
                    "INSERT INTO ai_results (note_id, kind, content, model, generated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (note_id, "wiersz", "Treść", "llama3.2", NOW),
                )


if __name__ == "__main__":
    unittest.main()

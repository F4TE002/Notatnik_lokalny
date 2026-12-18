"""Testy repozytorium notatek na tymczasowej bazie SQLite."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from notatnik.database import Database
from notatnik.errors import NoteNotFoundError, StorageError, ValidationError
from notatnik.repository import NoteRepository

START = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    """Zegar sterowany z testu – daty są przewidywalne, bez time.sleep()."""

    def __init__(self, start: datetime = START) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


class RepositoryTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "notatnik.db"
        self.db = Database(self.db_path)
        self.db.initialize()
        self.clock = FakeClock()
        self.repo = NoteRepository(self.db, clock=self.clock)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class CreateReadTests(RepositoryTestCase):
    def test_add_returns_saved_note(self) -> None:
        note = self.repo.add("Zakupy", "Mleko, chleb")
        self.assertIsInstance(note.id, int)
        self.assertEqual(note.title, "Zakupy")
        self.assertEqual(note.content, "Mleko, chleb")
        self.assertEqual(note.created_at, START)
        self.assertEqual(note.updated_at, START)

    def test_get_returns_same_note(self) -> None:
        added = self.repo.add("Zakupy", "Mleko, chleb")
        self.assertEqual(self.repo.get(added.id), added)

    def test_title_is_stripped_content_kept(self) -> None:
        note = self.repo.add("  Tytuł  \n", "  wcięta treść\n")
        self.assertEqual(note.title, "Tytuł")
        self.assertEqual(note.content, "  wcięta treść\n")

    def test_get_missing_raises(self) -> None:
        with self.assertRaises(NoteNotFoundError) as ctx:
            self.repo.get(42)
        self.assertEqual(ctx.exception.note_id, 42)

    def test_list_sorted_by_last_modification(self) -> None:
        first = self.repo.add("Pierwsza", "A")
        self.clock.advance(minutes=1)
        second = self.repo.add("Druga", "B")
        self.clock.advance(minutes=1)
        self.repo.update(first.id, "Pierwsza", "A – zmieniona")

        ids = [note.id for note in self.repo.list_notes()]
        self.assertEqual(ids, [first.id, second.id])

    def test_list_empty_database(self) -> None:
        self.assertEqual(self.repo.list_notes(), [])
        self.assertEqual(self.repo.count(), 0)

    def test_count(self) -> None:
        self.repo.add("A", "a")
        self.repo.add("B", "b")
        self.assertEqual(self.repo.count(), 2)


class ValidationTests(RepositoryTestCase):
    def test_empty_title_blocked(self) -> None:
        for title in ("", "   ", "\n"):
            with self.subTest(title=title), self.assertRaises(ValidationError):
                self.repo.add(title, "Treść")
        self.assertEqual(self.repo.count(), 0)

    def test_empty_content_blocked(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.add("Tytuł", "   ")
        self.assertEqual(self.repo.count(), 0)

    def test_too_long_title_blocked(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.add("x" * 201, "Treść")

    def test_message_is_readable(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            self.repo.add("", "Treść")
        self.assertIn("Tytuł", str(ctx.exception))

    def test_invalid_update_keeps_old_data(self) -> None:
        note = self.repo.add("Tytuł", "Treść")
        with self.assertRaises(ValidationError):
            self.repo.update(note.id, "Tytuł", "")
        self.assertEqual(self.repo.get(note.id), note)


class UpdateTests(RepositoryTestCase):
    def test_update_changes_data_and_updated_at_only(self) -> None:
        note = self.repo.add("Stary", "Stara treść")
        self.clock.advance(hours=2)

        updated = self.repo.update(note.id, "Nowy", "Nowa treść")

        self.assertEqual(updated.title, "Nowy")
        self.assertEqual(updated.content, "Nowa treść")
        self.assertEqual(updated.created_at, note.created_at)
        self.assertEqual(updated.updated_at, START + timedelta(hours=2))
        self.assertEqual(self.repo.get(note.id), updated)

    def test_update_without_changes_keeps_date(self) -> None:
        note = self.repo.add("Tytuł", "Treść")
        self.clock.advance(hours=1)
        self.assertEqual(self.repo.update(note.id, " Tytuł ", "Treść"), note)

    def test_update_never_before_created(self) -> None:
        note = self.repo.add("Tytuł", "Treść")
        self.clock.advance(days=-1)  # zegar systemowy cofnięty
        updated = self.repo.update(note.id, "Tytuł", "Inna treść")
        self.assertGreaterEqual(updated.updated_at, updated.created_at)

    def test_update_missing_raises(self) -> None:
        with self.assertRaises(NoteNotFoundError):
            self.repo.update(7, "Tytuł", "Treść")

    def test_update_does_not_touch_other_notes(self) -> None:
        a = self.repo.add("A", "a")
        b = self.repo.add("B", "b")
        self.clock.advance(minutes=5)
        self.repo.update(a.id, "A2", "a2")
        self.assertEqual(self.repo.get(b.id), b)


class DeleteTests(RepositoryTestCase):
    def test_delete_removes_note(self) -> None:
        note = self.repo.add("Do usunięcia", "Treść")
        self.repo.delete(note.id)
        with self.assertRaises(NoteNotFoundError):
            self.repo.get(note.id)
        self.assertEqual(self.repo.count(), 0)

    def test_delete_missing_raises_and_keeps_others(self) -> None:
        note = self.repo.add("Zostaje", "Treść")
        with self.assertRaises(NoteNotFoundError):
            self.repo.delete(note.id + 100)
        self.assertEqual(self.repo.count(), 1)

    def test_delete_cascades_ai_results(self) -> None:
        note = self.repo.add("Notatka", "Treść")
        with self.db.transaction() as connection:
            connection.execute(
                "INSERT INTO ai_results (note_id, kind, content, model, generated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (note.id, "summary", "Streszczenie", "llama3.2",
                 "2026-12-10T12:00:00.000000+00:00"),
            )
        self.repo.delete(note.id)
        with self.db.connection() as connection:
            left = connection.execute("SELECT COUNT(*) FROM ai_results").fetchone()[0]
        self.assertEqual(left, 0)


class SearchTests(RepositoryTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.shopping = self.repo.add("Zakupy", "Mleko, chleb i masło")
        self.clock.advance(minutes=1)
        self.polish = self.repo.add("ŻÓŁTA ŁÓDŹ", "Zażółć gęślą jaźń")
        self.clock.advance(minutes=1)
        self.quote = self.repo.add("Spotkanie O'Briena", "Rozmowa o \"projekcie\"")

    def ids(self, phrase: str) -> list[int]:
        return [note.id for note in self.repo.search(phrase)]

    def test_search_in_title(self) -> None:
        self.assertEqual(self.ids("zakup"), [self.shopping.id])

    def test_search_in_content(self) -> None:
        self.assertEqual(self.ids("masło"), [self.shopping.id])

    def test_search_case_insensitive_polish(self) -> None:
        self.assertEqual(self.ids("żółta łódź"), [self.polish.id])
        self.assertEqual(self.ids("GĘŚLĄ"), [self.polish.id])

    def test_search_with_apostrophe(self) -> None:
        self.assertEqual(self.ids("O'Brien"), [self.quote.id])

    def test_search_no_results(self) -> None:
        self.assertEqual(self.ids("nie ma takiej frazy"), [])

    def test_empty_phrase_returns_all(self) -> None:
        self.assertEqual(
            self.ids("   "), [self.quote.id, self.polish.id, self.shopping.id]
        )

    def test_wildcards_are_literal(self) -> None:
        self.assertEqual(self.ids("%"), [])
        self.assertEqual(self.ids("_"), [])
        percent = self.repo.add("Rabat 50%", "Promocja")
        self.assertEqual(self.ids("50%"), [percent.id])


class SafetyAndPersistenceTests(RepositoryTestCase):
    def test_locked_database_gives_storage_error(self) -> None:
        impatient = NoteRepository(Database(self.db_path, timeout_seconds=0.05))
        with self.db.transaction():  # inny program trzyma blokadę zapisu
            with self.assertRaises(StorageError):
                impatient.add("Tytuł", "Treść")
        self.assertEqual(self.repo.count(), 0)

    def test_apostrophe_and_polish_characters_roundtrip(self) -> None:
        title = "Notatka O'Reilly'ego – zażółć"
        content = "Treść z 'apostrofami', \"cudzysłowami\" i ąćęłńóśźż ĄĆĘŁŃÓŚŹŻ 🙂"
        note = self.repo.add(title, content)
        stored = self.repo.get(note.id)
        self.assertEqual(stored.title, title)
        self.assertEqual(stored.content, content)

    def test_sql_injection_is_stored_as_text(self) -> None:
        payload = "x'); DROP TABLE notes; --"
        note = self.repo.add(payload, payload)
        self.assertEqual(self.repo.get(note.id).title, payload)
        self.assertEqual(self.repo.search("DROP TABLE")[0].id, note.id)
        self.assertEqual(self.repo.count(), 1)

    def test_data_survives_restart(self) -> None:
        note = self.repo.add("Trwała", "Ma przetrwać restart")
        updated = self.repo.update(note.id, "Trwała", "Po edycji")

        # "Restart": zupełnie nowe obiekty, ten sam plik bazy.
        db = Database(self.db_path)
        db.initialize()
        repo = NoteRepository(db)
        self.assertEqual(repo.get(note.id), updated)
        self.assertEqual(repo.count(), 1)


if __name__ == "__main__":
    unittest.main()

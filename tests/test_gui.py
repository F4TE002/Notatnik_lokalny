"""Testy okna notatnika: prawdziwe widżety i baza tymczasowa, atrapy dialogów."""

from __future__ import annotations

import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from notatnik.database import Database
from notatnik.errors import StorageError
from notatnik.gui import NotesApp
from notatnik.models import Note
from notatnik.repository import NoteRepository


class GuiTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Database(Path(tmp.name) / "notatnik.db")
        self.db.initialize()
        self.repo = NoteRepository(self.db)

        patcher = mock.patch("notatnik.gui.messagebox")
        self.dialogs = patcher.start()
        self.addCleanup(patcher.stop)
        self.start_app()

    def start_app(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Brak środowiska graficznego: {error}")
        self.root.withdraw()
        self.addCleanup(self.destroy_root, self.root)
        self.app = NotesApp(self.root, self.repo)
        self.root.update()

    @staticmethod
    def destroy_root(root: tk.Tk) -> None:
        try:
            root.destroy()
        except tk.TclError:
            pass  # okno zamknięte już w teście

    # --- Działania użytkownika ---

    def type_note(self, title: str, content: str) -> None:
        self.app.title_var.set(title)
        self.app.content_text.delete("1.0", "end")
        self.app.content_text.insert("1.0", content)
        self.root.update()

    def click(self, button: tk.Widget) -> None:
        button.invoke()
        self.root.update()

    def select(self, note_id: int) -> None:
        self.app.tree.selection_set(str(note_id))
        self.root.update()

    def add_note(self, title: str, content: str) -> Note:
        note = self.repo.add(title, content)
        self.app.refresh_list()
        self.root.update()
        return note

    # --- Odczyt okna ---

    def form(self) -> tuple[str, str]:
        return self.app.title_var.get(), self.app.content_text.get("1.0", "end-1c")

    def listed_ids(self) -> list[int]:
        return [int(item) for item in self.app.tree.get_children()]


class CrudFlowTests(GuiTestCase):
    def test_add_note_appears_on_list(self) -> None:
        self.type_note("Zakupy", "Mleko\nchleb")
        self.click(self.app.save_btn)

        [note] = self.repo.list_notes()
        self.assertEqual((note.title, note.content), ("Zakupy", "Mleko\nchleb"))
        self.assertEqual(self.listed_ids(), [note.id])
        self.assertEqual(self.app.tree.selection(), (str(note.id),))
        self.assertFalse(self.app.has_unsaved_changes())

    def test_second_save_updates_instead_of_duplicating(self) -> None:
        self.type_note("Zakupy", "Mleko")
        self.click(self.app.save_btn)
        self.type_note("Zakupy", "Mleko i chleb")
        self.click(self.app.save_btn)
        self.assertEqual([n.content for n in self.repo.list_notes()], ["Mleko i chleb"])

    def test_selecting_opens_note(self) -> None:
        note = self.add_note("Tytuł", "Treść")
        self.select(note.id)
        self.assertEqual(self.form(), ("Tytuł", "Treść"))
        self.dialogs.askyesnocancel.assert_not_called()

    def test_edit_refreshes_title_on_list(self) -> None:
        note = self.add_note("Stary", "Treść")
        self.select(note.id)
        self.type_note("Nowy", "Treść")
        self.click(self.app.save_btn)
        self.assertEqual(self.app.tree.set(str(note.id), "title"), "Nowy")

    def test_restart_keeps_notes(self) -> None:
        self.type_note("Notatka O'Briena", "Zażółć gęślą jaźń")
        self.click(self.app.save_btn)
        self.app.close()
        self.start_app()
        [note_id] = self.listed_ids()
        self.select(note_id)
        self.assertEqual(self.form(), ("Notatka O'Briena", "Zażółć gęślą jaźń"))


class ValidationTests(GuiTestCase):
    def test_empty_fields_blocked_with_message(self) -> None:
        cases = (("", "Treść", "Tytuł"), ("Tytuł", "  \n", "Treść"))
        for title, content, word in cases:
            with self.subTest(title=title):
                self.dialogs.reset_mock()
                self.type_note(title, content)
                self.click(self.app.save_btn)
                self.dialogs.showwarning.assert_called_once()
                self.assertIn(word, self.dialogs.showwarning.call_args.args[1])
                self.assertEqual(self.form(), (title, content))
                self.assertEqual(self.repo.count(), 0)


class DeleteTests(GuiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.note = self.add_note("Do usunięcia", "Treść")

    def test_delete_button_needs_open_note(self) -> None:
        self.assertTrue(self.app.delete_btn.instate(["disabled"]))
        self.select(self.note.id)
        self.assertTrue(self.app.delete_btn.instate(["!disabled"]))

    def test_cancelled_delete_keeps_note(self) -> None:
        self.select(self.note.id)
        self.dialogs.askyesno.return_value = False
        self.click(self.app.delete_btn)
        self.dialogs.askyesno.assert_called_once()
        self.assertEqual(self.repo.count(), 1)
        self.assertEqual(self.form(), ("Do usunięcia", "Treść"))

    def test_confirmed_delete_clears_form_and_list(self) -> None:
        self.select(self.note.id)
        self.dialogs.askyesno.return_value = True
        self.click(self.app.delete_btn)
        self.assertEqual(self.repo.count(), 0)
        self.assertEqual(self.listed_ids(), [])
        self.assertEqual(self.form(), ("", ""))


class SearchTests(GuiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.boat = self.add_note("Łódź", "wakacje")
        self.shop = self.add_note("Zakupy", "mleko")

    def test_filters_while_typing_and_clears(self) -> None:
        self.app.search_var.set("ŁÓDŹ")
        self.assertEqual(self.listed_ids(), [self.boat.id])
        self.assertEqual(self.app.count_var.get(), "Znaleziono: 1 z 2")
        self.click(self.app.clear_btn)
        self.assertCountEqual(self.listed_ids(), [self.shop.id, self.boat.id])

    def test_search_does_not_touch_unsaved_text(self) -> None:
        self.select(self.boat.id)
        self.type_note("Łódź", "wakacje, jeszcze niezapisane")
        self.app.search_var.set("zakupy")
        self.root.update()
        self.assertEqual(self.form(), ("Łódź", "wakacje, jeszcze niezapisane"))
        self.dialogs.askyesnocancel.assert_not_called()


class UnsavedChangesTests(GuiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.first = self.add_note("Pierwsza", "A")
        self.second = self.add_note("Druga", "B")
        self.select(self.first.id)
        self.type_note("Pierwsza", "A zmienione")

    def test_cancel_stays_on_edited_note(self) -> None:
        self.dialogs.askyesnocancel.return_value = None
        self.select(self.second.id)
        self.dialogs.askyesnocancel.assert_called_once()
        self.assertEqual(self.form(), ("Pierwsza", "A zmienione"))
        self.assertEqual(self.app.tree.selection(), (str(self.first.id),))

    def test_no_discards_changes(self) -> None:
        self.dialogs.askyesnocancel.return_value = False
        self.select(self.second.id)
        self.assertEqual(self.form(), ("Druga", "B"))
        self.assertEqual(self.repo.get(self.first.id).content, "A")

    def test_yes_saves_then_opens_other_note(self) -> None:
        self.dialogs.askyesnocancel.return_value = True
        self.select(self.second.id)
        self.assertEqual(self.form(), ("Druga", "B"))
        self.assertEqual(self.app.tree.selection(), (str(self.second.id),))
        self.assertEqual(self.repo.get(self.first.id).content, "A zmienione")

    def test_yes_with_invalid_data_stays(self) -> None:
        self.type_note("", "A zmienione")
        self.dialogs.askyesnocancel.return_value = True
        self.select(self.second.id)
        self.assertEqual(self.form(), ("", "A zmienione"))
        self.assertEqual(self.app.tree.selection(), (str(self.first.id),))

    def test_cancelled_close_keeps_window(self) -> None:
        self.dialogs.askyesnocancel.return_value = None
        self.app.close()
        self.assertTrue(self.root.winfo_exists())

    def test_cancelled_new_keeps_text(self) -> None:
        self.dialogs.askyesnocancel.return_value = None
        self.click(self.app.new_btn)
        self.assertEqual(self.form(), ("Pierwsza", "A zmienione"))

    def test_revert_restores_saved_version(self) -> None:
        self.dialogs.askyesno.return_value = True
        self.click(self.app.revert_btn)
        self.assertEqual(self.form(), ("Pierwsza", "A"))
        self.assertTrue(self.app.revert_btn.instate(["disabled"]))


class FailureTests(GuiTestCase):
    def test_storage_error_keeps_text(self) -> None:
        self.type_note("Tytuł", "Ważna treść")
        with mock.patch.object(self.repo, "add", side_effect=StorageError("blokada")):
            self.click(self.app.save_btn)
        self.dialogs.showerror.assert_called_once()
        self.assertEqual(self.form(), ("Tytuł", "Ważna treść"))
        self.assertTrue(self.app.has_unsaved_changes())

    def test_note_deleted_elsewhere_can_be_saved_as_new(self) -> None:
        note = self.add_note("Tytuł", "Treść")
        self.select(note.id)
        self.type_note("Tytuł", "Nowa treść")
        self.repo.delete(note.id)

        self.click(self.app.save_btn)
        self.dialogs.showwarning.assert_called_once()
        self.assertEqual(self.form(), ("Tytuł", "Nowa treść"))

        self.click(self.app.save_btn)
        self.assertEqual([n.content for n in self.repo.list_notes()], ["Nowa treść"])


if __name__ == "__main__":
    unittest.main()

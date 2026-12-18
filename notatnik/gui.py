"""Okno notatnika (Tkinter/ttk): lista notatek i formularz edycji.

GUI nie zawiera SQL ani reguł walidacji – korzysta tylko z ``NoteRepository``
i pokazuje użytkownikowi komunikaty z wyjątków ``NotatnikError``.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from datetime import datetime
from tkinter import messagebox, ttk

from .errors import NotatnikError, NoteNotFoundError, ValidationError
from .models import Note
from .repository import NoteRepository

APP_TITLE = "Notatnik lokalny"


def format_time(moment: datetime) -> str:
    """Data z bazy (UTC) w strefie czasowej komputera."""
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


class NotesApp:
    """Główne okno aplikacji.

    ``current`` to otwarta notatka albo ``None``, gdy formularz zawiera nową,
    jeszcze niezapisaną. ``_saved_form`` pamięta zawartość formularza z chwili
    otwarcia lub zapisu – po niej rozpoznajemy niezapisane zmiany.
    """

    def __init__(self, root: tk.Tk, repository: NoteRepository) -> None:
        self.root = root
        self.repo = repository
        self.current: Note | None = None
        self._saved_form = ("", "")

        self.search_var = tk.StringVar(root)
        self.title_var = tk.StringVar(root)
        self.count_var = tk.StringVar(root)
        self.dates_var = tk.StringVar(root)
        self.status_var = tk.StringVar(root)

        root.geometry("900x560")
        root.minsize(680, 400)
        self._build_status_bar()
        panes = ttk.PanedWindow(root, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        panes.add(self._build_list(panes), weight=1)
        panes.add(self._build_form(panes), weight=2)

        self.search_var.trace_add("write", lambda *_: self.refresh_list())
        self.title_var.trace_add("write", lambda *_: self._update_state())
        self._bind_shortcuts()
        root.protocol("WM_DELETE_WINDOW", self.close)

        self._show_form(None)
        self.refresh_list()
        self.title_entry.focus_set()

    # --- Budowa okna --------------------------------------------------------

    def _build_status_bar(self) -> None:
        ttk.Label(self.root, textvariable=self.status_var, padding=(12, 6)).pack(
            side="bottom", fill="x"
        )

    def _build_list(self, parent: ttk.PanedWindow) -> ttk.Frame:
        frame = ttk.Frame(parent, padding=(0, 0, 8, 0))
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(1, weight=1)

        ttk.Label(frame, text="Szukaj:").grid(row=0, column=0, sticky="w")
        self.search_entry = ttk.Entry(frame, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.clear_btn = ttk.Button(
            frame, text="Wyczyść", command=lambda: self.search_var.set("")
        )
        self.clear_btn.grid(row=0, column=2, columnspan=2)

        self.tree = ttk.Treeview(
            frame, columns=("title", "updated"), show="headings", selectmode="browse"
        )
        self.tree.heading("title", text="Tytuł", anchor="w")
        self.tree.heading("updated", text="Zmieniono", anchor="w")
        self.tree.column("title", width=180, stretch=True)
        self.tree.column("updated", width=125, stretch=False)
        self.tree.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=8)
        scrollbar = ttk.Scrollbar(frame, command=self.tree.yview)
        scrollbar.grid(row=1, column=3, sticky="ns", pady=8)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Delete>", lambda _event: self.delete_note())

        ttk.Label(frame, textvariable=self.count_var).grid(
            row=2, column=0, columnspan=3, sticky="w"
        )
        return frame

    def _build_form(self, parent: ttk.PanedWindow) -> ttk.Frame:
        frame = ttk.Frame(parent, padding=(8, 0, 0, 0))
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)

        ttk.Label(frame, text="Tytuł:").grid(row=0, column=0, sticky="w")
        self.title_entry = ttk.Entry(frame, textvariable=self.title_var)
        self.title_entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 8))

        ttk.Label(frame, text="Treść:").grid(row=2, column=0, sticky="w")
        self.content_text = tk.Text(
            frame, wrap="word", undo=True, font="TkTextFont",
            width=40, height=10, padx=6, pady=6,
        )
        self.content_text.grid(row=3, column=0, sticky="nsew", pady=(2, 0))
        scrollbar = ttk.Scrollbar(frame, command=self.content_text.yview)
        scrollbar.grid(row=3, column=1, sticky="ns", pady=(2, 0))
        self.content_text.configure(yscrollcommand=scrollbar.set)
        self.content_text.bind("<<Modified>>", self._on_text_modified)

        ttk.Label(frame, textvariable=self.dates_var).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=6
        )

        buttons = ttk.Frame(frame)
        buttons.grid(row=5, column=0, columnspan=2, sticky="ew")
        buttons.columnconfigure(3, weight=1)  # odsuwa „Usuń” od reszty
        self.new_btn = ttk.Button(buttons, text="Nowa", command=self.new_note)
        self.save_btn = ttk.Button(buttons, text="Zapisz", command=self.save_note)
        self.revert_btn = ttk.Button(
            buttons, text="Cofnij zmiany", command=self.revert_changes
        )
        self.delete_btn = ttk.Button(buttons, text="Usuń…", command=self.delete_note)
        self.new_btn.grid(row=0, column=0)
        self.save_btn.grid(row=0, column=1, padx=6)
        self.revert_btn.grid(row=0, column=2)
        self.delete_btn.grid(row=0, column=4)
        return frame

    def _bind_shortcuts(self) -> None:
        shortcuts: dict[str, Callable[[], object]] = {
            "n": self.new_note,
            "s": self.save_note,
            "f": self.search_entry.focus_set,
        }
        for key, action in shortcuts.items():
            def handler(_event: tk.Event, action: Callable[[], object] = action) -> str:
                action()
                return "break"

            # Pole Text ma własne Ctrl+N i Ctrl+F (ruch kursora), dlatego skrót
            # przypinamy też do niego. Wielka litera działa przy Caps Locku.
            for widget in (self.root, self.content_text):
                widget.bind(f"<Control-{key}>", handler)
                widget.bind(f"<Control-{key.upper()}>", handler)

    # --- Stan formularza ----------------------------------------------------

    def _form(self) -> tuple[str, str]:
        # "end-1c" pomija znak nowej linii, który Text zawsze dodaje na końcu.
        return self.title_var.get(), self.content_text.get("1.0", "end-1c")

    def has_unsaved_changes(self) -> bool:
        return self._form() != self._saved_form

    def _show_form(self, note: Note | None) -> None:
        """Wypełnia formularz notatką albo czyści go dla nowej."""
        self.current = note
        self.title_var.set(note.title if note else "")
        self.content_text.delete("1.0", "end")
        self.content_text.insert("1.0", note.content if note else "")
        self.content_text.edit_reset()  # Ctrl+Z nie przywróci poprzedniej notatki
        self._mark_saved()

    def _mark_saved(self) -> None:
        """Uznaje obecną zawartość formularza za zgodną z bazą."""
        self._saved_form = self._form()
        self._show_dates()
        self._update_state()

    def _show_dates(self) -> None:
        if self.current is None:
            self.dates_var.set("Nowa notatka")
            return
        self.dates_var.set(
            f"Utworzono: {format_time(self.current.created_at)}   "
            f"Zmieniono: {format_time(self.current.updated_at)}"
        )

    def _on_text_modified(self, _event: tk.Event) -> None:
        # Tk zgłasza <<Modified>> raz, dopóki nie wyzerujemy znacznika.
        if self.content_text.edit_modified():
            self.content_text.edit_modified(False)
            self._update_state()

    def _update_state(self) -> None:
        unsaved = self.has_unsaved_changes()
        self.root.title(f"* {APP_TITLE}" if unsaved else APP_TITLE)
        self.revert_btn.configure(state="normal" if unsaved else "disabled")
        self.delete_btn.configure(state="normal" if self.current else "disabled")

    def _confirm_leaving(self) -> bool:
        """Pyta o niezapisane zmiany. ``False`` oznacza: zostań przy notatce."""
        if not self.has_unsaved_changes():
            return True
        answer = messagebox.askyesnocancel(
            "Niezapisane zmiany",
            "Notatka ma niezapisane zmiany. Zapisać je?",
            parent=self.root,
        )
        if answer is None:
            return False
        return self.save_note() if answer else True

    def _show_error(self, error: NotatnikError) -> None:
        messagebox.showerror("Błąd", str(error), parent=self.root)

    # --- Lista i wyszukiwanie -----------------------------------------------

    def refresh_list(self) -> None:
        """Wczytuje listę z bazy; nie zmienia zawartości formularza."""
        phrase = self.search_var.get().strip()
        try:
            notes = self.repo.search(phrase)
            total = self.repo.count() if phrase else len(notes)
        except NotatnikError as error:
            self._show_error(error)
            return
        self.tree.delete(*self.tree.get_children())
        for note in notes:
            self.tree.insert(
                "", "end", iid=str(note.id),
                values=(note.title, format_time(note.updated_at)),
            )
        if phrase:
            self.count_var.set(f"Znaleziono: {len(notes)} z {total}")
        else:
            self.count_var.set(f"Notatek: {total}" if total else "Brak notatek")
        self._mark_current()

    def _mark_current(self) -> None:
        """Zaznacza na liście otwartą notatkę (jeśli jest widoczna)."""
        if self.current and self.tree.exists(str(self.current.id)):
            item = str(self.current.id)
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.tree.see(item)
        else:
            self.tree.selection_set(())

    def _on_select(self, _event: tk.Event) -> None:
        selected = self.tree.selection()
        if not selected:
            return
        note_id = int(selected[0])
        # Zaznaczenie ustawione przez program, a nie przez użytkownika.
        if self.current and self.current.id == note_id:
            return
        self.open_note(note_id)

    # --- Operacje na notatkach ----------------------------------------------

    def open_note(self, note_id: int) -> None:
        if self._confirm_leaving():
            try:
                self._show_form(self.repo.get(note_id))
                self.status_var.set("")
            except NotatnikError as error:
                self._show_error(error)
                self.refresh_list()
        self._mark_current()  # po anulowaniu wraca zaznaczenie otwartej notatki

    def new_note(self) -> None:
        if not self._confirm_leaving():
            return
        self._show_form(None)
        self._mark_current()
        self.status_var.set("")
        self.title_entry.focus_set()

    def save_note(self) -> bool:
        """Zapisuje formularz. Po błędzie wpisany tekst zostaje w oknie."""
        title, content = self._form()
        try:
            if self.current is None:
                note = self.repo.add(title, content)
            else:
                note = self.repo.update(self.current.id, title, content)
        except ValidationError as error:
            messagebox.showwarning("Nie można zapisać", str(error), parent=self.root)
            if title.strip() and not content.strip():
                self.content_text.focus_set()
            else:
                self.title_entry.focus_set()
            return False
        except NoteNotFoundError:
            self._keep_text_of_missing_note()
            return False
        except NotatnikError as error:
            self._show_error(error)
            return False

        # Pola treści nie wypełniamy od nowa, żeby kursor, przewinięcie
        # i historia Ctrl+Z zostały na miejscu.
        self.current = note
        self.title_var.set(note.title)
        self._mark_saved()
        self.refresh_list()
        message = f"Zapisano „{note.title}”."
        if not self.tree.exists(str(note.id)):
            message += " Nie ma jej na liście, bo nie pasuje do wyszukiwania."
        self.status_var.set(message)
        return True

    def _keep_text_of_missing_note(self) -> None:
        """Notatkę usunięto poza tym oknem – tekst zostaje jako nowa notatka."""
        self.current = None
        self._saved_form = ("", "")
        self._show_dates()
        self._update_state()
        self.refresh_list()
        messagebox.showwarning(
            "Notatka nie istnieje",
            "Ta notatka została w międzyczasie usunięta. Tekst pozostał "
            "w formularzu – ponowny zapis utworzy nową notatkę.",
            parent=self.root,
        )

    def revert_changes(self) -> None:
        """Przywraca ostatnio zapisaną wersję po potwierdzeniu."""
        if not self.has_unsaved_changes():
            return
        if messagebox.askyesno(
            "Cofnij zmiany",
            "Odrzucić niezapisane zmiany? Nie będzie można ich odzyskać.",
            default="no", icon="warning", parent=self.root,
        ):
            self._show_form(self.current)
            self.status_var.set("Cofnięto niezapisane zmiany.")

    def delete_note(self) -> None:
        if self.current is None:
            return
        note = self.current
        if not messagebox.askyesno(
            "Usuń notatkę",
            f"Usunąć notatkę „{note.title}”? Tej operacji nie można cofnąć.",
            default="no", icon="warning", parent=self.root,
        ):
            return
        try:
            self.repo.delete(note.id)
        except NoteNotFoundError:
            pass  # już usunięta – efekt jest taki, jakiego chciał użytkownik
        except NotatnikError as error:
            self._show_error(error)
            return
        self._show_form(None)
        self.refresh_list()
        self.status_var.set(f"Usunięto „{note.title}”.")

    def close(self) -> None:
        if self._confirm_leaving():
            self.root.destroy()

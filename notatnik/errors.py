"""Wyjątki aplikacji.

Wszystkie błędy zgłaszane przez warstwę danych dziedziczą po ``NotatnikError``,
dzięki czemu GUI może je przechwycić jednym ``except`` i pokazać komunikat
bez zamykania programu.
"""

from __future__ import annotations


class NotatnikError(Exception):
    """Bazowa klasa błędów notatnika."""


class ValidationError(NotatnikError):
    """Dane notatki są niepoprawne (np. pusty tytuł lub treść)."""


class NoteNotFoundError(NotatnikError):
    """Notatka o podanym identyfikatorze nie istnieje."""

    def __init__(self, note_id: int) -> None:
        super().__init__(f"Notatka o id={note_id} nie istnieje.")
        self.note_id = note_id


class StorageError(NotatnikError):
    """Nie udało się odczytać lub zapisać bazy (np. plik jest zablokowany)."""


class SchemaError(NotatnikError):
    """Schemat bazy danych jest w wersji, której program nie obsługuje."""

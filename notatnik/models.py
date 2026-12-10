"""Model danych notatki oraz reguły walidacji."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .errors import ValidationError

TITLE_MAX_LENGTH = 200


@dataclass(frozen=True, slots=True)
class Note:
    """Pojedyncza notatka zapisana w bazie.

    Daty są przechowywane w UTC (obiekty ``datetime`` ze strefą czasową).
    """

    id: int
    title: str
    content: str
    created_at: datetime
    updated_at: datetime


def validate_note(title: str, content: str) -> tuple[str, str]:
    """Sprawdza dane notatki i zwraca je w postaci gotowej do zapisu.

    Tytuł jest przycinany z białych znaków na brzegach. Treść zapisujemy
    bez zmian – liczą się w niej np. wcięcia – ale nie może być pusta.

    Raises:
        ValidationError: gdy tytuł lub treść są puste albo tytuł jest za długi.
    """
    if not isinstance(title, str) or not isinstance(content, str):
        raise ValidationError("Tytuł i treść muszą być tekstem.")

    clean_title = title.strip()
    if not clean_title:
        raise ValidationError("Tytuł notatki nie może być pusty.")
    if len(clean_title) > TITLE_MAX_LENGTH:
        raise ValidationError(
            f"Tytuł może mieć najwyżej {TITLE_MAX_LENGTH} znaków "
            f"(obecnie {len(clean_title)})."
        )
    if not content.strip():
        raise ValidationError("Treść notatki nie może być pusta.")
    return clean_title, content

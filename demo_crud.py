"""Demonstracja etapu 1: tworzenie bazy i operacje CRUD z poziomu Pythona.

Uruchomienie:
    python demo_crud.py                 # baza w data/demo.db
    python demo_crud.py --db inna.db    # własna ścieżka

Ponowne uruchomienie pokazuje, że dane przetrwały restart programu.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from notatnik.database import Database
from notatnik.errors import NoteNotFoundError, ValidationError
from notatnik.models import Note
from notatnik.repository import NoteRepository

DEFAULT_DB = Path(__file__).resolve().parent / "data" / "demo.db"


def show(note: Note) -> str:
    created = note.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    updated = note.updated_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    return (f"  #{note.id} „{note.title}” – {note.content!r}\n"
            f"      utworzono {created}, zmieniono {updated}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB,
                        help="ścieżka do pliku bazy (domyślnie data/demo.db)")
    args = parser.parse_args()
    # Polskie znaki także przy przekierowaniu wyjścia do pliku/potoku na Windows.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="[log] %(message)s")

    database = Database(args.db)
    database.initialize()
    repo = NoteRepository(database)
    print(f"Baza: {args.db} (schemat v{database.schema_version()}), "
          f"notatek na starcie: {repo.count()}\n")

    print("1. CREATE")
    shopping = repo.add("Zakupy", "Mleko, chleb, masło")
    polish = repo.add("Spotkanie z O'Brienem", "Zażółć gęślą jaźń – omówić projekt")
    print(show(shopping))
    print(show(polish))

    print("\n2. READ – pojedyncza notatka")
    print(show(repo.get(polish.id)))

    print("\n3. UPDATE – zmienia się tylko data modyfikacji")
    updated = repo.update(shopping.id, "Zakupy na sobotę", "Mleko, chleb, masło, jajka")
    print(show(updated))

    print("\n4. SEARCH – „GĘŚLĄ” (wielkość liter bez znaczenia)")
    for note in repo.search("GĘŚLĄ"):
        print(show(note))

    print("\n5. Walidacja – próba zapisu pustej notatki")
    try:
        repo.add("   ", "treść")
    except ValidationError as error:
        print(f"  zablokowano: {error}")

    print("\n6. DELETE")
    repo.delete(shopping.id)
    try:
        repo.get(shopping.id)
    except NoteNotFoundError as error:
        print(f"  {error}")

    print(f"\n7. LIST – wszystkie notatki ({repo.count()}):")
    for note in repo.list_notes():
        print(show(note))


if __name__ == "__main__":
    main()

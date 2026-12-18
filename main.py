"""Uruchomienie notatnika: python main.py [--db ścieżka]."""

from __future__ import annotations

import argparse
import logging
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from notatnik.database import Database
from notatnik.errors import NotatnikError
from notatnik.gui import APP_TITLE, NotesApp
from notatnik.repository import NoteRepository

DEFAULT_DB = Path(__file__).resolve().parent / "data" / "notatnik.db"


def enable_sharp_text() -> None:
    """Na Windows wyłącza rozmyte skalowanie okna na ekranach o dużym DPI."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass  # starszy Windows – okno działa, tylko mniej ostre


def main() -> int:
    parser = argparse.ArgumentParser(description="Inteligentny notatnik lokalny")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB,
                        help="ścieżka do pliku bazy (domyślnie data/notatnik.db)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")

    enable_sharp_text()
    root = tk.Tk()
    database = Database(args.db)
    try:
        database.initialize()
    except NotatnikError as error:
        root.withdraw()
        messagebox.showerror(APP_TITLE, f"Nie można otworzyć bazy {args.db}.\n\n{error}")
        return 1
    NotesApp(root, NoteRepository(database))
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

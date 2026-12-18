# Inteligentny notatnik lokalny

Projekt 3 z przedmiotu Programowanie V.

Autor: Grzegorz Dyląg

## Cel projektu

Lokalna aplikacja (Python + Tkinter) do tworzenia, przeglądania, edycji,
wyszukiwania i usuwania notatek. Dane są przechowywane w lokalnej bazie
SQLite. Opcjonalnie lokalny model językowy uruchomiony przez Ollama
przygotowuje streszczenie, tagi lub kluczowe informacje z notatki.
Notatki nigdy nie są wysyłane do usług chmurowych, a podstawowe funkcje
działają także bez Ollamy.

## Stan prac

| Etap | Zakres | Stan |
|------|--------|------|
| Lab. 10 | Model danych, inicjalizacja SQLite, repozytorium CRUD, testy | gotowe |
| Lab. 11 | GUI notatnika, CRUD, wyszukiwanie i walidacja | gotowe |
| Lab. 12 | Ollama, praca w tle, odporność, dokumentacja | w planach |

## Wymagania

- Python 3.10 lub nowszy – <https://www.python.org/downloads/>
- Tkinter – dołączony do Pythona na Windowsie i macOS
  (na Linuksie np.: `sudo apt install python3-tk`)
- Obecna wersja korzysta wyłącznie z biblioteki standardowej (`sqlite3`,
  `tkinter`), więc nie trzeba niczego instalować.

## Uruchomienie

```bash
python main.py                       # baza w data/notatnik.db
python main.py --db moja.db          # własna ścieżka do bazy
```

### Obsługa okna

Po lewej stronie jest lista notatek z wyszukiwarką, po prawej formularz
otwartej notatki.

| Czynność | Jak |
|----------|-----|
| Dodanie | „Nowa” (Ctrl+N), wpisanie tytułu i treści, „Zapisz” (Ctrl+S) |
| Otwarcie | kliknięcie notatki na liście |
| Edycja | zmiana tekstu i „Zapisz”; „Cofnij zmiany” przywraca zapisaną wersję |
| Wyszukiwanie | pole „Szukaj” (Ctrl+F) – lista filtruje się podczas pisania |
| Usunięcie | „Usuń…” (lub Delete na liście), po potwierdzeniu |

- Pusty tytuł lub treść blokuje zapis i wyświetla komunikat.
- Przy niezapisanych zmianach (gwiazdka w tytule okna) otwarcie innej notatki,
  „Nowa” i zamknięcie okna pytają, czy zapisać. „Anuluj” zostawia wszystko
  bez zmian.
- Błąd bazy nie usuwa tekstu z formularza, więc zapis można ponowić.

### Demonstracja CRUD bez okna (etap 1)

Skrypt demonstracyjny tworzy bazę i wykonuje na niej wszystkie operacje
CRUD oraz wyszukiwanie:

```bash
python demo_crud.py                  # baza w data/demo.db
python demo_crud.py --db moja.db     # własna ścieżka do bazy
```

Drugie uruchomienie pokazuje na starcie liczbę notatek z poprzedniego –
dane przetrwały restart programu.

## Testy

```bash
python -m unittest -v
```

Testy działają na tymczasowej bazie w katalogu tymczasowym (nie dotykają
`data/`). Obejmują m.in.:

- automatyczne tworzenie bazy i schematu oraz migrację starszej wersji
  schematu bez utraty danych,
- transakcje (wycofanie zmian po błędzie),
- ograniczenia schematu: pusty tytuł/treść, za długi tytuł, data modyfikacji
  wcześniejsza niż utworzenia, klucz obcy wyników AI,
- dodawanie, odczyt, listę, edycję i usuwanie notatek,
- poprawne daty: `created_at` się nie zmienia, `updated_at` zmienia się tylko
  przy faktycznej zmianie (testy używają sterowanego zegara zamiast `sleep`),
- wyszukiwanie po tytule i treści, bez rozróżniania wielkości liter także dla
  polskich znaków, z dosłownym traktowaniem `%` i `_`,
- apostrofy, polskie znaki i próbę wstrzyknięcia SQL – zapisywane jako zwykły
  tekst,
- trwałość danych po „restarcie” (nowe obiekty, ten sam plik bazy),
- okno programu: dodawanie, otwieranie, edycję, wyszukiwanie, usuwanie,
  walidację, niezapisane zmiany (Tak/Nie/Anuluj) i zachowanie tekstu po błędzie
  zapisu.

Testy GUI używają prawdziwych widżetów w ukrytym oknie, a okna dialogowe są
zastąpione atrapami. Bez środowiska graficznego są pomijane.

## Model danych

Baza jest tworzona automatycznie przy pierwszym uruchomieniu. Wersja schematu
jest zapisana w `PRAGMA user_version`; brakujące migracje są wykonywane
w jednej transakcji.

**`notes`** – notatki użytkownika

| Kolumna | Typ | Uwagi |
|---------|-----|-------|
| `id` | INTEGER | klucz główny |
| `title` | TEXT | niepusty, najwyżej 200 znaków |
| `content` | TEXT | niepusta |
| `created_at` | TEXT | data utworzenia, ISO 8601 w UTC |
| `updated_at` | TEXT | data ostatniej zmiany, nie wcześniejsza niż `created_at` |

**`ai_results`** – wyniki wygenerowane przez model (wykorzystywane od etapu 3)

| Kolumna | Typ | Uwagi |
|---------|-----|-------|
| `id` | INTEGER | klucz główny |
| `note_id` | INTEGER | klucz obcy do `notes`, `ON DELETE CASCADE` |
| `kind` | TEXT | `summary`, `tags` albo `key_points` |
| `content` | TEXT | treść wyniku |
| `model` | TEXT | nazwa modelu, który wygenerował wynik |
| `generated_at` | TEXT | data wygenerowania |

Wyniki AI są w osobnej tabeli, więc nigdy nie nadpisują treści notatki.
Dla jednej notatki przechowywany jest jeden wynik danego rodzaju
(`UNIQUE(note_id, kind)`).

## Architektura

```
main.py          – uruchomienie programu
notatnik/
  gui.py         – NotesApp: okno, lista, formularz (bez SQL)
  database.py    – połączenia, transakcje, schemat i migracje
  repository.py  – NoteRepository: cały SQL notatek (CRUD + wyszukiwanie)
  models.py      – dataclass Note i walidacja danych
  errors.py      – wyjątki aplikacji (ValidationError, NoteNotFoundError, …)
tests/           – testy unittest na tymczasowej bazie
demo_crud.py     – skrypt demonstracyjny etapu 1
```

Najważniejsze decyzje:

- **Zapytania parametryzowane** – dane użytkownika zawsze trafiają do SQL jako
  parametry `?`. Jedyny wyjątek to `PRAGMA user_version`, który nie przyjmuje
  parametrów – wstawiana jest tam stała liczba z kodu, nie dane użytkownika.
- **Transakcje** – każda zmiana danych odbywa się w `BEGIN IMMEDIATE … COMMIT`,
  a po wyjątku wykonywany jest `ROLLBACK`.
- **Bezpieczne zamykanie połączeń** – każda operacja otwiera własne połączenie
  i zamyka je w bloku `finally`, również po błędzie.
- **Walidacja w dwóch warstwach** – czytelne komunikaty z `validate_note()`
  oraz ograniczenia `CHECK` w bazie jako ostatnia linia obrony.
- **Wyszukiwanie** – własna funkcja SQL `py_casefold` (Unicode), bo wbudowane
  `LIKE`/`lower()` w SQLite ignorują wielkość liter tylko dla ASCII.
- **Jeden rodzaj błędów dla GUI** – błędy `sqlite3` i systemu plików są
  zamieniane na `StorageError`, więc okno obsługuje tylko `NotatnikError`.
- **Niezapisane zmiany** – okno pamięta formularz z chwili otwarcia lub zapisu
  i porównuje go z bieżącym.
- **Logi bez treści notatek** – w logach zapisywane są tylko identyfikatory.

## Prywatność

Aplikacja działa w całości lokalnie: baza to plik na dysku użytkownika
(`data/`, wykluczony z repozytorium), a w kolejnych etapach model językowy
będzie wywoływany wyłącznie przez lokalny serwer Ollama.

## Źródła, biblioteki i narzędzia

- Python `sqlite3` – <https://docs.python.org/3/library/sqlite3.html>
- SQLite: `PRAGMA user_version`, ograniczenia `CHECK`, klucze obce –
  <https://www.sqlite.org/docs.html>
- Python `tkinter` – <https://docs.python.org/3/library/tkinter.html>
- Instrukcja projektowa „Projekt 3. Inteligentny notatnik lokalny” (kod
  inspiracyjny `NoteRepository`).
- Narzędzia AI: przy tworzeniu kodu i dokumentacji korzystano z asystenta
  Claude Code (Anthropic); kod został przejrzany i jest rozumiany przez autora.

## Historia zmian

- **Etap 1 (Lab. 10)** – model danych, automatyczna inicjalizacja i migracje
  SQLite, repozytorium CRUD z wyszukiwaniem, testy, skrypt demonstracyjny.
- **Etap 2 (Lab. 11)** – okno Tkinter z pełnym CRUD, wyszukiwaniem, walidacją
  i ochroną niezapisanych zmian, testy GUI, błędy bazy jako `StorageError`.

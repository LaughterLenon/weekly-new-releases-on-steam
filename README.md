# Weekly New Releases on Steam

Agent dla Claude Code, który raz w tygodniu proponuje 30 gier wydanych na Steam w ostatnim tygodniu, dobranych do Twojej biblioteki i listy życzeń. Przy każdej grze podaje, do którego z Twoich tytułów jest podobna.

Pomija:

- gry z deklaracją użycia AI na stronie sklepu,
- gry we wczesnym dostępie,
- gry, które już masz (o ile widać to w lokalnych plikach Steam) lub które wcześniej polecił.

Nie potrzebuje klucza API ani logowania do Steam.

## Wymagania

- Python 3.9 lub nowszy (bez dodatkowych pakietów)
- aplikacja Steam z zalogowanym kontem na tym samym komputerze
- publiczna lista życzeń na Steam (bez niej agent korzysta tylko z biblioteki i może polecić grę, którą masz, ale jej nie uruchamiałeś)
- aplikacja Claude z Claude Code i zaplanowanymi zadaniami

Skrypt był sprawdzany na Windows 11. Ścieżki dla Linuksa i macOS są dodane, ale nieprzetestowane.

## Instalacja

1. Sklonuj repozytorium w stałe miejsce:

   ```
   git clone https://github.com/LaughterLenon/weekly-new-releases-on-steam.git
   ```

2. Sprawdź, czy skrypt działa (trwa 1-2 minuty):

   ```
   python steam_nowosci.py
   ```

   Na Windows zamiast `python` może być potrzebne `py`.

3. W aplikacji Claude otwórz ten folder i napisz:

   > Utwórz zaplanowane zadanie na każdą niedzielę o 10:00. Jako instrukcji użyj treści pliku zadanie.md, wstawiając za {FOLDER} pełną ścieżkę tego folderu, a za {PYTHON} polecenie Pythona, które działa na tym komputerze.

Zadanie rusza, gdy aplikacja Claude jest otwarta, a komputer włączony. Każde uruchomienie zużywa limit Twojego konta Claude.

## Ustawienia

Folder Steam i konto są wykrywane automatycznie. Jeśli to nie zadziała albo na komputerze jest kilka kont Steam, skopiuj `config.example.json` jako `config.json` i zmień:

| Pole | Znaczenie |
|---|---|
| `steam_path` | folder, w którym jest zainstalowany Steam |
| `account_id` | numer folderu z `Steam/userdata` albo SteamID64; `0` oznacza automatyczny wybór, gdy konto jest jedno |
| `country` | dwuliterowy kod kraju, dla którego pobierane są ceny, np. `PL` albo `GB` |

Opcje skryptu:

| Polecenie | Działanie |
|---|---|
| `--days 14` | nowości dokładnie z 14 dni |
| `--keep 100` | 100 kandydatów zamiast 75 |
| `--mark 123,456` | zapisuje gry z `kandydaci.json` jako polecone, żeby nie wróciły |
| `--unmark-last` | cofa zapis z bieżącego przebiegu |
| `--unmark-last 2027-01-03` | cofa zapis z podanego dnia, np. gdy zadanie zapisało gry, ale przerwało się przed pokazaniem listy |

Bez `--days` skrypt sprawdza co najmniej 7 dni. Jeśli ostatni pełny przebieg był dawniej, sięga do niego (najwyżej 21 dni), żeby nie pominąć premier. Opcji `--days`, `--mark` i `--unmark-last` nie można łączyć.

Liczbę proponowanych gier i wygląd tabeli zmienisz w treści zadania.

## Jak to działa

1. Skrypt czyta czas gry z lokalnych plików Steam i pobiera publiczną listę życzeń.
2. Pobiera nowości ze sklepu i porównuje ich tagi z Twoim profilem.
3. Sprawdza strony najlepiej dopasowanych gier i odrzuca te z deklaracją AI.
4. Zapisuje kandydatów w `kandydaci.json`, a Claude wybiera z nich 30 i uzasadnia wybór.

## Prywatność

Skrypt łączy się tylko ze Steamem. Wysyła tam identyfikator konta (żeby pobrać listę życzeń) i numery gier. `kandydaci.json` zawiera Twój profil gracza i trafia do Claude podczas wyboru gier. Ten plik, historia poleceń i `config.json` są w `.gitignore`, więc nie trafią do repozytorium.

## Ograniczenia

- Deklaracje AI wypełniają sami twórcy, więc gra z niezgłoszonym AI może się prześlizgnąć.
- Odpadają też gry, które użyły AI tylko do grafik w sklepie lub tłumaczeń.
- Skrypt czyta strony sklepu, więc zmiana ich wyglądu może wymagać poprawki. Gdy nie da się wiarygodnie sprawdzić AI albo Steam blokuje zapytania, skrypt kończy się błędem zamiast podawać niepewną listę.
- Lokalne pliki Steam nie zawierają pełnej biblioteki. Gra kupiona na innym urządzeniu i jeszcze nieuruchomiona może trafić na listę.

Projekt nie jest powiązany z Valve.

## Licencja

[MIT](LICENSE): możesz używać, zmieniać i rozpowszechniać ten kod, zachowując informację o autorze.

# Obsługa pipeline'u

Retail Lakehouse przetwarza pliki CSV z zamówieniami, klientami i produktami.
Wyniki zapisuje w lokalnej hurtowni SQLite oraz raportach CSV. Wymaga Pythona
3.11 lub nowszego; nie wymaga dodatkowych bibliotek.

## Pierwsze uruchomienie

W katalogu projektu wykonaj:

```bash
python3 -m retail_etl.cli demo
```

Polecenie tworzy syntetyczne dane w `data/source`, przetwarza je i wyświetla
raporty. Wynik to 1 200 zamówień i sprzedaż o wartości 921 971,83 PLN.
Cztery błędne wiersze trafiają do kwarantanny, a dwie nadmiarowe wersje są pomijane.

## Przetwarzanie własnych plików

Przygotuj `orders.csv`, `customers.csv` i `products.csv` w jednym katalogu.
Zachowaj nagłówki oraz kolejność kolumn jak w wygenerowanych plikach przykładowych.

```bash
python3 -m retail_etl.cli run --source data/source --output output
```

Po zmianie plików używaj `run`. Polecenie `demo` ponownie generuje dane
przykładowe i nadpisuje pliki w katalogu źródłowym.

Nowe zamówienia są dodawane, a korekty aktualizują istniejące rekordy, jeśli
mają nowsze `updated_at`. Starsze i identyczne wersje są pomijane. Usunięcie
zamówienia z pliku źródłowego nie usuwa go z hurtowni.

## Wyniki

| Lokalizacja | Zawartość |
| --- | --- |
| `output/warehouse.db` | Hurtownia: fakty sprzedaży, wymiary i historia udanych uruchomień |
| `output/reports/monthly_sales.csv` | Sprzedaż miesięczna, liczba zamówień i średnia wartość zamówienia |
| `output/reports/category_sales.csv` | Sprzedaż i udział przychodu według kategorii produktów |
| `output/reports/customer_sales.csv` | Sprzedaż według klientów |
| `output/last_run.json` | Identyfikator oraz metryki ostatniego udanego uruchomienia |
| `output/silver/<run_id>/quarantine.csv` | Odrzucone wiersze z przyczynami i numerami linii źródłowych |
| `output/bronze/<source_hash>/` | Zachowane kopie plików źródłowych |

Raporty CSV można otworzyć w Excelu lub LibreOffice. Przy imporcie ustaw kodowanie
UTF-8 i przecinek jako separator kolumn. Instrukcja przygotowania modelu Power BI
znajduje się w [power-bi.md](power-bi.md).

Aby ponownie wyświetlić raporty w terminalu:

```bash
python3 -m retail_etl.cli report
```

## Rozwiązywanie problemów

- **`expected columns`** — sprawdź nagłówki i kolejność kolumn w pliku CSV.
- **`reference rows must be nonempty, complete and unique`** — sprawdź,
  czy klienci i produkty mają kompletne dane oraz unikalne identyfikatory.
- **`Conflicting versions` / `Conflicting warehouse version`** — zamówienie
  ma różne dane z tym samym znacznikiem czasu. Popraw wersję w źródle.
- **Brak zamówienia w raporcie** — sprawdź kwarantannę. Możliwe przyczyny
  to nieznany klient lub produkt, niepoprawna data, ilość, cena albo waluta.
- **Błąd podczas zapisu raportów** — sprawdź dostęp do katalogu wynikowego
  i uruchom `run` ponownie. Dane hurtowni mogły już zostać zatwierdzone.

Kwoty są przechowywane w groszach. Obsługiwana waluta to PLN, a pojedyncze
zamówienie dotyczy jednego produktu. Uruchamiaj jeden proces pipeline'u naraz.

# Zamknięcie konta i anonimizacja

Zarząd przyjmuje zgłoszenie na wspólnej skrzynce i weryfikuje tożsamość zgłaszającego. Opiekun odnotowuje uzgodnioną datę zamknięcia w prywatnym rejestrze spraw i wykonuje procedurę na właściwym koncie. Profil usuwa się najpóźniej w ciągu 30 dni od zamknięcia. Polecenie usuwa profil i zamyka konto w jednej transakcji. Po jej zakończeniu bieżące sesje tracą dostęp.

## Przegląd przed wykonaniem

Sprawdź tematy i całe wątki adnotacji powiązane z kontem, także odpowiedzi innych osób, nazwiska w treściach, cytaty, publiczne zgłoszenia i załączniki. Wskaż też inne tematy lub wątki, w których znalazły się dane osoby. W razie potrzeby usuń dane z publicznego zgłoszenia GitHub i potwierdź jego sprawdzenie w pliku. Zgłoszenie w trakcie publikacji najpierw trzeba uzgodnić z wynikiem w GitHubie. Współdzielone treści przeznaczone do zachowania wymagają ręcznego przeglądu kompletnego tekstu. Dane w innych profilach lub niezwiązanych materiałach wymagają sprawdzenia przez Opiekuna.

W pliku JSON wskaż wyłącznie wersje tekstów po anonimizacji. Tematy i wątki bez zatwierdzonego tekstu są usuwane. Przy zachowanych wątkach zapisują się tylko zatwierdzone odpowiedzi. Polecenie usuwa związane obrazy, załączniki, odnośniki do wycinków i możliwość ponownego eksportu przejrzanego wątku. Materiał wciąż identyfikujący uczestnika, także po połączeniu z kontekstem rozmowy, usuń z pliku zatwierdzonych treści. Wyjątki wymagające dalszego przechowywania rozpatrz przed wykonaniem i zapisz w prywatnym rejestrze spraw.

Przykład formatu na identyfikatorach fikcyjnych:

```json
{
  "topics": {
    "10": {"title": "Temat po przeglądzie", "description": "Opis po anonimizacji"},
    "11": null
  },
  "annotations": {
    "20": {"comment": "Pomysł do rozważenia", "replies": {"30": "Ponowna analiza"}},
    "21": null
  },
  "reviewed_public_issues": [123]
}
```

Numer GitHub potwierdza weryfikację istniejącego zgłoszenia przez Opiekuna. Polecenie nie zmienia GitHuba. Informacje pozostałe w starszych kopiach oraz procedurę ponawiania operacji po odtworzeniu obejmuje #83.

## Wykonanie na smoke

Polecenie administracyjne jest dostępne w środowisku testowym:

```sh
flask --app membership:create_app close-account 1 --reviewed-materials - --confirmed
```

Przekaż JSON przez standardowe wejście z prywatnego źródła. Nie zapisuj pliku przeglądu ani danych konta w repozytorium lub w logu poleceń. Wynik zawiera tylko liczniki i numery sprawdzonych zgłoszeń. Polecenie wykonane ponownie dla tego samego identyfikatora zwraca informację o wcześniejszym zamknięciu. Konto Opiekuna wymaga wcześniej przekazania roli. Wspólny anonimowy autor oraz techniczny wpis dawnego konta nie są widoczni w katalogu. Zarezerwowany dawny identyfikator uniemożliwia ożywienie starej sesji.

## Odtworzenie po zamknięciu konta

Odtwórz kopię PostgreSQL w osobnej bazie, bez ruchu użytkowników. Przed przełączeniem portalu Opiekun sprawdza zamknięcia kont, inne zmiany dostępu i usunięcia od daty kopii na podstawie prywatnego rejestru poza odtwarzaną bazą. Dla każdej sprawy zweryfikuj tożsamość odtworzonego rekordu i powtórz właściwą operację. Dla zamkniętych kont ponów zamknięcie i uzgodnioną anonimizację. Dla pozostałych kont odtwórz cofnięcia dostępu i zmiany ról. Powtórz także usunięcia i korekty danych, które nie wiązały się z zamknięciem konta. Przed wpuszczeniem ruchu sprawdź stan dostępu i skorygowanych danych. Jeśli rejestr jest niekompletny, pozostaw odtworzoną instancję odłączoną do czasu uzgodnienia dostępu.

Wygaś wszystkie odtworzone, jeszcze ważne i niewykorzystane zaproszenia. W odizolowanej bazie ustaw `expires_at` na bieżący czas dla rekordów, które spełniają `used_by IS NULL AND expires_at > bieżący czas`, a następnie uruchom zwykłe czyszczenie historii w tym środowisku. Przed udostępnieniem odtworzonej instancji użyj nowego klucza sesji. Nowe zaproszenia wystawiaj dopiero po uzgodnieniu dostępu.

Próba na fikcyjnych danych potwierdziła, że starszy zrzut przywraca członkowi dostęp i ważność zaproszenia. Po dwukrotnym wykonaniu procedury zamknięcia dostęp ze starej sesji został odrzucony. Po wygaszeniu stare zaproszenie zwróciło HTTP 410, a nowo wystawione zwróciło HTTP 303 do logowania. Zrzut i odtworzenie wykonano narzędziami `pg_dump -Fc` oraz `pg_restore --exit-on-error` na PostgreSQL 18.

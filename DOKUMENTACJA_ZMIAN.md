# AuthTrace: dokumentacja zmian

Stan na 28.12.2026. Trzy części: (A) naprawa parowania klawiszy, (B) nowy model, (C) `verify.py`.

## 1. Lista zmienionych plików

| Część | Plik | Rodzaj zmiany | W gicie |
|---|---|---|---|
| A | `authtrace/features.py` | zmieniony | commit `76dcab1` |
| A | `authtrace/config.py` | dodana 1 stała | commit `76dcab1` |
| A | `authtrace/backends.py` | dodane 2 linie | commit `76dcab1` |
| A | `authtrace/session.py` | zmieniony | commit `76dcab1` |
| A | `tests/test_pairing.py` | nowy | commit `76dcab1` |
| B | `train.py` | napisany od nowa | niezacommitowany |
| B | `authtrace/model.py` | nowy | niezacommitowany |
| B | `tests/test_model.py` | nowy | niezacommitowany |
| C | `verify.py` | nowy | niezacommitowany |
| C | `tests/test_verify.py` | nowy | niezacommitowany |
| C | `authtrace/model.py`, `train.py` | małe dodatki | niezacommitowany |

W `git status` widać też zmienione `models/mateusz/*.pkl`. To wynik uruchomienia treningu, nie zmiana w kodzie.

Nie zmieniły się: `collector.py`, `main.py`, `typeracer/`, `authtrace/profiles.py` i pliki w `data/` (przeliczenie `--reextract` było uruchomione osobno).

---

## A. Parowanie i autopowtarzanie

### Problem
Czas trzymania to `release - press`. Stary kod łączył n-te `press` danego klawisza z n-tym `release`. Gdy liczby się nie zgadzały, wszystkie następne pary tego klawisza były przesunięte.

```
zdarzenia:  press(0,0)  press(0,5)  release(0,6)  press(1,0)  release(1,1)
stary kod:  0,0 -> 0,6              0,5 -> 1,1    1,0 -> następny release
```

Przyczyny: autopowtarzanie (kilka `press`, jeden `release`), inna nazwa klawisza przy puszczeniu ("ł" / "l") oraz puszczenie w trakcie pauzy.

### Zmiany
- **`features.py`:** usunięte `_dwell_per_press` i `_release_after_lookup`. Nowa funkcja `pair_events()` łączy `release` z aktualnie wciśniętym klawiszem. Brak `release` psuje tylko to jedno naciśnięcie.
- **`features.py`:** powtórny `press` jest pomijany, gdy klawisz jest nadal wciśnięty, nie było innego `press` i minęło najwyżej 1,1 s.
- **`config.py`:** `REPEAT_GAP_MAX = 1.1`.
- **`backends.py`:** pynput nie przekazuje autopowtórzeń (poza Linuksem). Na X11 kod klawisza zależy od Shift/AltGr, więc filtr gubiłby naciśnięcia; tam powtórzenia odsiewa `pair_events()`.
- **`session.py`:** w pauzie zapisywane jest puszczenie klawisza, którego `press` już zapisano.
- **`test_pairing.py`:** 5 testów (4 na parowanie, 1 na przypadek X11).

**Linux:** nagrywaj przez `python3 main.py --backend evdev`. Z pynput na X11 brakuje czasu trzymania, gdy Shift lub AltGr puścisz przed literą.

### Efekt
Naciśnięcia bez poprawnego czasu trzymania (poniżej 2 s), na danych z 25.12:

| Profil | Przed | Po |
|---|---|---|
| maks | 19,7% | 1,3% |
| mateusz | 11,4% | 1,7% |
| malgorzata | 34,4% | 4,9% |

---

## B. Nowy model

### Dlaczego
- Dawny wynik "sesji rozpoznanych jako TY" (np. 13/23) był liczony na danych treningowych. 10 sesji leżało na samej granicy One-Class SVM i o znaku decydował szum obliczeń: inna kolejność tych samych danych dawała 12-17.
- Na sesjach niewidzianych przez model przyjmował on 7/23 (tak samo przed i po naprawie parowania).
- Wagi 3.0 / 2.0 w starym `train.py` nie działały, bo `StandardScaler` je usuwał.

### `authtrace/model.py` (nowy)

| Funkcja | Co robi |
|---|---|
| `session_timings` | z surowych zdarzeń wyciąga czasy dla klawiszy i par |
| `build_profile` | liczy dla każdej cechy wartość typową i rozrzut |
| `score` | mówi, jak daleko sesja jest od profilu |
| `leave_one_out` | ocenia każdą własną sesję profilem zbudowanym bez niej |
| `train` | buduje profil i wyznacza próg |
| `accepts` | `score <= próg` |

**Cechy** (mediany w sesji):
- `dwell`: czas trzymania, 25 najczęstszych klawiszy,
- `kk`: od wciśnięcia do wciśnięcia, 40 najczęstszych par,
- `rk`: od puszczenia do wciśnięcia, te same pary (ujemny = klawisze się nakładają).

Razem do 105 cech.

**Score:**
1. Dla każdej cechy: `odchylenie = |sesja - typowa| / rozrzut`.
   Typowa to mediana z sesji, rozrzut to średnie odchylenie od niej (minimum 4 ms).
2. Odchylenie jest obcinane do 4, żeby jedna cecha nie zdominowała wyniku.
3. Score to średnia odchyleń. **Im mniej, tym lepiej.**

Przykład dla jednej cechy: zwykle trzymasz "a" 100 ms, rozrzut 8 ms. W sesji wyszło 116 ms, więc odchylenie = 16 / 8 = 2.

**Próg:** `1,15 x najgorszy score własnej sesji` (liczony przez `leave_one_out`). Sesje innych osób nie są do tego potrzebne.

| Parametr | Wartość | Znaczenie |
|---|---|---|
| `TOP_KEYS` / `TOP_PAIRS` | 25 / 40 | ile klawiszy i par |
| `MIN_SAMPLES` | 3 | mniej próbek w sesji = brak cechy |
| `DWELL_MAX` | 0,5 s | dłuższe trzymanie pomijane |
| `PAIR_MAX` | 1,0 s | dłuższa przerwa to pauza |
| `MIN_SPREAD` | 4 ms | dolna granica rozrzutu |
| `CLIP` | 4 | maksymalne odchylenie cechy |
| `MARGIN` | 1,15 | zapas progu |
| `MIN_SESSIONS` | 5 | minimum do treningu |

### `train.py` (od nowa)

| | Przed | Po |
|---|---|---|
| Dane wejściowe | `features_session_*.json` | `raw_session_*.json` |
| Cechy | 14 średnich z sesji | klawisze i pary |
| Model | One-Class SVM + `StandardScaler` | skalowana odległość Manhattan |
| Ocena właściciela | na danych treningowych | na sesjach niewidzianych przez profil |
| Inne osoby | brak | sprawdzane (bez katalogów `_old`) |
| Zapis | `model.pkl` + `scaler.pkl` | tylko `model.pkl` (nowy format) |

### `tests/test_model.py`
4 testy na sztucznych danych: właściciel przyjęty, inny rytm odrzucony, za mało sesji daje błąd, brak wspólnych cech daje odrzucenie. Wszystkie 23 testy projektu przechodzą.

---

## C. `verify.py`

Sprawdza, czy nagranie pasuje do profilu. Niczego nie uczy i nie zmienia.

```
python verify.py --user mateusz --file data/mateusz_test/raw_session_1.json
```

- `--user`: za kogo ktoś się podaje. `--file`: jego nagranie (można podać kilka lub użyć `*`).
- Wynik: score, próg, PRZYJĘTY lub ODRZUCONY.
- Ostrzega, gdy nagranie było w treningu albo ma mniej niż 300 naciśnięć.
- Kod wyjścia: 0 przyjęte, 1 odrzucone, 2 błąd.

Dodatki w innych plikach:
- `model.py`: identyfikator nagrania (`fingerprint`), lista sesji treningowych w profilu i `matched_features`.
- `train.py`: katalogi `*_test` nie są traktowane jako "inne osoby".
- `tests/test_verify.py`: 5 testów.

**Nagrania testowe** zapisuj pod profilem z końcówką `_test` (np. `mateusz_test`, `gosc_test`). Wtedy nie trafią do treningu właściciela.

## 2. Wyniki

| Profil | Własne przyjęte | Obce przyjęte |
|---|---|---|
| mateusz | 23/23 | 0/10 |
| maks | 5/5 | 0/28 |
| malgorzata | 5/5 | 0/28 |

Starsze nagrania (sprawdzone osobnym skryptem, `train.py` ich nie pokazuje):
- profil mateusz: przyjął 13/15 z `mateusz_old`,
- profil maks: przyjął **0/4** z `maks_old`,
- żaden profil nie przyjął nagrań innej osoby z katalogów `_old`.

## 3. Dlaczego wynik jest zawyżony

Wypróbowałem kilka zestawów cech, dwa modele i trzy reguły progu **na Waszych sesjach**, a potem wybrałem wariant, który na nich wypadł dobrze. Następnie podałem jego wynik na **tych samych sesjach**.

To jak uczeń, który dobiera sposób nauki, znając pytania z egzaminu: dobra ocena nie mówi, jak poradzi sobie z nowymi pytaniami.

- Pojedyncza sesja nie była częścią profilu, który ją oceniał.
- Ale o wyborze metody i reguły progu decydowały wyniki na wszystkich sesjach.
- Sesji jest mało: u maksa i małgorzaty jedna sesja to 20 punktów procentowych.

**Rozróżnianie osób było dobre już wcześniej.** Stare 14 cech też prawie zawsze dawało obcym gorszy wynik niż właścicielowi. Zysk widać głównie w decyzji (próg), a te dane nie dowodzą, że nowe cechy rozróżniają lepiej. Osoby piszą też na różnym sprzęcie, co może ułatwiać rozróżnienie.

**Jak uzyskać uczciwy wynik:** niczego nie zmieniać w parametrach, nagrać nowe sesje i ocenić je zapisanym profilem **przed** ponownym treningiem. Służy do tego `verify.py` (część C).

## 4. Jak używać

```
python train.py --user mateusz
python train.py --user maks
python train.py --user malgorzata
python -m unittest discover tests
```

Po zmianie `train.py` trzeba wytrenować wszystkie profile od nowa, bo stare `model.pkl` mają inny format.

**Cofnięcie części B:**
```
git checkout -- train.py models/
```
oraz usunięcie `authtrace/model.py`, `verify.py`, `tests/test_model.py` i `tests/test_verify.py`.

## 5. Co zostało do zrobienia
- Sprawdzanie na żywo w `verify.py` (teraz tylko zapisane nagrania).
- Więcej sesji od maksa i małgorzaty, w różne dni.
- `README.md` i `Modele.md` nadal opisują One-Class SVM.
- `scaler.pkl` nie są już używane.

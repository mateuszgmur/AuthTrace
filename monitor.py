"""
Monitor w trybie obserwacji: co 200 naciśnięć sprawdza, czy pisze właściciel.
Niczego nie blokuje.

    python monitor.py --user mateusz        # zatrzymanie: Ctrl+C
    python monitor.py --user mateusz --windows 100 150 200

Z --windows kilka długości okna ocenia to samo pisanie równolegle. Progi są
wtedy liczone przy starcie z nagrań data/<user>/, które były w treningu, a każda
długość ma własny plik logs/monitor_<user>_<długość>.csv.

Klawisze są trzymane tylko w pamięci (najwyżej jedno okno) i nigdy nie trafiają
na dysk. Do logs/monitor_<user>.csv zapisywane są same wyniki.
"""

import argparse
import csv
import json
import queue
import sys
from datetime import datetime
from pathlib import Path

from authtrace import model
from authtrace.backends import BackendError, create_backend
from authtrace.config import DATA_DIR, PROJECT_DIR
from verify import load_profile

LOG_DIR = PROJECT_DIR / "logs"
STRIKES = 3               # tyle odrzuconych okien z rzędu = alarm
IDLE_RESET = 300.0        # [s] po takiej przerwie zaczynamy liczyć od nowa
FIELDS = ["start", "czas", "okno", "nacisniec", "cechy", "score", "prog",
          "wynik", "odrzucone_z_rzedu", "alarm"]


class WindowMonitor:
    """Zbiera zdarzenia i ocenia kolejne okna. Nie zna ani plików, ani klawiatury."""

    def __init__(self, profile: dict, strikes: int = STRIKES, idle_reset: float = IDLE_RESET):
        if "window" not in profile:
            raise ValueError("Profil nie ma progu dla okien. Uruchom ponownie train.py.")
        self.profile = profile
        self.size = profile["window"]["size"]
        self.threshold = profile["window"]["threshold"]
        self.strikes = strikes
        self.idle_reset = idle_reset
        self.windows = 0
        self._last_t = None
        self._reset()

    def _reset(self):
        self._events = []
        self._presses = 0
        self.streak = 0

    def feed(self, event: dict):
        """Przyjmuje jedno zdarzenie; po zamknięciu okna zwraca jego wynik, inaczej None."""
        if self._last_t is not None and event["t"] - self._last_t > self.idle_reset:
            self._reset()
        self._last_t = event["t"]

        result = None
        if event["event"] == "press":
            if self._presses == self.size:      # to naciśnięcie otwiera następne okno
                result = self._evaluate()
                self._events, self._presses = [], 0
            self._presses += 1
        elif not self._events:
            return None                          # release sprzed początku okna
        self._events.append(event)
        return result

    def _evaluate(self) -> dict:
        session = model.session_timings(self._events)
        value = model.score(self.profile, session)
        accepted = value <= self.threshold
        self.streak = 0 if accepted else self.streak + 1
        self.windows += 1
        return {
            "okno": self.windows,
            "nacisniec": self._presses,
            "cechy": model.matched_features(self.profile, session),
            "score": value,
            "prog": self.threshold,
            "wynik": "przyjete" if accepted else "odrzucone",
            "odrzucone_z_rzedu": self.streak,
            "alarm": int(self.streak >= self.strikes),
        }


def append_log(path: Path, start: str, result: dict) -> None:
    """Dopisuje wiersz (średnik i przecinek dziesiętny — otwiera się w polskim Excelu)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    row = {"start": start, "czas": datetime.now().isoformat(sep=" ", timespec="seconds"), **result}
    for name in ("score", "prog"):
        row[name] = f"{row[name]:.2f}".replace(".", ",")
    with open(path, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
        if new:
            writer.writeheader()
        writer.writerow(row)


def trained_recordings(user: str, profile: dict, data_dir: Path = DATA_DIR) -> list:
    """Surowe nagrania użytkownika, z których zbudowano profil."""
    out = []
    for path in sorted((Path(data_dir) / user).glob("raw_session_*.json")):
        with open(path, encoding="utf-8") as f:
            events = json.load(f)
        if model.fingerprint(events) in profile.get("trained_on", ()):
            out.append(events)
    return out


def build_monitors(user: str, profile: dict, sizes: list = None,
                   data_dir: Path = DATA_DIR) -> list:
    """
    [(WindowMonitor, plik_logu)]. Bez `sizes` jeden monitor z progiem zapisanym
    w profilu; z `sizes` po jednym na długość, z progiem liczonym z nagrań.
    """
    if not sizes:
        return [(WindowMonitor(profile), LOG_DIR / f"monitor_{user}.csv")]
    recordings = trained_recordings(user, profile, data_dir)
    if len(recordings) < model.MIN_SESSIONS:
        raise ValueError(f"Brakuje nagrań z treningu w data/{user}/. "
                         f"Uruchom ponownie: python train.py --user {user}")
    out = []
    for size in sorted(set(sizes)):
        threshold = model.window_threshold(recordings, size) if size > 0 else None
        if threshold is None:
            raise ValueError(f"Nie da się wyznaczyć progu dla okna {size}.")
        window = {"size": size, "threshold": threshold}
        out.append((WindowMonitor({**profile, "window": window}),
                    LOG_DIR / f"monitor_{user}_{size}.csv"))
    return out


def main(argv: list = None) -> int:
    parser = argparse.ArgumentParser(description="AuthTrace — monitor (tryb obserwacji)")
    parser.add_argument("--user", required=True, help="Profil właściciela")
    parser.add_argument("--backend", default="auto", choices=["auto", "pynput", "evdev"])
    parser.add_argument("--device", action="append", help="Ścieżka /dev/input/eventX (evdev)")
    parser.add_argument("--windows", type=int, nargs="+",
                        help="Długości okien do równoległego sprawdzania, np. 100 150 200")
    args = parser.parse_args(argv)

    events = queue.Queue()      # wątek klawiatury tylko wrzuca, liczymy tutaj

    def callback(kind):
        return lambda key, t: events.put({"event": kind, "key": key, "t": t})

    try:
        monitors = build_monitors(args.user, load_profile(args.user), args.windows)
        backend = create_backend(args.backend, callback("press"), callback("release"), args.device)
        backend.start()
    except (ValueError, OSError, BackendError) as e:
        print(f"❌ {e}")
        return 2

    start = datetime.now().isoformat(sep=" ", timespec="seconds")
    print(f"👁️  Monitor: {args.user}")
    for monitor, log in monitors:
        print(f"   okno {monitor.size} | próg {monitor.threshold:.2f} | wyniki: {log}")
    print("   Zatrzymanie: Ctrl+C")
    try:
        while True:
            try:
                event = events.get(timeout=0.5)     # timeout, żeby działał Ctrl+C
            except queue.Empty:
                continue
            for monitor, log in monitors:
                result = monitor.feed(event)
                if result:
                    append_log(log, start, result)
                    note = "  ⚠️  ALARM: to może nie być właściciel" if result["alarm"] else ""
                    print(f"[{monitor.size}] okno {result['okno']}: score {result['score']:.2f} → "
                          f"{result['wynik']}{note}")
    except KeyboardInterrupt:
        print("\nZatrzymano.")
    finally:
        backend.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

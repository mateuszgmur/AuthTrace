"""
Sprawdza, czy nagranie pasuje do profilu. Niczego nie uczy i nie zmienia.

    python verify.py --user mateusz --file data/mateusz_test/raw_session_1.json
    python verify.py --user mateusz --file "data/gosc_test/raw_session_*.json"

--user to osoba, za którą ktoś się podaje, --file to jego nagranie.
Kod wyjścia: 0 = wszystkie przyjęte, 1 = coś odrzucone, 2 = błąd.
"""

import argparse
import glob
import json
import sys
from pathlib import Path

import joblib

from authtrace import model
from authtrace.config import MODELS_DIR
from authtrace.profiles import ProfileStore

MIN_KEYSTROKES = 300      # na krótszych nagraniach profil nie był sprawdzany


def load_profile(user: str, models_dir: Path = MODELS_DIR) -> dict:
    if not ProfileStore.is_valid_name(user):
        raise ValueError(f"Niepoprawna nazwa profilu: {user}")
    path = Path(models_dir) / user / "model.pkl"
    if not path.exists():
        raise ValueError(f"Brak profilu {path}. Uruchom: python train.py --user {user}")
    profile = joblib.load(path)
    if not isinstance(profile, dict) or "threshold" not in profile:
        raise ValueError(f"Profil w starym formacie. Uruchom: python train.py --user {user}")
    return profile


def find_files(patterns: list) -> list:
    """Rozwija gwiazdki (Windows sam tego nie robi)."""
    files = []
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if not matches:
            raise ValueError(f"Nie ma pliku: {pattern}")
        files += matches
    return files


def check(profile: dict, events: list) -> dict:
    session = model.session_timings(events)
    value = model.score(profile, session)
    return {
        "score": value,
        "accepted": value <= profile["threshold"],
        "keystrokes": sum(e["event"] == "press" for e in events),
        "features": model.matched_features(profile, session),
        "used_in_training": session["id"] in profile.get("trained_on", ()),
    }


def main(argv: list = None, models_dir: Path = MODELS_DIR) -> int:
    parser = argparse.ArgumentParser(description="AuthTrace — weryfikacja nagrania")
    parser.add_argument("--user", required=True, help="Profil, z którym porównać")
    parser.add_argument("--file", required=True, nargs="+", help="Plik(i) raw_session_N.json")
    args = parser.parse_args(argv)

    try:
        profile = load_profile(args.user, models_dir)
        results = []
        for path in find_files(args.file):
            with open(path, encoding="utf-8") as f:
                results.append((path, check(profile, json.load(f))))
    except (ValueError, KeyError, TypeError, OSError) as e:
        print(f"❌ {e}")
        return 2

    print(f"\n🔎 Profil: {args.user} | próg: {profile['threshold']:.2f} "
          f"(score <= próg = przyjęty)")
    if "trained_on" not in profile:
        print(f"⚠️  Uruchom raz train.py --user {args.user}, żeby wykrywać nagrania z treningu.")

    for path, r in results:
        verdict = "✅ PRZYJĘTY" if r["accepted"] else "⛔ ODRZUCONY"
        print(f"\n{path}")
        print(f"   naciśnięć: {r['keystrokes']} | porównanych cech: "
              f"{r['features']}/{len(profile['names'])}")
        print(f"   score: {r['score']:.2f}  →  {verdict}")
        if r["keystrokes"] < MIN_KEYSTROKES:
            print(f"   ⚠️  Poniżej {MIN_KEYSTROKES} naciśnięć — wynik niepewny.")
        if r["used_in_training"]:
            print("   ⚠️  To nagranie było w treningu — wynik nic nie mówi o skuteczności.")

    accepted = sum(r["accepted"] for _, r in results)
    if len(results) > 1:
        print(f"\nRazem przyjęte: {accepted}/{len(results)}")
    return 0 if accepted == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())

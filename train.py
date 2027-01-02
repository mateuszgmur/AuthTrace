"""
Uruchom: python train.py --user mateusz

Buduje profil z plików data/<user>/raw_session_N.json i zapisuje go w
models/<user>/model.pkl. Wynik dla właściciela liczony jest na sesjach, których
profil nie widział; obcy to pozostałe profile z data/ (bez katalogów *_old
i *_test — te drugie to nagrania do sprawdzania przez verify.py).
"""

import argparse
import json
import sys

import joblib

from authtrace import model
from authtrace.config import DATA_DIR, MODELS_DIR
from authtrace.profiles import ProfileStore


def load_recordings(user: str) -> list:
    """[(numer sesji, zdarzenia)] z plików raw — numerycznie posortowane."""
    paths = sorted((DATA_DIR / user).glob("raw_session_*.json"),
                   key=lambda p: int(p.stem.rsplit("_", 1)[1]))
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            out.append((int(path.stem.rsplit("_", 1)[1]), json.load(f)))
    return out


def load_sessions(user: str) -> list:
    """[(numer sesji, czasy)]"""
    return [(i, model.session_timings(events)) for i, events in load_recordings(user)]


def base_name(user: str) -> str:
    return user.removesuffix("_old")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True, help="Nazwa użytkownika")
    args = parser.parse_args()

    loaded = load_sessions(args.user)
    try:
        profile = model.train([s for _, s in loaded])
    except ValueError as e:
        print(f"❌ {e}")
        sys.exit(1)

    threshold = profile["threshold"]
    own = profile["own_scores"]
    print(f"\n🧠 Profil: {args.user} | sesji: {len(loaded)} | cech: {len(profile['names'])}")
    print(f"   Próg: {threshold:.2f}  (score <= próg = TY; im mniejszy score, tym lepiej)")
    ok = sum(s <= threshold for s in own)
    print(f"\n📈 Własne sesje (każda niewidziana przez profil): {ok}/{len(own)}")
    print(f"   score: {min(own):.2f} – {max(own):.2f}")

    print("\n🕵️  Inne osoby:")
    for other in ProfileStore().names():
        if other.endswith(("_old", "_test")) or base_name(other) == base_name(args.user):
            continue
        scores = [model.score(profile, s) for _, s in load_sessions(other)]
        if scores:
            wrong = sum(s <= threshold for s in scores)
            print(f"   {other:<12} wpuszczone {wrong}/{len(scores)} | najbliższy score {min(scores):.2f}")

    window = model.window_threshold([events for _, events in load_recordings(args.user)])
    if window is not None:
        profile["window"] = {"size": model.WINDOW, "threshold": window}
        print(f"\n🪟 Próg dla okna {model.WINDOW} naciśnięć (monitor.py): {window:.2f}")

    model_dir = MODELS_DIR / args.user
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(profile, model_dir / "model.pkl")
    print(f"\n✅ Profil zapisany w: {model_dir / 'model.pkl'}")


if __name__ == "__main__":
    main()

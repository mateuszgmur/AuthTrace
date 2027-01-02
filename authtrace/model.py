"""
Model użytkownika: czasy dla konkretnych klawiszy i par klawiszy + skalowana
odległość Manhattan.

Cechy (mediany z jednej sesji):
  dwell  – czas trzymania klawisza
  kk     – press -> press dla pary klawiszy
  rk     – release -> press dla pary klawiszy (ujemny = nakładanie)

Score to średnie odchylenie sesji od profilu, mierzone w jednostkach typowego
rozrzutu właściciela. Im MNIEJSZY, tym bardziej pasuje. Próg wynika tylko z
sesji właściciela: każda jest oceniana przez profil zbudowany bez niej.
"""

import hashlib
import json
from collections import Counter, defaultdict

import numpy as np

from authtrace.features import pair_events

TOP_KEYS = 25
TOP_PAIRS = 40
MIN_SAMPLES = 3          # mediana z mniejszej liczby próbek = brak cechy
DWELL_MAX = 0.5          # [s] dłużej = przytrzymanie, nie pisanie
PAIR_MAX = 1.0           # [s] dłuższa przerwa = pauza, nie para
MIN_SPREAD = 0.004       # [s] dolne ograniczenie rozrzutu cechy
CLIP = 4.0               # jedna cecha nie może zdominować wyniku
MARGIN = 1.15            # zapas progu nad najgorszą własną sesją
MIN_SESSIONS = 5
WINDOW = 200             # naciśnięć w jednym oknie (monitor.py)
WINDOW_QUANTILE = 95     # próg okna: tyle % własnych okien ma przechodzić


def fingerprint(events: list) -> str:
    """Identyfikator nagrania, żeby verify.py poznał sesję użytą w treningu."""
    data = json.dumps([[e["event"], e["key"], e["t"]] for e in events])
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def session_timings(events: list) -> dict:
    """{"dwell": {klawisz: [s]}, "kk": {para: [s]}, "rk": {para: [s]}}"""
    out = {kind: defaultdict(list) for kind in ("dwell", "kk", "rk")}
    strokes = pair_events(events)
    for s in strokes:
        if s["release"] is not None and 0 < s["release"] - s["t"] < DWELL_MAX:
            out["dwell"][s["key"].lower()].append(s["release"] - s["t"])
    for a, b in zip(strokes, strokes[1:]):
        gap = b["t"] - a["t"]
        if not 0 < gap < PAIR_MAX:
            continue
        pair = f"{a['key'].lower()}|{b['key'].lower()}"
        out["kk"][pair].append(gap)
        if a["release"] is not None:
            out["rk"][pair].append(b["t"] - a["release"])
    out["id"] = fingerprint(events)
    return out


def _most_common(sessions: list, kind: str, n: int) -> list:
    counts = Counter()
    for s in sessions:
        for name, values in s[kind].items():
            counts[name] += len(values)
    return [name for name, _ in counts.most_common(n)]


def _vector(session: dict, names: list) -> np.ndarray:
    out = []
    for kind, name in names:
        values = session[kind].get(name, [])
        out.append(np.median(values) if len(values) >= MIN_SAMPLES else np.nan)
    return np.array(out, float)


def build_profile(sessions: list) -> dict:
    """Profil z listy wyników session_timings() (jeszcze bez progu)."""
    keys = _most_common(sessions, "dwell", TOP_KEYS)
    pairs = _most_common(sessions, "kk", TOP_PAIRS)
    names = ([("dwell", k) for k in keys] + [("kk", p) for p in pairs]
             + [("rk", p) for p in pairs])
    matrix = np.array([_vector(s, names) for s in sessions])
    # cechy, które wystąpiły w mniej niż 2 sesjach, nie mają z czego dać rozrzutu
    keep = (~np.isnan(matrix)).sum(axis=0) >= 2
    matrix = matrix[:, keep]
    center = np.nanmedian(matrix, axis=0)
    spread = np.maximum(np.nanmean(np.abs(matrix - center), axis=0), MIN_SPREAD)
    return {"names": [n for n, k in zip(names, keep) if k],
            "center": center, "spread": spread}


def matched_features(profile: dict, session: dict) -> int:
    """Ile cech profilu da się porównać z tą sesją."""
    return int((~np.isnan(_vector(session, profile["names"]))).sum())


def score(profile: dict, session: dict) -> float:
    x = _vector(session, profile["names"])
    z = np.abs(x - profile["center"]) / profile["spread"]
    z = z[~np.isnan(z)]
    if not len(z):
        return float("inf")          # brak wspólnych cech: nie da się potwierdzić
    return float(np.minimum(z, CLIP).mean())


def leave_one_out(sessions: list) -> list:
    """Score każdej sesji liczony przez profil zbudowany z pozostałych."""
    return [score(build_profile(sessions[:i] + sessions[i + 1:]), s)
            for i, s in enumerate(sessions)]


def split_windows(events: list, size: int = WINDOW) -> list:
    """
    Tnie nagranie na pełne okna po `size` naciśnięć. Okno kończy się przed
    naciśnięciem, które otwiera następne (tak samo tnie monitor.py).
    """
    starts = [i for i, e in enumerate(events) if e["event"] == "press"]
    out = []
    for k in range(len(starts) // size):
        end = starts[(k + 1) * size] if (k + 1) * size < len(starts) else len(events)
        out.append(events[starts[k * size]:end])
    return out


def window_threshold(recordings: list, size: int = WINDOW):
    """
    Próg dla okien: każde okno jest oceniane profilem zbudowanym bez nagrania,
    z którego pochodzi. Zwraca None, gdy żadne nagranie nie ma pełnego okna.
    """
    sessions = [session_timings(events) for events in recordings]
    scores = []
    for i, events in enumerate(recordings):
        profile = build_profile(sessions[:i] + sessions[i + 1:])
        scores += [score(profile, session_timings(w)) for w in split_windows(events, size)]
    return float(np.percentile(scores, WINDOW_QUANTILE)) if scores else None


def train(sessions: list) -> dict:
    if len(sessions) < MIN_SESSIONS:
        raise ValueError(f"Potrzeba co najmniej {MIN_SESSIONS} sesji, jest {len(sessions)}.")
    profile = build_profile(sessions)
    own = leave_one_out(sessions)
    profile["threshold"] = MARGIN * max(own)
    profile["own_scores"] = own
    profile["trained_on"] = {s["id"] for s in sessions}
    return profile


def accepts(profile: dict, session: dict) -> bool:
    return score(profile, session) <= profile["threshold"]

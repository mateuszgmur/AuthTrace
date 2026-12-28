"""Parowanie press/release i autopowtarzanie:  python -m unittest discover tests"""

import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from authtrace.backends import PynputBackend
from authtrace.features import extract_features
from authtrace.profiles import ProfileStore
from authtrace.session import CollectorSession


def press(key, t):
    return {"event": "press", "key": key, "t": t}


def release(key, t):
    return {"event": "release", "key": key, "t": t}


def taps(key, start, n=5):
    """n zwykłych naciśnięć po 0,1 s, co 0,4 s."""
    events = []
    for i in range(n):
        events += [press(key, start + i * 0.4), release(key, start + i * 0.4 + 0.1)]
    return events


class TestPairing(unittest.TestCase):
    def assert_dwell(self, f, count, low, high):
        d = f["dwell_time"]
        self.assertEqual(d["count"] + d["outliers_removed"], count)
        self.assertAlmostEqual(d["min"], low)
        self.assertAlmostEqual(d["max"], high)

    def test_autorepeat_does_not_shift_later_pairs(self):
        events = [press("'a'", 0.0), press("'a'", 0.5), press("'a'", 0.53),
                  release("'a'", 0.6)] + taps("'a'", 1.0)
        f = extract_features(events)
        self.assertEqual(f["meta"]["total_keystrokes"], 6)
        self.assert_dwell(f, 6, 0.1, 0.6)

    def test_lost_release_affects_only_one_press(self):
        events = [press("'ł'", 0.0), release("'l'", 0.1),
                  press("'a'", 0.2), release("'a'", 0.3)] + taps("'ł'", 1.0)
        f = extract_features(events)
        self.assertEqual(f["meta"]["total_keystrokes"], 7)
        self.assert_dwell(f, 6, 0.1, 0.1)

    @mock.patch("platform.system", return_value="Windows")
    def test_pynput_ignores_autorepeat(self, _):
        seen = []
        backend = PynputBackend(lambda k, t: seen.append("press"),
                                lambda k, t: seen.append("release"))
        key = SimpleNamespace(vk=65)
        for _ in range(4):
            backend._press(key)
        backend._release(key)
        backend._press(key)
        backend._release(key)
        self.assertEqual(seen, ["press", "release"] * 2)

    @mock.patch("platform.system", return_value="Linux")
    def test_x11_changed_vk_does_not_block_key(self, _):
        seen = []
        backend = PynputBackend(lambda k, t: seen.append("press"),
                                lambda k, t: seen.append("release"))
        for _ in range(3):
            backend._press(SimpleNamespace(vk=65))     # "A"
            backend._release(SimpleNamespace(vk=97))   # Shift puszczony wcześniej: "a"
        self.assertEqual(seen.count("press"), 3)

    def test_release_during_pause_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = SimpleNamespace(start=lambda: None, stop=lambda: None)
            s = CollectorSession("test", backend=lambda p, r: backend,
                                 store=ProfileStore(tmp, tmp))
            s._press("'a'", 0.0)
            s.pause()
            s._press("'x'", 0.05)       # nowy klawisz w pauzie: pomijany
            s._release("'x'", 0.08)
            s._release("'a'", 0.1)      # domknięcie zapisanego: zapisywane
            self.assertEqual([(e["event"], e["key"]) for e in s._events],
                             [("press", "'a'"), ("release", "'a'")])


if __name__ == "__main__":
    unittest.main()

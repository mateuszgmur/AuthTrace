"""Model użytkownika:  python -m unittest discover tests"""

import random
import unittest

from authtrace import model


def session(dwell, gap, seed, n=300):
    rng = random.Random(seed)
    events, t = [], 0.0
    for i in range(n):
        key = repr("alamakota"[i % 9])
        events.append({"event": "press", "key": key, "t": t})
        events.append({"event": "release", "key": key, "t": t + dwell + rng.gauss(0, 0.005)})
        t += gap + rng.gauss(0, 0.008)
    events.sort(key=lambda e: e["t"])
    return model.session_timings(events)


class TestModel(unittest.TestCase):
    def setUp(self):
        self.profile = model.train([session(0.10, 0.20, i) for i in range(8)])

    def test_owner_accepted(self):
        self.assertTrue(model.accepts(self.profile, session(0.10, 0.20, 100)))

    def test_other_rhythm_rejected(self):
        self.assertFalse(model.accepts(self.profile, session(0.14, 0.20, 100)))

    def test_too_few_sessions(self):
        with self.assertRaises(ValueError):
            model.train([session(0.10, 0.20, i) for i in range(3)])

    def test_nothing_in_common_is_rejected(self):
        empty = model.session_timings([])
        self.assertFalse(model.accepts(self.profile, empty))


if __name__ == "__main__":
    unittest.main()

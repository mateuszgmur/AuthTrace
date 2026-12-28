"""verify.py:  python -m unittest discover tests"""

import contextlib
import io
import json
import random
import tempfile
import unittest
from pathlib import Path

import joblib

import verify
from authtrace import model


def events(dwell, seed, n=400):
    rng = random.Random(seed)
    out, t = [], 0.0
    for i in range(n):
        key = repr("alamakota"[i % 9])
        out.append({"event": "press", "key": key, "t": t})
        out.append({"event": "release", "key": key, "t": t + dwell + rng.gauss(0, 0.005)})
        t += 0.2 + rng.gauss(0, 0.008)
    return sorted(out, key=lambda e: e["t"])


class TestVerify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        profile = model.train([model.session_timings(events(0.10, i)) for i in range(8)])
        (self.dir / "ala").mkdir()
        joblib.dump(profile, self.dir / "ala" / "model.pkl")

    def tearDown(self):
        self.tmp.cleanup()

    def run_verify(self, data, user="ala"):
        path = self.dir / "raw_session_1.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = verify.main(["--user", user, "--file", str(path)], models_dir=self.dir)
        return code, out.getvalue()

    def test_owner_accepted(self):
        code, out = self.run_verify(events(0.10, 100))
        self.assertEqual(code, 0)
        self.assertNotIn("było w treningu", out)

    def test_other_person_rejected(self):
        self.assertEqual(self.run_verify(events(0.14, 100))[0], 1)

    def test_warns_about_training_session(self):
        self.assertIn("było w treningu", self.run_verify(events(0.10, 0))[1])

    def test_warns_about_short_recording(self):
        self.assertIn("wynik niepewny", self.run_verify(events(0.10, 100, n=50))[1])

    def test_missing_profile(self):
        self.assertEqual(self.run_verify(events(0.10, 100), user="nikt")[0], 2)


if __name__ == "__main__":
    unittest.main()

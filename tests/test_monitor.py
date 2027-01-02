"""monitor.py:  python -m unittest discover tests"""

import json
import random
import tempfile
import unittest
from pathlib import Path

import monitor
from authtrace import model


def events(dwell, seed, n=1000, start=0.0):
    rng = random.Random(seed)
    out, t = [], start
    for i in range(n):
        key = repr("alamakota"[i % 9])
        out.append({"event": "press", "key": key, "t": t})
        out.append({"event": "release", "key": key, "t": t + dwell + rng.gauss(0, 0.005)})
        t += 0.2 + rng.gauss(0, 0.008)
    return sorted(out, key=lambda e: e["t"])


def run(mon, data):
    return [r for r in (mon.feed(e) for e in data) if r]


class TestMonitor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        recordings = [events(0.10, i) for i in range(8)]
        cls.profile = model.train([model.session_timings(r) for r in recordings])
        cls.profile["window"] = {"size": 200, "threshold": model.window_threshold(recordings)}

    def test_windows_are_cut_like_in_training(self):
        data = events(0.10, 50)
        mon = monitor.WindowMonitor(self.profile)
        live = [r["score"] for r in run(mon, data)]
        offline = [model.score(self.profile, model.session_timings(w))
                   for w in model.split_windows(data)]
        self.assertEqual(len(offline), 5)
        self.assertEqual(live, offline[:4])     # ostatnie okno czeka na następny klawisz

    def test_owner_raises_no_alarm(self):
        results = run(monitor.WindowMonitor(self.profile), events(0.10, 100))
        self.assertFalse(any(r["alarm"] for r in results))

    def test_alarm_after_three_rejected_windows(self):
        results = run(monitor.WindowMonitor(self.profile), events(0.14, 100))
        self.assertEqual([r["alarm"] for r in results], [0, 0, 1, 1])

    def test_long_idle_starts_over(self):
        mon = monitor.WindowMonitor(self.profile)
        run(mon, events(0.14, 100, n=450))                      # 2 okna odrzucone
        after = run(mon, events(0.14, 101, n=250, start=10_000))
        self.assertEqual([r["odrzucone_z_rzedu"] for r in after], [1])

    def test_profile_without_window_threshold(self):
        with self.assertRaises(ValueError):
            monitor.WindowMonitor({"names": []})

    def test_several_windows_side_by_side(self):
        recordings = [events(0.10, i) for i in range(8)]
        profile = model.train([model.session_timings(r) for r in recordings])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ala").mkdir()
            # dziewiąte nagranie nie było w treningu, więc nie wpływa na progi
            for i, rec in enumerate(recordings + [events(0.20, 99)], 1):
                (Path(tmp) / "ala" / f"raw_session_{i}.json").write_text(json.dumps(rec))
            monitors = monitor.build_monitors("ala", profile, [200, 100, 200], data_dir=tmp)
        self.assertEqual([m.size for m, _ in monitors], [100, 200])
        self.assertEqual([p.name for _, p in monitors],
                         ["monitor_ala_100.csv", "monitor_ala_200.csv"])
        for mon, _ in monitors:
            self.assertEqual(mon.threshold, model.window_threshold(recordings, mon.size))
        data = events(0.10, 100)
        self.assertEqual([len(run(mon, data)) for mon, _ in monitors], [9, 4])

    def test_window_longer_than_recordings(self):
        recordings = [events(0.10, i) for i in range(8)]
        profile = model.train([model.session_timings(r) for r in recordings])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ala").mkdir()
            for i, rec in enumerate(recordings, 1):
                (Path(tmp) / "ala" / f"raw_session_{i}.json").write_text(json.dumps(rec))
            with self.assertRaises(ValueError):
                monitor.build_monitors("ala", profile, [5000], data_dir=tmp)

    def test_log_holds_only_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "m.csv"
            for r in run(monitor.WindowMonitor(self.profile), events(0.10, 100)):
                monitor.append_log(path, "start", r)
            lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], ";".join(monitor.FIELDS))
        self.assertEqual(len(lines), 5)
        self.assertNotIn("'a'", "".join(lines))


if __name__ == "__main__":
    unittest.main()

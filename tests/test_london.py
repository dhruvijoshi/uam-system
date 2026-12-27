"""
Tests for real-world distances, the clock and the London world file.

Run from the project root: python -m unittest discover -s tests
"""
import contextlib
import io
import unittest

from main import build_sim
from models import Vertiport
from simulation import clock

LONDON = "./data/cities/london.json"


class LondonTest(unittest.TestCase):
    def test_distance_is_in_km(self):
        heathrow = Vertiport("a", "Heathrow", 51.4700, -0.4543)
        city = Vertiport("b", "City Airport", 51.5053, 0.0553)
        self.assertAlmostEqual(heathrow.distance_to(city), 35.5, delta=0.5)

    def test_clock_starts_at_seven_and_wraps_at_midnight(self):
        self.assertEqual([clock(0), clock(69), clock(17 * 60)], ["07:00", "08:09", "00:00"])

    def test_london_runs_to_completion(self):
        sim = build_sim(LONDON)
        with contextlib.redirect_stdout(io.StringIO()):
            sim.run()
        self.assertEqual({s.status for s in sim.sectors.values()} - {"arrived", "rejected"}, set())
        self.assertTrue(any(s.status == "arrived" for s in sim.sectors.values()))


if __name__ == "__main__":
    unittest.main()

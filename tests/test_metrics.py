"""
Checks for the run summary in metrics.py: wait times and charge sessions.

Run from the project root:  .venv/bin/python -m unittest discover -s tests -t .
"""
import json
import unittest

from metrics import percentile, summarize
from simulation import Simulation
from tests.test_dispatch import at_a, make_sim, run

NO_WAITS = {"mean": None, "p95": None, "max": None, "worst_sector": None}


class PercentileTest(unittest.TestCase):
    def test_nearest_rank(self):
        ten = list(range(1, 11))
        self.assertEqual(percentile(ten, 95), 10)
        self.assertEqual(percentile(ten, 50), 5)
        self.assertEqual(percentile([7], 95), 7)

    def test_whole_ranks_are_exact(self):
        # 95% of 20 values is exactly the 19th, not the 20th
        self.assertEqual(percentile(list(range(1, 21)), 95), 19)

    def test_no_values(self):
        self.assertIsNone(percentile([], 95))


class WaitTimeTest(unittest.TestCase):
    def test_unobstructed_ride_waits_only_for_boarding_and_departure(self):
        sim = make_sim([at_a("a1", 100)])
        run(sim)
        summary = summarize(sim)
        self.assertEqual(
            summary["passenger_wait"],
            {"mean": 2, "p95": 2, "max": 2, "worst_sector": "r1"},
        )

    def test_ride_waiting_for_charging_aircraft_counts_the_wait(self):
        # Charging at 5% a tick, 20% holds 45% (enough for the ride) at tick 5
        sim = make_sim([at_a("busy", 20, "charging")])
        run(sim)
        summary = summarize(sim)
        self.assertEqual(summary["passenger_wait"]["max"], 7)  # 5 until assigned, + board + depart
        self.assertEqual(summary["passenger_wait"]["worst_sector"], "r1")

    def test_rejected_rides_have_no_wait_and_are_counted_separately(self):
        sim = make_sim([])
        run(sim)
        summary = summarize(sim)
        self.assertEqual((summary["rides_served"], summary["rides_rejected"]), (0, 1))
        self.assertEqual(summary["passenger_wait"], NO_WAITS)

    def test_empty_world(self):
        summary = summarize(Simulation())
        self.assertEqual(summary["passenger_wait"], NO_WAITS)
        self.assertEqual(summary["charge_sessions"], {})


class ChargeSessionTest(unittest.TestCase):
    def test_counts_per_aircraft_and_lists_unused_ones(self):
        sim = make_sim([at_a("flown", 100), at_a("spare", 100)])
        run(sim)
        self.assertEqual(summarize(sim)["charge_sessions"], {"flown": 1, "spare": 0})

    def test_counts_charges_by_reason(self):
        sim = make_sim([at_a("x", 100)])  # lands at 80%, so it tops up after sitting idle
        run(sim)
        summary = summarize(sim)
        self.assertEqual(summary["charges_by_reason"], {"idle_timeout": 1})
        self.assertEqual(summary["charges_interrupted"], 0)

    def test_counts_charges_cut_short_by_a_ride(self):
        sim = make_sim([at_a("busy", 20, "charging")])  # unplugged at tick 5, lands at 25% and charges
        run(sim)
        summary = summarize(sim)
        self.assertEqual(summary["charges_interrupted"], 1)
        self.assertEqual(summary["charges_by_reason"], {"battery_threshold": 1})


class SummaryShapeTest(unittest.TestCase):
    def test_summary_is_json_serialisable(self):
        # It is written into the run log as the summary entry's meta
        sim = make_sim([at_a("a1", 100)])
        run(sim)
        json.dumps(summarize(sim))


if __name__ == "__main__":
    unittest.main()

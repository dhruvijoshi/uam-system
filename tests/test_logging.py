"""
Sanity checks for the structured event log.

Run from the project root:  .venv/bin/python -m unittest discover -s tests -t .
"""
import contextlib
import io
import json
import os
import tempfile
import unittest

from main import build_sim
from models import LogCategory

# Order in which an accepted ride's sector-tagged events must appear
SECTOR_LIFECYCLE = ["assigned", "boarded", "departed", "arrived", "disembarked"]


class LoggingSanityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim = build_sim()
        with contextlib.redirect_stdout(io.StringIO()):
            cls.sim.run()
        cls.entries = cls.sim.log_entries

    def test_log_is_populated(self):
        self.assertGreater(len(self.entries), 0)

    def test_all_categories_are_valid_enum_members(self):
        for e in self.entries:
            self.assertIsInstance(e.category, LogCategory)

    def test_ticks_never_go_backwards(self):
        ticks = [e.tick for e in self.entries]
        self.assertEqual(ticks, sorted(ticks))

    def test_every_sector_has_a_terminal_log(self):
        # Each ride request must end in exactly one rejected OR assigned entry
        for sid, sector in self.sim.sectors.items():
            outcomes = [e for e in self.sim.logs_by(sector=sid)
                        if e.category in (LogCategory.REJECTED, LogCategory.ASSIGNED)]
            self.assertEqual(len(outcomes), 1, f"{sid}: {len(outcomes)} outcome entries")
            expected = LogCategory.REJECTED if sector.status == "rejected" else LogCategory.ASSIGNED
            self.assertEqual(outcomes[0].category, expected, sid)

    def test_accepted_rides_follow_lifecycle_order(self):
        for sid, sector in self.sim.sectors.items():
            if sector.status == "rejected":
                continue
            cats = [e.category.value for e in self.sim.logs_by(sector=sid)]
            self.assertEqual(cats, SECTOR_LIFECYCLE, sid)

    def test_rejected_rides_log_nothing_else(self):
        for sid, sector in self.sim.sectors.items():
            if sector.status == "rejected":
                cats = [e.category for e in self.sim.logs_by(sector=sid)]
                self.assertEqual(cats, [LogCategory.REJECTED], sid)

    def test_counts_match_sector_state(self):
        rejected = sum(s.status == "rejected" for s in self.sim.sectors.values())
        arrived = sum(s.status == "arrived" for s in self.sim.sectors.values())
        self.assertEqual(len(self.sim.logs_by(category=LogCategory.REJECTED)), rejected)
        self.assertEqual(len(self.sim.logs_by(category=LogCategory.ARRIVED)), arrived)
        self.assertEqual(rejected + arrived, len(self.sim.sectors))

    def test_aircraft_events_carry_actor_and_departed_carries_meta(self):
        for e in self.entries:
            if e.category not in (LogCategory.REJECTED, LogCategory.INITIAL):
                self.assertIsNotNone(e.actor, e)
        for e in self.sim.logs_by(category=LogCategory.DEPARTED):
            self.assertTrue({"distance", "battery_required", "eta"} <= e.meta.keys(), e)

    def test_initial_state_comes_first_and_covers_every_entity(self):
        initial = self.sim.logs_by(category=LogCategory.INITIAL)
        self.assertEqual(self.entries[:len(initial)], initial)
        self.assertEqual({e.tick for e in initial}, {0})
        self.assertEqual([e.meta["vertiport"] for e in initial], list(self.sim.vertiports))
        self.assertEqual({a["id"] for e in initial for a in e.meta["aircrafts"]}, set(self.sim.aircrafts))
        self.assertEqual({p for e in initial for p in e.meta["passengers"]}, set(self.sim.passengers))

    def test_departed_names_the_route(self):
        for e in self.sim.logs_by(category=LogCategory.DEPARTED):
            sector = self.sim.sectors[e.sector]
            self.assertEqual((e.meta["origin"], e.meta["destination"]), (sector.origin.id, sector.destination.id))

    def test_every_charge_ends_full_or_cut_short(self):
        for a in self.sim.aircrafts:
            cats = [e.category for e in self.sim.logs_by(actor=a)]
            ended = cats.count(LogCategory.CHARGED) + cats.count(LogCategory.UNPLUGGED)
            self.assertEqual(cats.count(LogCategory.CHARGING), ended, a)

    def test_every_aircraft_that_flew_ends_the_run_idle_and_fully_charged(self):
        # Idle timers keep firing after the last ride, so nothing that flew is left part-charged
        for aid in {e.actor for e in self.sim.logs_by(category=LogCategory.DEPARTED)}:
            aircraft = self.sim.aircrafts[aid]
            self.assertEqual((aircraft.status, aircraft.battery), ("idle", 100), aid)

    def test_logs_by_filters(self):
        self.assertEqual(len(self.sim.logs_by()), len(self.entries))
        self.assertEqual(self.sim.logs_by(category="departed"),
                         self.sim.logs_by(category=LogCategory.DEPARTED))  # plain str works too
        self.assertEqual(self.sim.logs_by(actor="no-such-aircraft"), [])

    def test_invalid_category_fails_loudly(self):
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                self.sim.log("rejeted", "typo")
        # ...and a failed log must not leave a half-written entry behind
        self.assertNotIn("typo", [e.message for e in self.sim.log_entries])

    def test_save_logs_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.sim.save_logs(os.path.join(d, "run.jsonl"))
            with open(path, encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
        self.assertEqual(len(rows), len(self.entries))
        for row, e in zip(rows, self.entries):
            self.assertEqual(row["tick"], e.tick)
            self.assertEqual(row["category"], e.category.value)  # plain string on disk
            self.assertEqual(row["actor"], e.actor)
            self.assertEqual(row["meta"], e.meta)

    def test_no_aircraft_still_carries_a_passenger_after_run(self):
        for aid, aircraft in self.sim.aircrafts.items():
            self.assertIsNone(aircraft.passenger, aid)

    def test_aircraft_battery_loaded_from_world_file(self):
        # Regression: battery was once passed into the `status` slot
        fresh = build_sim()
        with open("./data/cities/re.json", encoding="utf-8") as f:
            expected = {a["id"]: int(a["battery"]) for a in json.load(f)["aircrafts"]}
        for aid, battery in expected.items():
            self.assertEqual(fresh.aircrafts[aid].battery, battery, aid)
            self.assertEqual(fresh.aircrafts[aid].status, "idle", aid)


if __name__ == "__main__":
    unittest.main()

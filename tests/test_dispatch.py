"""
Checks for battery-aware dispatch.

Run from the project root:  .venv/bin/python -m unittest discover -s tests -t .
"""
import contextlib
import io
import unittest

from dispatch import best_fit, highest_battery
from metrics import summarize
from models import Aircraft, FlightSector, Passenger, Vertiport
from simulation import Simulation


def make_sim(aircrafts, policy=best_fit, charging=None):
    # Two vertiports 40 km apart: the flight needs 20% battery, and with the 20%
    # reserve an aircraft needs more than 40% to take it.
    sim = Simulation(policy, charging)
    a, b = Vertiport("a", "A", 0, 0), Vertiport("b", "B", 0, 0.3597)
    sim.register_vertiport(a)
    sim.register_vertiport(b)
    for aircraft in aircrafts:
        sim.register_aircraft(aircraft)
    passenger = Passenger("p1", "Pax", "a")
    sim.register_passenger(passenger)
    sim.schedule_ride_request(FlightSector("r1", passenger, a, b, 0))
    return sim


def at_a(id, battery, status="idle"):
    # A charging aircraft is shown as plugged in since tick 0
    return Aircraft(id, "a", "a", status=status, battery=battery,
                    charge_updated=0 if status == "charging" else None)


def run(sim):
    with contextlib.redirect_stdout(io.StringIO()):
        sim.run()
    return sim.sectors["r1"]


class DispatchTest(unittest.TestCase):
    def test_idle_aircraft_is_chosen_over_charging(self):
        # The charging aircraft is too low to fly yet, so the ride goes to the idle one
        sector = run(make_sim([at_a("idle", 100), at_a("busy", 20, "charging")]))
        self.assertEqual(sector.aircraft.id, "idle")

    def test_low_battery_aircraft_is_skipped(self):
        sector = run(make_sim([at_a("low", 40), at_a("ok", 60)]))
        self.assertEqual(sector.aircraft.id, "ok")

    def test_best_fit_takes_lowest_sufficient_battery(self):
        sector = run(make_sim([at_a("full", 100), at_a("mid", 60)], best_fit))
        self.assertEqual(sector.aircraft.id, "mid")

    def test_highest_battery_policy_takes_fullest(self):
        sector = run(make_sim([at_a("full", 100), at_a("mid", 60)], highest_battery))
        self.assertEqual(sector.aircraft.id, "full")

    def test_rejected_for_low_battery(self):
        sector = run(make_sim([at_a("low", 40)]))
        self.assertEqual((sector.status, sector.reject_reason), ("rejected", "low_battery"))

    def test_rejected_when_no_aircraft(self):
        sector = run(make_sim([]))
        self.assertEqual((sector.status, sector.reject_reason), ("rejected", "no_aircraft"))

    def test_ride_waits_for_charging_aircraft_to_hold_enough_charge(self):
        # Charging at 5% a tick, 20% reaches 45% (over the 40% needed) at tick 5, long before full
        sim = make_sim([at_a("busy", 20, "charging")])
        sector = run(sim)
        self.assertEqual(sector.aircraft.id, "busy")
        self.assertEqual(sim.logs_by(sector="r1")[0].tick, 5)

    def test_summary_counts_rejections_by_reason(self):
        sim = make_sim([at_a("low", 40)])
        run(sim)
        summary = summarize(sim)
        self.assertEqual(summary["acceptance_rate"], 0)
        self.assertEqual(summary["rejections_by_reason"], {"low_battery": 1})

    def test_summary_of_empty_world(self):
        self.assertEqual(summarize(Simulation())["acceptance_rate"], 0)


if __name__ == "__main__":
    unittest.main()

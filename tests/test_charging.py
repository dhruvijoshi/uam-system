"""
Checks for the charging rule: charge when low or after sitting idle, and charge in a
way a ride can interrupt.

The test world (see make_sim in test_dispatch) is two vertiports 40 km apart. A ride
requested at tick 0 is assigned at 0, boards at 1, departs at 2, lands at 14,
disembarks at 15 and the aircraft parks at 16, having used 20% battery.

Run from the project root:  .venv/bin/python -m unittest discover -s tests -t .
"""
import unittest

from agent import AircraftAgent, Decision
from charging import ALWAYS_CHARGE, ChargingPolicy, settle
from events import FinishCharging
from models import FlightSector, LogCategory, Passenger, Vertiport
from tests.test_dispatch import at_a, make_sim, run


def charges(sim):
    # (tick, aircraft, reason) for every charge that started
    return [(e.tick, e.actor, e.meta["reason"]) for e in sim.logs_by(category=LogCategory.CHARGING)]


def ticks(sim, category):
    return [e.tick for e in sim.logs_by(category=category)]


class ChargingRuleTest(unittest.TestCase):
    def test_low_battery_aircraft_charges_as_soon_as_it_parks(self):
        sim = make_sim([at_a("x", 70)])  # lands at 50%, which is at the threshold
        run(sim)
        self.assertEqual(charges(sim), [(16, "x", "battery_threshold")])
        self.assertEqual(ticks(sim, LogCategory.CHARGED), [26])  # 50% -> 100% at 5% a tick

    def test_healthy_aircraft_sits_idle_then_tops_up(self):
        sim = make_sim([at_a("x", 100)])  # lands at 80%, above the threshold
        run(sim)
        self.assertEqual(charges(sim), [(46, "x", "idle_timeout")])  # parked at 16, plus 30
        self.assertEqual(ticks(sim, LogCategory.CHARGED), [50])

    def test_no_charge_between_back_to_back_rides(self):
        sim = make_sim([at_a("x", 100)])
        second = Passenger("p2", "Pax2", "b")
        sim.register_passenger(second)
        sim.schedule_ride_request(FlightSector("r2", second, sim.vertiports["b"], sim.vertiports["a"], 22))
        run(sim)
        # It parks at 16 with an idle timer for 46, but flies again at 22, so that timer is stale
        self.assertEqual(charges(sim), [(68, "x", "idle_timeout")])
        self.assertEqual(sim.sectors["r2"].aircraft.id, "x")
        departure = [e for e in sim.logs_by(category=LogCategory.DEPARTED) if e.sector == "r2"][0]
        self.assertEqual(departure.meta["battery"], 80)  # not recharged in between

    def test_always_charge_policy_restores_charging_after_every_ride(self):
        sim = make_sim([at_a("x", 100)], charging=ALWAYS_CHARGE)
        run(sim)
        self.assertEqual(charges(sim), [(16, "x", "battery_threshold")])

    def test_idle_period_is_configurable(self):
        sim = make_sim([at_a("x", 100)], charging=ChargingPolicy(idle_charge_after=10))
        run(sim)
        self.assertEqual(charges(sim), [(26, "x", "idle_timeout")])


class InterruptibleChargeTest(unittest.TestCase):
    def test_charging_aircraft_is_unplugged_once_it_holds_enough(self):
        sim = make_sim([at_a("busy", 20, "charging")])
        run(sim)
        (unplugged,) = sim.logs_by(category=LogCategory.UNPLUGGED)
        self.assertEqual((unplugged.tick, unplugged.meta), (5, {"battery": 45, "ride": "r1"}))
        departure = sim.logs_by(category=LogCategory.DEPARTED)[0]
        self.assertEqual(departure.meta["battery"], 45)

    def test_finishing_a_charge_that_was_cut_short_does_nothing(self):
        sim = make_sim([at_a("busy", 20, "charging")])
        busy = sim.aircrafts["busy"]
        sim.schedule(16, FinishCharging(busy))  # when the first charge would have been full: now flying
        sim.schedule(27, FinishCharging(busy))  # a newer charge started at 21 is only at 55% here
        run(sim)
        self.assertEqual(ticks(sim, LogCategory.CHARGED), [36])  # only the newer charge really finishes
        self.assertEqual(busy.battery, 100)

    def test_charge_that_completes_as_a_ride_arrives_does_not_make_it_wait(self):
        sim = make_sim([at_a("x", 100, "charging")])
        run(sim)
        self.assertEqual(sim.logs_by(sector="r1")[0].tick, 0)
        self.assertEqual(ticks(sim, LogCategory.CHARGED)[0], 0)  # counted as a full charge
        self.assertEqual(sim.logs_by(category=LogCategory.UNPLUGGED), [])


class AgentDecisionTest(unittest.TestCase):
    def decide(self, aircraft):
        a, b = Vertiport("a", "A", 0, 0), Vertiport("b", "B", 0, 0.3597)
        sector = FlightSector("r", Passenger("p", "P", "a"), a, b, 0, battery_required=20)
        agent = AircraftAgent(aircraft, sector)
        agent.observe()
        return agent.decide()

    def test_charging_aircraft_with_enough_battery_accepts(self):
        self.assertEqual(self.decide(at_a("x", 60, "charging")), (Decision.ACCEPT, None))

    def test_charging_aircraft_without_enough_battery_waits(self):
        self.assertEqual(self.decide(at_a("x", 30, "charging")), (Decision.WAIT, None))

    def test_idle_aircraft_without_enough_battery_is_rejected(self):
        self.assertEqual(self.decide(at_a("x", 30)), (Decision.REJECT, "low_battery"))

    def test_flying_aircraft_waits(self):
        self.assertEqual(self.decide(at_a("x", 100, "flying")), (Decision.WAIT, None))


class SettleTest(unittest.TestCase):
    def test_gains_five_a_tick_and_stops_at_full(self):
        x = at_a("x", 20, "charging")
        settle(x, 4)
        self.assertEqual(x.battery, 40)
        settle(x, 4)  # settling again at the same tick changes nothing
        self.assertEqual(x.battery, 40)
        settle(x, 100)
        self.assertEqual(x.battery, 100)

    def test_ignores_aircraft_that_are_not_charging(self):
        x = at_a("x", 20)
        settle(x, 10)
        self.assertEqual(x.battery, 20)


if __name__ == "__main__":
    unittest.main()

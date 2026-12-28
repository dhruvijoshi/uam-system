"""
Simulation events for the UAM ride lifecycle.

Each event's execute() method may schedule follow-on events, forming a chain:
  RequestRide → BoardPassenger → DepartAircraft → ArriveAircraft
              → DisembarkPassenger → ParkAircraft

At RequestRide the dispatcher offers the ride to the aircraft at the origin; on
reject the chain stops there, and while an aircraft is busy the request is retried.

An aircraft is not charged after every ride. ParkAircraft puts it on charge at once if
its battery is low (see charging.py); otherwise it sits idle and CheckIdle tops it up
after a spell without rides. A charge ends in FinishCharging, or earlier if RequestRide
unplugs the aircraft for a ride.
"""
import math
from dataclasses import dataclass
from models import Passenger, Aircraft, Vertiport, FlightSector, LogCategory
from agent import Decision
from charging import settle, ticks_to_full
from dispatch import select_aircraft

CRUISE_SPEED = 200  # km/h; 1 tick is 1 minute


def start_charge(sim, aircraft, reason):
    aircraft.status = "charging"
    aircraft.charge_updated = sim.now
    aircraft.idle_since = None
    ticks = ticks_to_full(aircraft.battery)

    sim.log(
        LogCategory.CHARGING,
        f"{aircraft.id} started charging at {aircraft.battery}% ({reason}), full in {ticks} min",
        actor=aircraft.id,
        meta={"reason": reason, "battery": aircraft.battery, "eta": ticks},
    )
    sim.schedule(sim.now + ticks, FinishCharging(aircraft))


def end_charge(sim, aircraft, ride=None):
    """Take an aircraft off charge, its battery already settled: full, or cut short because `ride` needs it."""
    aircraft.status = "idle"
    aircraft.charge_updated = None

    if aircraft.battery >= 100:
        sim.log(LogCategory.CHARGED, f"{aircraft.id} charged to 100%, status idle", actor=aircraft.id)
    else:
        sim.log(
            LogCategory.UNPLUGGED,
            f"{aircraft.id} unplugged at {aircraft.battery}% to fly {ride}",
            actor=aircraft.id, meta={"battery": aircraft.battery, "ride": ride},
        )


@dataclass
class RequestRide:
    passenger: Passenger
    origin: Vertiport
    destination: Vertiport
    sector: FlightSector
    status: str = "pending"

    def execute(self, sim):

        distance = self.origin.distance_to(self.destination)
        self.sector.distance = distance
        self.sector.battery_required = math.ceil(distance) / 2
        self.sector.estimated_time_of_arrival = max(1, round(distance * 60 / CRUISE_SPEED))

        # A charging aircraft's battery only moves when asked, so bring the ones here up to date
        for candidate in self.origin.aircrafts:
            settle(candidate, sim.now)

        decision, aircraft, reason = select_aircraft(self.origin, self.sector, sim.dispatch_policy)

        if decision == Decision.WAIT:
            # An aircraft here is still flying or charging; ask again next tick
            sim.schedule(sim.now + 1, self)
            return

        if aircraft is None:
            self.sector.status = "rejected"
            self.sector.reject_reason = reason
            sim.log(
                LogCategory.REJECTED,
                f"Ride requested ({self.sector.id}) by {self.passenger.name} ({self.passenger.id}) from {self.origin.name} to {self.destination.name} was cancelled ({reason}).",
                sector=self.sector.id, passenger=self.passenger.id,
                meta={"origin": self.origin.id, "destination": self.destination.id, "reason": reason},
            )
            return

        if aircraft.status == "charging":
            end_charge(sim, aircraft, ride=self.sector.id)
        aircraft.idle_since = None

        self.passenger.status = "assigned"
        self.status = "booked"
        self.sector.status = "accepted"
        self.sector.aircraft = aircraft
        self.origin.aircrafts.remove(aircraft)

        sim.log(
            LogCategory.ASSIGNED,
            f"{aircraft.id} assigned to {self.passenger.name} (id: {self.passenger.id}) from {self.origin.name} (id: {self.origin.id}) to {self.destination.name} (id: {self.destination.id})",
            actor=aircraft.id, sector=self.sector.id, passenger=self.passenger.id,
        )
        sim.schedule(sim.now+1, BoardPassenger(self.passenger, aircraft, self.origin, self.destination, self.sector))


@dataclass
class BoardPassenger:
    passenger: Passenger
    aircraft: Aircraft
    origin: Vertiport
    destination: Vertiport
    sector: FlightSector

    def execute(self, sim):
        self.passenger.location = self.aircraft.id
        self.aircraft.passenger = self.passenger
        sim.log(
            LogCategory.BOARDED,
            f"{self.passenger.name} (id: {self.passenger.id}) boarded {self.aircraft.id} at {self.origin.name} (id: {self.origin.id})",
            actor=self.aircraft.id, sector=self.sector.id, passenger=self.passenger.id,
        )
        sim.schedule(sim.now+1, DepartAircraft(self.passenger, self.aircraft, self.origin, self.destination, self.sector))


@dataclass
class DepartAircraft:
    passenger: Passenger
    aircraft: Aircraft
    origin: Vertiport
    destination: Vertiport
    sector: FlightSector

    def execute(self, sim):
        self.aircraft.status = "flying"
        self.aircraft.location = "engaged"
        travel_time = self.sector.estimated_time_of_arrival

        self.sector.departure_time = sim.now
        self.sector.status = "enroute"

        sim.log(
            LogCategory.DEPARTED,
            f"{self.aircraft.id} departed {self.origin.name} -> {self.destination.name} (ETA {travel_time} min)",
            actor=self.aircraft.id, sector=self.sector.id,
            meta={"origin": self.origin.id, "destination": self.destination.id,
                  "distance": self.sector.distance, "battery_required": self.sector.battery_required, "eta": travel_time, "battery": self.aircraft.battery},
        )
        sim.schedule(sim.now + travel_time, ArriveAircraft(self.passenger, self.aircraft, self.destination, self.sector))


@dataclass
class ArriveAircraft:
    passenger: Passenger
    aircraft: Aircraft
    destination: Vertiport
    sector: FlightSector

    def execute(self, sim):
        self.aircraft.location = self.destination.id
        self.passenger.location = self.destination.id
        # Battery cost is the sector's calculated requirement, not a flat rate;
        self.aircraft.battery = max(0, round(self.aircraft.battery - self.sector.battery_required))
        sim.vertiports[self.destination.id].aircrafts.append(self.aircraft)

        self.sector.arrival_time = sim.now
        self.sector.status = "arrived"

        sim.log(
            LogCategory.ARRIVED,
            f"{self.aircraft.id} arrived at {self.destination.name}, battery {self.aircraft.battery}%",
            actor=self.aircraft.id, sector=self.sector.id,
            meta={"battery": self.aircraft.battery},
        )
        sim.schedule(sim.now + 1, DisembarkPassenger(self.passenger, self.aircraft, self.sector))


@dataclass
class DisembarkPassenger:
    passenger: Passenger
    aircraft: Aircraft
    sector: FlightSector

    def execute(self, sim):
        self.aircraft.passenger = None
        self.passenger.status = "arrived"
        sim.log(
            LogCategory.DISEMBARKED,
            f"{self.passenger.name} disembarked at {sim.vertiports[self.passenger.location].name}",
            actor=self.aircraft.id, passenger=self.passenger.id, sector=self.sector.id,
        )
        sim.schedule(sim.now + 1, ParkAircraft(self.aircraft))


@dataclass
class ParkAircraft:
    aircraft: Aircraft

    def execute(self, sim):
        aircraft = self.aircraft
        if aircraft.battery <= sim.charging_policy.charge_below:
            start_charge(sim, aircraft, "battery_threshold")
            return

        aircraft.status = "idle"
        aircraft.idle_since = sim.now
        if aircraft.battery < 100:
            sim.schedule(sim.now + sim.charging_policy.idle_charge_after, CheckIdle(aircraft, sim.now))


@dataclass
class CheckIdle:
    aircraft: Aircraft
    since: int

    def execute(self, sim):
        # Scheduled events can't be cancelled, so this timer may be stale. idle_since is cleared
        # when the aircraft takes a ride or goes on charge, and reset when it parks again, so it
        # only still matches if the aircraft has sat idle the whole time.
        if self.aircraft.idle_since == self.since:
            start_charge(sim, self.aircraft, "idle_timeout")


@dataclass
class FinishCharging:
    aircraft: Aircraft

    def execute(self, sim):
        # Stale if that charge was cut short by a ride, or a newer charge is still running
        settle(self.aircraft, sim.now)
        if self.aircraft.status != "charging" or self.aircraft.battery < 100:
            return
        end_charge(sim, self.aircraft)

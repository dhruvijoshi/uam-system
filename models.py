"""
Core domain models for the UAM simulation.

Coordinates use an arbitrary 2-D plane; distance is Euclidean and maps
directly to travel time (rounded ticks) in DepartAircraft.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import List
import math


class LogCategory(str, Enum):
    REJECTED = "rejected"
    ASSIGNED = "assigned"
    BOARDED = "boarded"
    DEPARTED = "departed"
    ARRIVED = "arrived"
    DISEMBARKED = "disembarked"
    CHARGED = "charged"
    CHARGING = "charging"
    UNPLUGGED = "unplugged"  # a charge cut short because a ride needed the aircraft
    SUMMARY = "summary"


@dataclass
class Passenger:
    id: str
    name: str
    location: str  # vertiport id or aircraft id reference while in transit
    status: str = "waiting"  # waiting → assigned → boarded → arrived


@dataclass
class Aircraft:
    id: str
    home: str      # home vertiport
    location: str  # current vertiport id, or "engaged" while in flight
    status: str = "idle"   # idle → flying → idle or charging; charging → idle (full, or unplugged for a ride)
    battery: int = 100     # percentage; depletes based on distance travelled
    passenger: Passenger | None = None  # on board from boarding until disembark
    charge_updated: int | None = None   # tick `battery` was last brought up to date while charging; None otherwise
    idle_since: int | None = None       # tick it was parked idle; None while flying, charging or assigned


@dataclass
class Vertiport:
    id: str
    name: str
    latitude: float
    longitude: float
    # Mutable list of aircrafts present
    aircrafts: List[Aircraft] = field(default_factory=list)

    def distance_to(self, other: "Vertiport") -> float:
        return math.sqrt((self.latitude - other.latitude) ** 2 + (self.longitude - other.longitude) ** 2)


@dataclass
class FlightSector:
    # Journey record for one ride request
    id: str
    passenger: Passenger
    origin: Vertiport
    destination: Vertiport
    ride_request_time: int
    aircraft: Aircraft | None = None
    distance: float = 0          # Euclidean distance
    battery_required: float = 0  # ceil(distance) / 2
    departure_time: int = 0
    arrival_time: int = 0
    estimated_time_of_arrival: int = 0     # Travel duration in ticks (distance truncated)
    status: str = "requested"        # requested → accepted | rejected; accepted → enroute → arrived
    reject_reason: str | None = None  # no_aircraft | low_battery | not_at_origin, set when rejected
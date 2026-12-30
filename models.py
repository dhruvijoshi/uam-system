"""
Core domain models for the UAM simulation.

Vertiports use real latitude and longitude; distances are in km.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import List
import math

EARTH_RADIUS_KM = 6371


class LogCategory(str, Enum):
    INITIAL = "initial"  # state of one vertiport before the first event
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
        # Haversine: great-circle distance in km
        lat1, lat2 = math.radians(self.latitude), math.radians(other.latitude)
        dlon = math.radians(other.longitude - self.longitude)
        a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


@dataclass
class FlightSector:
    # Journey record for one ride request
    id: str
    passenger: Passenger
    origin: Vertiport
    destination: Vertiport
    ride_request_time: int
    aircraft: Aircraft | None = None
    distance: float = 0          # km
    battery_required: float = 0  # ceil(distance) / 2
    departure_time: int = 0
    arrival_time: int = 0
    estimated_time_of_arrival: int = 0     # Flight duration in ticks
    status: str = "requested"        # requested → accepted | rejected; accepted → enroute → arrived
    reject_reason: str | None = None  # no_aircraft | low_battery | not_at_origin, set when rejected
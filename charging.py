"""
Charging policy and the battery model for a plugged-in aircraft.

An aircraft is not charged after every ride. After landing it goes on charge at once
if its battery is at or below `charge_below`; otherwise it waits idle and tops up once
it has gone `idle_charge_after` ticks without a ride.

While plugged in the battery climbs CHARGE_RATE per tick. The stored `battery` is only
brought up to date when something asks (settle), so a charge can be cut short: an
aircraft that already holds enough for a requested ride is unplugged and flown.
"""
import math
from dataclasses import dataclass

CHARGE_RATE = 5  # battery % gained per tick while plugged in


@dataclass(frozen=True)
class ChargingPolicy:
    charge_below: int = 50       # charge right after landing when battery is at or below this %
    idle_charge_after: int = 30  # ticks parked without a ride before it tops up


# Charge after every ride
ALWAYS_CHARGE = ChargingPolicy(charge_below=100)


def ticks_to_full(battery: int) -> int:
    return math.ceil((100 - battery) / CHARGE_RATE)


def settle(aircraft, now: int) -> None:
    """Bring a charging aircraft's battery up to date. Does nothing for any other state."""
    if aircraft.status != "charging" or aircraft.charge_updated is None:
        return
    aircraft.battery = min(100, aircraft.battery + CHARGE_RATE * (now - aircraft.charge_updated))
    aircraft.charge_updated = now

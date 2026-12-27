"""
Metrics and output reporting for the UAM simulation.

summarize() reads a finished run: dispatch acceptance, why rides were rejected,
how long served passengers waited, the battery aircraft left with, and how often
each aircraft went on charge. All times are in ticks.
"""
import math
from collections import Counter
from models import LogCategory


def percentile(values, pct):
    """Nearest-rank percentile: the smallest value that at least pct% of the values
    are <= to. None when there are no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(pct * len(ordered) / 100)  # multiply first: keeps whole ranks exact
    return ordered[max(rank, 1) - 1]


def _wait_stats(waits: dict) -> dict:
    if not waits:
        return {"mean": None, "p95": None, "max": None, "worst_sector": None}
    worst = max(waits, key=lambda sector_id: waits[sector_id])
    return {
        "mean": sum(waits.values()) / len(waits),
        "p95": percentile(list(waits.values()), 95),
        "max": waits[worst],
        "worst_sector": worst,
    }


def summarize(sim) -> dict:
    sectors = list(sim.sectors.values())
    rejected = [s for s in sectors if s.status == "rejected"]

    departures = sim.logs_by(category=LogCategory.DEPARTED)
    departure_batteries = [e.meta["battery"] for e in departures]

    # Request -> departure: what the passenger actually sits through. It includes the fixed
    # boarding and departure ticks, so 2 is the floor.
    passenger_wait = {e.sector: e.tick - sim.sectors[e.sector].ride_request_time for e in departures}

    charge_starts = sim.logs_by(category=LogCategory.CHARGING)
    charges = Counter(e.actor for e in charge_starts)

    return {
        "policy": sim.dispatch_policy.__name__,
        "acceptance_rate": (len(sectors) - len(rejected)) / max(len(sectors), 1),
        "rides_served": len(sectors) - len(rejected),
        "rides_rejected": len(rejected),
        "rejections_by_reason": dict(Counter(s.reject_reason for s in rejected)),
        "passenger_wait": _wait_stats(passenger_wait),
        "avg_departure_battery": sum(departure_batteries) / len(departure_batteries) if departure_batteries else None,
        "charge_sessions": {aid: charges.get(aid, 0) for aid in sim.aircrafts},
        "charges_by_reason": dict(Counter(e.meta.get("reason") for e in charge_starts)),
        "charges_interrupted": len(sim.logs_by(category=LogCategory.UNPLUGGED)),
    }

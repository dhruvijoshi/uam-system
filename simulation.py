"""
Discrete-event simulation engine for the UAM system.

Time is in ticks of 1 minute; events are processed in chronological order.
Events scheduled at the same tick execute in insertion order via _counter.
"""
import heapq
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from charging import ChargingPolicy
from dispatch import best_fit, highest_battery
from events import RequestRide
from models import Vertiport, Aircraft, Passenger, FlightSector, LogCategory

START_MINUTE = 7 * 60  # tick 0 is shown as 07:00


def clock(tick: int) -> str:
    minutes = START_MINUTE + tick
    return f"{minutes // 60 % 24:02}:{minutes % 60:02}"


@dataclass
class LogEntry:
    # Structured record of one simulation event, kept alongside the console print
    tick: int
    category: LogCategory
    message: str
    actor: str | None = None       # aircraft id, when the event is aircraft-driven
    sector: str | None = None
    passenger: str | None = None
    meta: dict = field(default_factory=dict)


class Simulation:
    def __init__(self, dispatch_policy=best_fit, charging_policy: ChargingPolicy | None = None):
        self.dispatch_policy = dispatch_policy
        self.charging_policy = charging_policy or ChargingPolicy()
        self.now = 0
        self._queue = []
        # Same-time events preserve insertion order in the heap
        self._counter = 0
        self.vertiports: dict[str, Vertiport] = {}
        self.aircrafts: dict[str, Aircraft] = {}
        self.passengers: dict[str, Passenger] = {}
        self.sectors: dict[str, FlightSector] = {}
        self.log_entries: list[LogEntry] = []

    def register_vertiport(self, vertiport: Vertiport):
        self.vertiports[vertiport.id] = vertiport

    def register_aircraft(self, aircraft: Aircraft):
        self.aircrafts[aircraft.id] = aircraft

        # Save the aircraft at vertiport matching its location
        for value in self.vertiports:
            if value == aircraft.location:
                self.vertiports[value].aircrafts.append(aircraft)

    def register_passenger(self, passenger: Passenger):
        self.passengers[passenger.id] = passenger

    def schedule_ride_request(self, sector: FlightSector):
        # Registry entry is created up front in "requested" state; RequestRide
        # fills in the aircraft/distance/timing fields as the ride progresses.
        self.sectors[sector.id] = sector
        self.schedule(sector.ride_request_time, RequestRide(sector.passenger, sector.origin, sector.destination, sector))


    def schedule(self, time, event):
        heapq.heappush(self._queue, (time, self._counter, event))
        self._counter += 1

    def log(self, category, message, *, actor=None, sector=None, passenger=None, meta=None):
        category = LogCategory(category)
        entry = LogEntry(self.now, category, message, actor, sector, passenger, meta or {})
        self.log_entries.append(entry)
        print(f"[{clock(self.now)}][{category.value}] {message}")

    def logs_by(self, category=None, actor=None, sector=None):
        return [
            e for e in self.log_entries
            if (category is None or e.category == category)
            and (actor is None or e.actor == actor)
            and (sector is None or e.sector == sector)
        ]

    def save_logs(self, path: str | None = None) -> str:
        if path is None:
            os.makedirs("logs", exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = f"logs/run_{timestamp}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for entry in self.log_entries:
                record = asdict(entry)
                record["category"] = LogCategory(entry.category).value
                f.write(json.dumps(record) + "\n")
        return path

    def log_initial_state(self):
        for v in self.vertiports.values():
            passengers = [p.id for p in self.passengers.values() if p.location == v.id]
            aircrafts = ", ".join(f"{a.id} {a.status} {a.battery}%" for a in v.aircrafts) or "no aircraft"
            self.log(
                LogCategory.INITIAL,
                f"{v.name}: {aircrafts}; passengers: {len(passengers)}",
                meta={
                    "vertiport": v.id,
                    "aircrafts": [{"id": a.id, "status": a.status, "battery": a.battery} for a in v.aircrafts],
                    "passengers": passengers,
                },
            )

    def run(self):
        self.log_initial_state()
        while self._queue:
            time, _, event = heapq.heappop(self._queue)
            self.now = time
            event.execute(self)

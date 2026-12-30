# Urban Air Mobility (UAM) Management System

**[Watch the live simulation](https://dhruvijoshi.github.io/uam-system/replay/)**: a morning of simulated air taxi rides over London, played on a real map.

A discrete-event simulation platform for experimenting with Urban Air Mobility (UAM) Operations.

The simulator models — vertiports, electric aircraft, and passengers — built in pure Python with no external dependencies using event-driven architecture. Rather than focusing on aircraft physics, the project explores operational problems such as dispatching, scheduling, passenger movement, and fleet management.

The simulation world is loaded from a JSON city definition, allowing different synthetic or real-world environments to be used without modifying the simulation engine.

---

## Why this project?

Urban Air Mobility is an emerging transportation domain where software systems will be responsible for coordinating thousands of autonomous aircraft, passengers, vertiports, and operational constraints.

This project is my attempt to understand those systems by building one from first principles.

Instead of relying on an existing simulation framework, the initial versions intentionally implement a custom discrete-event engine to better understand event scheduling, state transitions, and simulation architecture before introducing larger frameworks such as SimPy.

---

## How it works

The simulation runs on a priority-queue-based event loop (see [simulation.py](simulation.py)). Time advances in integer ticks. Each event fires at a scheduled tick and may enqueue follow-on events, forming a chain:

```
RequestRide → BoardPassenger → DepartAircraft → ArriveAircraft → DisembarkPassenger → ParkAircraft → (charge now, or sit idle and top up later) → FinishCharging
```

One tick is one minute, and the printed log shows it as clock time with tick 0 at 07:00. Flight time and battery cost are calculated per flight from the distance in km: every aircraft cruises at 200 km/h and uses 0.5% battery per km. An aircraft is not charged after every ride. Once the passenger has disembarked, `ParkAircraft` puts it on charge at once if its battery is at or below `charge_below` (default 50%); otherwise it waits idle for the next ride and tops up if it goes `idle_charge_after` (default 30) ticks without one. Both numbers live in a `ChargingPolicy` (see [charging.py](charging.py)), passed to `build_sim(charging_policy=...)`; `ALWAYS_CHARGE` restores charging after every ride. A plugged-in aircraft gains 5% per tick, and the charge can be cut short: an aircraft that already holds enough battery for a requested ride is unplugged and flown instead of making the passenger wait for a full charge.

When a ride is requested, the distance and battery required are computed first, then the dispatcher (see [dispatch.py](dispatch.py)) ranks the aircraft at the origin with the simulation's dispatch policy and asks each one's `AircraftAgent` (see [agent.py](agent.py)) in that order. The first to accept gets the ride. The agent only decides; `RequestRide` applies the result to the sector and the simulation. An agent accepts only if the aircraft is at the origin vertiport, is `idle` or `charging`, and has more battery than the trip requires plus a 20% reserve (a charging aircraft that already holds enough is unplugged and flown). If an aircraft at the origin is still flying, or charging without enough battery yet, and none can take the ride, the request is retried each tick.

Dispatch policies are sort keys over the aircraft at the origin: `best_fit` (default, lowest sufficient battery first, keeping fully charged aircraft free for longer trips) and `highest_battery`. Pass one to `build_sim(dispatch_policy=...)`.

Each ride request is also tracked as a `FlightSector` — a journey record that starts in a `requested` state and is filled in as the ride progresses (aircraft assigned, distance/battery calculated, departure and arrival ticks stamped), rather than that information being computed once and thrown away. A request is marked `rejected` instead of silently disappearing, with the reason stored on the sector (`reject_reason`) and in the log: `no_aircraft` when none is at the origin, `low_battery` when every aircraft there is too low to fly the trip.

After a run, [metrics.py](metrics.py) summarises it: acceptance rate, rejections by reason, how long served passengers waited, average battery at departure, and charge sessions per aircraft. Waits are reported in ticks as mean, p95 and max, and name the worst ride. `passenger_wait` runs from request to departure (the floor is 2 ticks, for boarding and departing). Rejected requests are left out of the wait figures and counted separately in `rides_rejected`.

See [docs/current_architecture_diagram.png](docs/current_architecture_diagram.png) for the system architecture and [docs/Phase_1_Kaneki_journey_flow.png](docs/Phase_1_Kaneki_journey_flow.png) for a single passenger's journey through the event chain.

---

## Project structure

```
.
├── main.py            # Loads a city file and drives the simulation entry point
├── models.py          # Core domain dataclasses (Passenger, Aircraft, Vertiport, FlightSector)
├── events.py          # Event classes that implement the ride lifecycle
├── agent.py           # AircraftAgent: decides whether an aircraft accepts a ride
├── dispatch.py        # Battery-aware dispatch: ranks aircraft at a vertiport and picks one
├── charging.py        # Charging policy (when to charge) and the plugged-in battery model
├── simulation.py      # Discrete-event engine (priority queue + registry + logging)
├── metrics.py         # Run summary: acceptance, rejections, passenger wait, departure battery, charge sessions
├── data/
│   └── cities/
│       ├── re.json    # Test city: vertiports, aircraft, passengers, and ride requests
│       └── london.json # London, with real coordinates
├── replay/            # Map replay page and the sample runs it plays
├── logs/              # Structured run logs (.jsonl), written after each run
└── docs/              # Architecture diagrams
```

---

## Running the simulation

Requires Python 3.10+. There are no packages to install. Check your version with `python3 --version`, then create a virtual environment with a 3.10+ interpreter:

```bash
python3 -m venv .venv
source .venv/bin/activate
python main.py                          # test city (re.json)
python main.py data/cities/london.json  # London
```

Each run prints a log and saves it to `logs/run_<timestamp>.jsonl`. The log opens with the initial state at tick 0, before any request is read: every vertiport with its aircraft, their status and battery, and its passengers.

Example simulation log:
```
[07:00][initial] Anteiku: Rinkaku idle 100%; passengers: 2
[07:00][initial] Zeum Hall: no aircraft; passengers: 1
...
[07:00][assigned] Rinkaku assigned to Kaneki (id: p0001) from Anteiku (id: v0001) to Zeum Hall (id: v0002)
[07:01][boarded] Kaneki (id: p0001) boarded Rinkaku at Anteiku (id: v0001)
[07:02][departed] Rinkaku departed Anteiku -> Zeum Hall (ETA 5 min)
[07:05][rejected] Ride requested (r0005) by Yoshimura (p0005) from Anteiku to Tsukiyama Estate was cancelled (no_aircraft).
...
[07:39][charging] Rinkaku started charging at 91% (idle_timeout), full in 2 min
[07:41][charged] Rinkaku charged to 100%, status idle
...
```

### Watching a run on a map

`replay/index.html` plays a saved run over a real map: aircraft in flight, battery levels, the clock, and rides served and rejected. It needs an internet connection for the map. Start a local server in the project folder:

```bash
python -m http.server
```

Then open <http://localhost:8000/replay/>. The runs it plays are `replay/london.jsonl` and `replay/re.jsonl`. To replay a new run, copy its log over one of them:

```bash
cp logs/run_<timestamp>.jsonl replay/london.jsonl
```

### Tests

Run the tests with:

```bash
python -m unittest discover -s tests
```

---

## Key concepts

| Entity | Responsibility |
|---|---|
| **Vertiport** | Represents a landing location and maintains the aircraft currently stationed there. |
| **Aircraft** | Represents an eVTOL vehicle with a home base, current location, battery level, on-board passenger, and operational state (`idle`, `flying`, `charging`). |
| **AircraftAgent** | Decision logic for one aircraft: observes the aircraft and the requested sector, and returns accept, reject (with a reason), or wait. |
| **Dispatch policy** | A sort key that orders the aircraft at a vertiport; the first one whose agent accepts flies the ride. |
| **Charging policy** | When an aircraft goes on charge: straight after landing if its battery is low, or after sitting idle for a while. Charging can be cut short by a ride. |
| **Passenger** | Represents a traveler. Tracks current location and status; does not carry a fixed destination — a passenger can take many trips, each defined by its own sector. |
| **FlightSector** | The journey record for one ride request: passenger, origin, destination, assigned aircraft, distance, battery required, and timestamps. Created when the request is scheduled and filled in as the ride runs its course. |
| **Event** | Represents a discrete action within the simulation. Each event updates the world and schedules the next event(s). |

---

## World data

The world is defined in a JSON file under `data/cities/` ([re.json](data/cities/re.json) by default) and loaded by `main.py` at startup — nothing about the vertiport layout, fleet, passenger roster, or ride requests is hard-coded. Each file has four required sections:

```json
{
  "vertiports":  [{ "id": "v0001", "name": "Anteiku", "latitude": 35.7356, "longitude": 139.6517 }],
  "passengers":  [{ "id": "p0001", "name": "Kaneki", "location": "v0001" }],
  "aircrafts":   [{ "id": "Rinkaku", "home": "v0001", "location": "v0001", "battery": "100" }],
  "sectors":     [{ "id": "r0001", "passenger": "p0001", "origin": "v0001", "destination": "v0002", "ride_request_time": "0" }]
}
```

Latitude and longitude are real degrees, and distances between vertiports are measured in km. Vertiport, passenger, and aircraft ids are referenced throughout by string id, so a new city is a drop-in replacement as long as it follows this schema — pass its path to `main.py` to run it.

`sectors` is the ride-request list: each entry names a passenger, an origin and destination vertiport, and the tick it should be requested at. A passenger only has a fixed *location* in the roster, not a destination — where they go is defined per-trip by a sector, so the same passenger can appear in several sectors with different destinations and request times over the course of a run. Requesting a ride as live input (rather than a pre-scheduled sector) remains a possible future addition.

### re

[re.json](data/cities/re.json) places locations from Tokyo Ghoul in the real Tokyo wards they are associated with. Coordinates mark the ward, not an exact building.

| Vertiport | Real area |
|---|---|
| Anteiku | Nerima (20th ward) |
| Zeum Hall | Tokorozawa Civic Cultural Centre Muse, the hall it is based on |
| Ward 11 | Ota |
| Cochlea | Edogawa (23rd ward) |
| The Chataeu | Chiyoda (1st ward, presumed) |
| Aogiri | Arakawa (18th ward, one of several areas it operates in) |
| CCG | Chiyoda (1st ward) |
| Tsukiyama Estate | Adachi (21st ward) |

### London

[london.json](data/cities/london.json) has 6 vertiports, 10 aircraft and 30 ride requests over four hours. Its limits:

- Coordinates are approximate, and apart from the airports and Battersea Heliport the vertiport sites are hypothetical.
- Aircraft speed, battery use and charge rate are placeholder assumptions, not any manufacturer's specification.
- Demand is randomly generated, not based on real travel data.
- Aircraft fly in straight lines, ignoring airspace restrictions, weather and landing pad limits.

## Roadmap

### Phase 1 — Event-Driven Simulation

- Priority queue simulation engine
- Passenger ride lifecycle
- Aircraft state transitions
- Event scheduling

### Phase 2 — Data-Driven World

- JSON-based city loading
- World initialization
- Entity relationships via IDs
- Simulation independent of city layout

### Phase 3 — Ride Requests as Journey Records

- `FlightSector` entity, created per ride request and separate from the passenger
- Passengers decoupled from a fixed destination — trips are defined by sectors, not the roster
- Ride requests scheduled at their own tick instead of uniformly at `t=0`
- Battery cost calculated from actual distance flown, not a flat rate
- Rejected requests (no aircraft available) recorded instead of silently dropped

### Phase 4 — Aircraft Agent

- `AircraftAgent` decides whether an aircraft accepts a requested ride (location, status, battery)
- Distance and battery requirement computed at request time so the agent can use them
- Rejection by the agent recorded on the sector and in the log
- Non-instant charging (5% per tick) with a `charging` state

### Phase 5 — Battery-Aware Dispatch

- `dispatch.py` picks among all aircraft at the origin instead of the last one parked, so a charging aircraft no longer blocks an idle one
- 20% battery reserve required after the flight
- Pluggable dispatch policy (`best_fit`, `highest_battery`)
- Rejection reasons (`no_aircraft`, `low_battery`) on the sector and in the log
- Rides wait and retry while an aircraft at the origin is still flying or charging
- Run summary in `metrics.py`

### Phase 6 — Charging Policy

- Aircraft charge when low (at or below `charge_below`, default 50%) or after sitting idle for 30 ticks, not after every ride
- Charging is interruptible: an aircraft that already holds enough battery for a requested ride is unplugged and flown
- Charge reasons and cut-short charges recorded in the log (`charging`, `unplugged`)
- Passenger wait time (`passenger_wait`) and charge sessions per aircraft in the run summary

### Planned

- Resource-based aircraft scheduling
- Passenger waiting queues
- Aircraft utilization statistics
- Routing constraints
- No-fly zones
- Weather effects
- Repositioning empty aircraft to where demand is

---

## Motivation

This project is less about building an air taxi simulator and more about exploring how complex transportation systems can be modeled through software.

As the project grows, the goal is to evolve it into a flexible experimentation platform for studying dispatch policies, operational constraints, and autonomous transportation workflows.
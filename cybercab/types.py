# cybercab/types.py
from dataclasses import dataclass
from enum import Enum
import numpy as np
from typing import Literal

@dataclass
class Node:
    id: int
    x: float
    y: float
    kind: Literal["normal", "charger", "none"]

@dataclass
class Edge:
    u: int
    v: int
    length_mi: float
    speed_factor: float
    travel_time_s: float
    energy_kwh: float
    rate_per_s: float

@dataclass
class NodeLoc:
    node: int

@dataclass
class EdgeLoc:
    u: int
    v: int
    s_mi: float # distance from u

Location = NodeLoc | EdgeLoc

class CabStatus(Enum):
    idle = "idle"
    to_pickup = "to_pickup"
    occupied = "occupied"
    repositioning = "repositioning"
    to_charger = "to_charger"
    charging = "charging"
    depleted = "depleted"

@dataclass
class Cab:
    id: int
    battery_kwh: float
    capacity_kwh: float
    status: CabStatus
    loc: Location
    available_at: float
    route: list[tuple[Edge, float]]
    passenger: int | None
    station: int | None
    charge_target: float
    idle_since: float
    leg_start: float

class PassStatus(Enum):
    waiting = "waiting"
    assigned = "assigned"
    riding = "riding"
    completed = "completed"
    cancelled = "cancelled"
    failed = "failed"

@dataclass
class Passenger:
    id: int
    t_request: float
    origin: Location
    dest: Location
    deadline: float
    status: PassStatus
    cab: int | None
    t_pickup: float | None
    t_dropoff: float | None

@dataclass
class Station:
    id: int
    node: int
    power_kw: float
    slots: int # number of chargers, at least 1

class EventType(Enum):
    passenger_arrival = "passenger_arrival"
    cab_arrived = "cab_arrived"
    pickup = "pickup"
    dropoff = "dropoff"
    charge_complete = "charge_complete"
    request_timeout = "request_timeout"
    dispatch_tick = "dispatch_tick"
    standby_timeout = "standby_timeout"
    cab_depleted = "cab_depleted"
    cab_moved = "cab_moved" # log only, never pushed

# event type definition
#     entity = cab id or passenger id, street index for a passenger_arrival from a street, 0 for dispatch_tick
#     data keys for each kind:
#         passenger_arrival - street or passenger (queued); street, passenger (logged)
#         cab_arrived       - cab, status
#         pickup            - cab, passenger
#         dropoff           - cab, passenger, trip_mi
#         charge_complete   - cab, station, battery, since (time it reached the station), started (cab ids that start charging now)
#         request_timeout   - passenger
#         dispatch_tick     - nothing
#         standby_timeout   - cab
#         cab_depleted      - cab, status, passenger
#         cab_moved         - cab, status, start_t, start_loc, end_loc, steps, mi, battery
@dataclass
class Event:
    t: float
    kind: EventType
    entity: int
    data: dict

EVENT_PRIORITY = [
    EventType.dropoff,
    EventType.charge_complete,
    EventType.cab_depleted,
    EventType.cab_arrived,
    EventType.pickup,
    EventType.request_timeout,
    EventType.passenger_arrival,
    EventType.standby_timeout,
    EventType.dispatch_tick]

@dataclass(eq=False)
class AllPairsTable:
    node_index: dict[int, int]
    time_s: np.ndarray
    energy_kwh: np.ndarray
    next_hop: np.ndarray

@dataclass
class Summary:
    requests: int
    served: int
    cancelled: int
    failed: int
    open_at_end: int
    served_ratio: float
    wait_avg_s: float
    wait_p95_s: float
    wait_max_s: float
    ride_avg_s: float
    empty_mi_alloc: float
    empty_mi_repos: float
    empty_mi_charge: float
    occupied_mi: float
    charge_downtime_s: float
    standby_avg_s: float
    standby_max_s: float
    depleted_cabs: int
    revenue: float
    cost: float
    profit: float
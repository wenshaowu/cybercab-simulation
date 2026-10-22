# cybercab/types.py
""" Description

"""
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
    length_km: float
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
    s_km: float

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
    current_node: int
    next_node: int | None
    available_at: float
    path: list[int]
    passenger: int | None
    station: int | None
    version: int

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
    slots: int

class EventType(Enum):
    passenger_arrival = "passenger_arrival"
    cab_reached_node = "cab_reached_node"
    pickup = "pickup"
    dropoff = "dropoff"
    charge_complete = "charge_complete"
    request_timeout = "request_timeout"
    dispatch_tick = "dispatch_tick"
    standby_timeout = "standby_timeout"
    cab_depleted = "cab_depleted"

# event type definition
#     entity = cab id or passenger id, 0 for dispatch_tick
#     version = cab.version when scheduled, None if not a cab event
#     data keys for each kind:
#         passenger_arrival - passenger
#         cab_reached_node  - cab, from_node, node, km, energy_kwh, status (status while driving)
#         pickup            - cab, passenger, km
#         dropoff           - cab, passenger, km, trip_km
#         charge_complete   - cab, station, battery_kwh
#         request_timeout   - passenger
#         dispatch_tick     - nothing
#         standby_timeout   - cab
#         cab_depleted      - cab, u, v, s_km, km, status, passenger (None if empty)
@dataclass
class Event:
    t: float
    kind: EventType
    entity: int
    version: int | None
    data: dict


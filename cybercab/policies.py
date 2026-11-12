# cybercab/policies.py
from cybercab.types import Cab, CabStatus, Location, NodeLoc, EdgeLoc
from cybercab.path import step_cost

def candidates(cabs: list[Cab]) -> list[Cab]:
    result = []
    for c in cabs:
        if c.status == CabStatus.idle or c.status == CabStatus.repositioning:
            result.append(c)
    return result

def is_feasible(battery_kwh: float, to_pickup: float, trip: float, to_charger: float, margin_kwh: float, mode: str) -> bool:
    if mode == "unaware":
        return True
    else:
        return to_pickup + trip + to_charger + margin_kwh <= battery_kwh

def should_charge(battery_frac: float, mode: str, low: float, high: float, demand_low: bool) -> tuple[bool, float]:
    if battery_frac < low:
        return (True, 1.0)
    elif mode == "proactive" and demand_low and battery_frac < high:
        return (True, high)
    else:
        return (False, 0.0)

def energy_to_charger(world, loc: Location) -> float:
    if isinstance(loc, NodeLoc):
        return world.nearest_charger[loc.node][0]
    u = loc.u
    v = loc.v
    s = loc.s_km
    length = world.graph.edge(u, v).length_km
    to_u = step_cost(world.graph.edge(v, u), s)[1] + world.nearest_charger[u][0]
    to_v = step_cost(world.graph.edge(u, v), length - s)[1] + world.nearest_charger[v][0]
    return min(to_u, to_v)

def fleet_charging(wanting: list[Cab], free_chargers: int, hard_low: float) -> list[Cab]:
    sorted_wanting = sorted(wanting, key=lambda c: c.battery_kwh / c.capacity_kwh)
    result = sorted_wanting[:free_chargers]
    for c in sorted_wanting[free_chargers:]:
        if c.battery_kwh / c.capacity_kwh < hard_low:
            result.append(c)
    return result
# cybercab/policies.py
from cybercab.types import Cab, CabStatus, Location, NodeLoc, EdgeLoc, Passenger
from cybercab.path import step_cost, make_route
from cybercab.world import lookup
from cybercab.search import exits, entries, ucs_order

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
    s = loc.s_mi
    length = world.graph.edge(u, v).length_mi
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


def estimate(world, a: Location, b: Location) -> tuple[float, float]:
    if a == b:
        return (0.0, 0.0)

    graph = world.graph
    best_time = float("inf")
    best_energy = float("inf")

    for u, head in exits(graph, a):
        for v, tail in entries(graph, b):
            middle_time, middle_energy = lookup(world.all_pairs, u, v)
            head_route = make_route(head)
            tail_route = make_route(tail)

            time = head_route.time_s + middle_time + tail_route.time_s
            energy = head_route.energy_kwh + middle_energy + tail_route.energy_kwh

            if time < best_time:
                best_time = time
                best_energy = energy

    if isinstance(a, EdgeLoc) and isinstance(b, EdgeLoc):
        if a.u == b.u and a.v == b.v:
            if b.s_mi >= a.s_mi:
                edge = graph.edge(a.u, a.v)
            else:
                edge = graph.edge(a.v, a.u)

            distance = abs(b.s_mi - a.s_mi)
            time, energy = step_cost(edge, distance)

            if time < best_time:
                best_time = time
                best_energy = energy

    return (best_time, best_energy)

def legs(cab: Cab, p: Passenger, world) -> tuple[float, float, float, float]:
    pickup_time, to_pickup = estimate(world, cab.loc, p.origin)
    _, trip = estimate(world, p.origin, p.dest)
    to_charger = energy_to_charger(world, p.dest)

    return (pickup_time, to_pickup, trip, to_charger)

def greedy_pick(p: Passenger, cabs: list[Cab], now: float, world, config) -> Cab | None:
    best_cab = None
    best_arrive = float("inf")

    for c in cabs:
        pickup_time, to_pickup, trip, to_charger = legs(c, p, world)

        if pickup_time == float("inf") or trip == float("inf"):
            continue

        if not is_feasible(c.battery_kwh, to_pickup, trip, to_charger, config.margin_kwh, config.feasibility):
            continue

        arrive = now + pickup_time

        if arrive < best_arrive:
            best_arrive = arrive
            best_cab = c
        elif arrive == best_arrive and best_cab is not None:
            if c.id < best_cab.id:
                best_cab = c

    return best_cab


def pick_station(cab: Cab, world, queue_len: dict[int, int], config) -> int:
    best_station = world.stations[0].id
    best_cost = float("inf")

    for station in world.stations:
        travel_time, _ = estimate(world, cab.loc, NodeLoc(station.node))

        full_charge_s = config.battery_kwh / station.power_kw * 3600
        pending_charges = max(0, queue_len.get(station.id, 0) - station.slots + 1)
        wait_time = pending_charges * full_charge_s / station.slots

        cost = travel_time + wait_time

        if cost < best_cost:
            best_cost = cost
            best_station = station.id

    return best_station

def reposition_target(cab: Cab, world, idle_count: dict[int, int], config) -> int | None:
    graph = world.graph

    if isinstance(cab.loc, NodeLoc):
        start = cab.loc.node
    else:
        length = graph.edge(cab.loc.u, cab.loc.v).length_mi
        if cab.loc.s_mi <= length / 2:
            start = cab.loc.u
        else:
            start = cab.loc.v

    expected = world.node_rates[start] * config.forecast_s
    best_node = None
    best_time = float("inf")

    if config.scope == "fleet":
        # idle_count includes this cab in its current region
        if idle_count.get(start, 0) - 1 < expected:
            return None
        best_score = 0.0
    else:
        best_score = expected

    for u, head in exits(graph, cab.loc):
        head_time = make_route(head).time_s
        cutoff = config.horizon_s - head_time
        if cutoff < 0:
            continue

        order = ucs_order(graph, u, cutoff=cutoff)
        for n, t in order:
            if n == start:
                continue

            travel_time = head_time + t
            score = world.node_rates[n] * config.forecast_s
            if config.scope == "fleet":
                score -= idle_count.get(n, 0)

            if score > best_score:
                best_score = score
                best_node = n
                best_time = travel_time
            elif score == best_score and best_node is not None:
                if travel_time < best_time or (travel_time == best_time and n < best_node):
                    best_node = n
                    best_time = travel_time

    return best_node
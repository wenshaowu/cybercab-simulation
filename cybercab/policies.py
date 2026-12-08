# cybercab/policies.py
from cybercab.types import Cab, CabStatus, Location, NodeLoc, EdgeLoc, Passenger, Event, EventType
from cybercab.path import step_cost, make_route
from cybercab.world import lookup
from cybercab.search import exits, entries, ucs_order
from cybercab.decisions import Action, Assign, Charge, Reposition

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

def legs(cab: Cab, psg: Passenger, world) -> tuple[float, float, float, float]:
    pickup_time, to_pickup = estimate(world, cab.loc, psg.origin)
    _, trip = estimate(world, psg.origin, psg.dest)
    to_charger = energy_to_charger(world, psg.dest)

    return (pickup_time, to_pickup, trip, to_charger)

def greedy_pick(psg: Passenger, cabs: list[Cab], now: float, world, config) -> Cab | None:
    best_cab = None
    best_arrive = float("inf")

    for c in cabs:
        pickup_time, to_pickup, trip, to_charger = legs(c, psg, world)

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

def make_domains(psg: list[Passenger], cabs: list[Cab], now: float, world, config) -> dict[int, list[tuple[int, float]]]:
    domains = {}

    # build domain for each passenger
    for p in psg:
        options = []

        for c in cabs:
            # calculate pickup time and energy consumption
            pickup_time, to_pickup, trip, to_charger = legs(c, p, world)

            # skip unreachable path
            if pickup_time == float("inf") or trip == float("inf"):
                continue

            # skip not feasible cab
            if not is_feasible(c.battery_kwh, to_pickup, trip, to_charger, config.margin_kwh, config.feasibility):
                continue

            # store cab and pickup time
            options.append((c.id, pickup_time))

        domains[p.id] = options

    return domains


def csp_update_best(assigned, served, total_time, best):

    # maximize the num of assigned passengers
    if served > best["served"]:
        best["assignment"] = assigned.copy()
        best["served"] = served
        best["time"] = total_time

    # minimize total pickup time
    elif served == best["served"] and total_time < best["time"]:
        best["assignment"] = assigned.copy()
        best["time"] = total_time

    # no update
    else:
        pass


def csp_backtrack(psg, domains, index, assigned, used, total_time, best):

    served = len(used)
    remaining = len(psg) - index

    # optimize: prune branches guarantee not the best result
    if served + remaining < best["served"]:
        return

    # evaluate completed assignment
    if index == len(psg):
        csp_update_best(assigned, served, total_time, best)
        return

    # get current passenger
    p = psg[index]

    # iterate each cab
    for cab_id, pickup_time in domains[p.id]:

        # if cab already assigned, skip
        if cab_id in used:
            continue

        # then assign cab
        assigned[p.id] = cab_id
        used.add(cab_id)

        # search for next passenger
        csp_backtrack(psg, domains, index + 1, assigned, used, total_time + pickup_time, best)

        # undo assign
        used.remove(cab_id)
        del assigned[p.id]

    # unassigned passenger
    assigned[p.id] = None
    csp_backtrack(psg, domains, index + 1, assigned, used, total_time, best)
    del assigned[p.id]


# Constraint Satisfaction Problem (CSP) for passenger assignment
def csp_assign(psg: list[Passenger], cabs: list[Cab], now: float, world, config) -> dict[int, int | None]:

    # build domains for passenger
    domains = make_domains(psg, cabs, now, world, config)

    # initialization
    assigned = {}
    used = set()

    best = {
        "assignment": {},
        "served": -1,
        "time": float("inf")
    }

    # backtrace for best assignment
    csp_backtrack(psg, domains, 0, assigned, used, 0.0, best)

    return best["assignment"]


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


def decide(trigger: Event, now: float, cabs: list[Cab], waiting: list[Passenger], world, config, queue_len: dict[int, int]) -> list[Action]:
    actions = []
    free = candidates(cabs)

    # no available cabs
    if not free:
        return actions

    # charging action
    idle = []

    # only idle cab is considered for charging
    for c in free:
        if c.status == CabStatus.idle:
            idle.append(c)

    demand_low = len(waiting) < len(idle) / 2
    wanting = []
    charge_targets = {}

    # determine which cab to charge and charge to what level
    for c in idle:
        battery_frac = c.battery_kwh / c.capacity_kwh
        charge, target = should_charge(battery_frac, config.charging, config.low_frac, config.high_frac, demand_low)

        if charge:
            wanting.append(c)
            charge_targets[c.id] = target

    # fleet charging strategy
    # limit the number of cab by available charging slots
    if config.scope == "fleet":
        free_chargers = 0
        for station in world.stations:
            free_chargers += max(0, station.slots - queue_len.get(station.id, 0))

        wanting = fleet_charging(wanting, free_chargers, config.low_frac / 2)

    pending_queue = queue_len.copy()

    # pick charge station and estimate queue size for cab
    for c in wanting:
        station = pick_station(c, world, pending_queue, config)
        actions.append(Charge(c.id, station, charge_targets[c.id]))
        pending_queue[station] = pending_queue.get(station, 0) + 1
        free.remove(c)


    # dispatch action
    if config.dispatch == "greedy":

        # assign passengers in queue
        for p in waiting:
            cab = greedy_pick(p, free, now, world, config)

            # remove the already assigned cab to avoid conflict
            if cab is not None:
                actions.append(Assign(cab.id, p.id))
                free.remove(cab)

    elif config.dispatch == "csp":

        # only assign passenger at dispatch tick
        if trigger.kind == EventType.dispatch_tick and waiting and free:

            # limit the num of passengers in batch
            batch = waiting[:config.max_batch]

            # calculate best assignment
            assignment = csp_assign(batch, free, now, world, config)

            # assign passenger
            for p_id, cab_id in assignment.items():

                # skip unassigned passenger
                if cab_id is None:
                    continue

                actions.append(Assign(cab_id, p_id))

                # remove assigned cab
                for c in free:
                    if c.id == cab_id:
                        free.remove(c)
                        break


    # repositioning action
    # calculate reposition after dropoff passenger or assign standby timeout
    if trigger.kind == EventType.dropoff or trigger.kind == EventType.standby_timeout:
        idle_count = {}

        # fleet-based strategy balancing
        if config.scope == "fleet":
            for c in free:

                # num of cabs at target nodes
                if c.status == CabStatus.repositioning and c.route:
                    node = c.route[-1][0].v

                # num of idle cabs at current nodes
                elif isinstance(c.loc, NodeLoc):
                    node = c.loc.node

                # num of cabs on streets at current endpoint
                else:
                    length = world.graph.edge(c.loc.u, c.loc.v).length_mi
                    if c.loc.s_mi <= length / 2:
                        node = c.loc.u
                    else:
                        node = c.loc.v

                idle_count[node] = idle_count.get(node, 0) + 1

        # only pick idle cab
        for c in free:
            if c.id == trigger.entity and c.status == CabStatus.idle:
                target = reposition_target(c, world, idle_count, config)

                if target is not None:
                    actions.append(Reposition(c.id, target))

                break

    return actions

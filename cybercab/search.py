# cybercab/search.py
from heapq import heappop, heappush
from math import inf, dist
from itertools import count

from collections.abc import Callable
from cybercab.types import Edge, Location, NodeLoc, EdgeLoc
from cybercab.graph import SimpleCityGraph
from cybercab.config import Config
from cybercab.path import Path, Route, make_route, path_to_steps

def rebuild(parent: dict[int, Edge], start: int, goal: int) -> list[Edge]:
    route = []
    node = goal
    while node != start:
        edge = parent[node]
        route.append(edge)
        node = edge.u
    route.reverse()
    return route

def make_search(config: Config) -> Callable[[SimpleCityGraph, int, int, float | None], Path | None]:
    if config.search == "ucs":
        def search(graph, start, goal, budget_kwh):
            return ucs(graph, start, goal, cost="time")
    elif config.search == "astar":
        cached_graph = None
        scale = 0.0
        def search(graph, start, goal, budget_kwh):
            nonlocal cached_graph, scale
            if cached_graph is not graph:
                scale = heuristic_scale(graph)
                cached_graph = graph
            return astar(graph, start, goal, scale)
    elif config.search == "rcsp":
        def search(graph, start, goal, budget_kwh):
            return rcsp(graph, start, goal, budget_kwh)
    else:
        raise ValueError(f"Value error detected in make_search")
    return search


def ucs(graph, start: int, goal: int, cost="time") -> Path | None:
    if cost not in ("time", "energy"):
        raise ValueError(f"unknown cost: {cost}")

    if start == goal:
        return Path([start], [], 0, 0, 1)
    
    frontier = [(0, start)]
    best = {start: 0}
    expanded = 0
    parent = {}

    while frontier:
        # pop smallest cost, node in frontier
        c, n = heappop(frontier)
        if c > best[n]:
            continue
        expanded += 1

        if n == goal:
            time_s = 0
            energy_kwh = 0
            edges = rebuild(parent, start, goal)
            nodes = [start]
            for e in edges:
                nodes.append(e.v)
                time_s += e.travel_time_s
                energy_kwh += e.energy_kwh
            return Path(nodes, edges, time_s, energy_kwh, expanded)

        for e in graph.out_edges(n):
            if cost == "time":
                w = e.travel_time_s
            if cost == "energy":
                w = e.energy_kwh
            if c + w < best.get(e.v, inf):
                best[e.v] = c + w
                parent[e.v] = e
                heappush(frontier, (c + w, e.v))

    return None

def ucs_order(graph, start: int, cutoff: float) -> list[tuple[int, float]]:
    frontier = [(0, start)]
    best = {start: 0}
    order = []

    while frontier:
        c, n = heappop(frontier)
        if c > best[n]:
            continue
        order.append((n, c))

        for e in graph.out_edges(n):
            new_c = c + e.travel_time_s
            if new_c <= cutoff and new_c < best.get(e.v, inf):
                best[e.v] = new_c
                heappush(frontier, (new_c, e.v))
    return order

# generate heuristic scale for a graph
def heuristic_scale(graph) -> float:
    scale = inf

    for n in graph.nodes():
        for e in graph.out_edges(n):
            distance = dist(graph.coords(e.u), graph.coords(e.v))
            if distance > 0:
                ratio = e.travel_time_s / distance
                if ratio < scale:
                    scale = ratio

    if scale == inf:
        return 0.0
    return scale

# estimate distance from scale
def estimate(graph, n, goal, scale) -> float:
    distance = dist(graph.coords(n), graph.coords(goal))
    return distance * scale

def astar(graph, start: int, goal: int, scale: float | None = None) -> Path | None:
    if start == goal:
        return Path([start], [], 0, 0, 1)

    if scale is None:
        scale = heuristic_scale(graph)

    frontier = [(estimate(graph, start, goal, scale), 0, start)]
    best = {start: 0}
    expanded = 0
    parent = {}

    while frontier:
        _, c, n = heappop(frontier)
        if c > best[n]:
            continue
        expanded += 1

        if n == goal:
            time_s = 0
            energy_kwh = 0
            edges = rebuild(parent, start, goal)
            nodes = [start]
            for e in edges:
                nodes.append(e.v)
                time_s += e.travel_time_s
                energy_kwh += e.energy_kwh
            return Path(nodes, edges, time_s, energy_kwh, expanded)

        for e in graph.out_edges(n):
            w = e.travel_time_s
            if c + w < best.get(e.v, inf):
                best[e.v] = c + w
                parent[e.v] = e
                priority = c + w + estimate(graph, e.v, goal, scale)
                heappush(frontier, (priority, c + w, e.v))
    return None

# function to check for smaller cost
def is_efficient(labels, time, energy) -> bool:
    for old_time, old_energy in labels:
        if old_time <= time and old_energy <= energy:
            return False
    return True

def rcsp(graph, start: int, goal: int, budget_kwh: float | None) -> Path | None:
    if budget_kwh is None:
        budget_kwh = inf
    if budget_kwh < 0:
        return None

    # time, energy, place, counter, streets taken
    counter = count()
    frontier = [(0, 0, start, next(counter), [])]
    # (time, energy) of node kept
    kept = {start: [(0, 0)]}
    expanded = 0

    while frontier:
        time, energy, n, _, edges = heappop(frontier)

        # optimize: skip dominated labels
        if (time, energy) not in kept[n]:
            continue
        expanded += 1

        if n == goal:
            nodes = [start]
            for e in edges:
                nodes.append(e.v)
            return Path(nodes, edges, time, energy, expanded)

        for e in graph.out_edges(n):
            new_time = time + e.travel_time_s
            new_energy = energy + e.energy_kwh
            if new_energy > budget_kwh:
                continue
            labels = kept.setdefault(e.v, [])
            if is_efficient(labels, new_time, new_energy) is False:
                continue

            # remove labels
            for old_time, old_energy in labels[:]:
                if new_time <= old_time and new_energy <= old_energy:
                    labels.remove((old_time, old_energy))

            labels.append((new_time, new_energy))
            heappush(frontier, (new_time, new_energy, e.v, next(counter), edges + [e]))
    return None

def exits(graph, loc) -> list[tuple[int, list[tuple[Edge, float]]]]:
    if isinstance(loc, NodeLoc):
        return [(loc.node, [])]
    u, v, s = loc.u, loc.v, loc.s_mi    # head, tail, distance from u
    length = graph.edge(u, v).length_mi - s     # distance to v
    return [(u, [(graph.edge(v, u), s)]),
            (v, [(graph.edge(u, v), length)])]


def entries(graph, loc) -> list[tuple[int, list[tuple[Edge, float]]]]:
    if isinstance(loc, NodeLoc):
        return[(loc.node, [])]
    u, v, s = loc.u, loc.v, loc.s_mi
    length = graph.edge(u, v).length_mi - s
    return [(u, [(graph.edge(u, v), s)]),
            (v, [(graph.edge(v, u), length)])]

def route_between(graph, start: Location, goal: Location, search, budget_kwh: float | None) -> Route | None:
    if start == goal:
        return make_route([])

    candidates = []

    # try every entry and exit combination
    for a, head in exits(graph, start):
        for b, tail in entries(graph, goal):
            mid = []
            if a != b:
                remaining = budget_kwh
                if budget_kwh != None:
                    curr_energy = make_route(head + tail).energy_kwh
                    remaining -= curr_energy
                path = search(graph, a, b, remaining)
                if path == None:
                    continue
                mid = path_to_steps(path)
            candidates.append(make_route(head + mid + tail))

    # handle same street
    if isinstance(start, EdgeLoc) and isinstance(goal, EdgeLoc):
        u = start.u
        v = start.v
        if {u, v} == {goal.u, goal.v}:
            goal_s = goal.s_mi

            if goal.u != u:
                goal_s = graph.edge(u, v).length_mi - goal.s_mi
            if goal_s >= start.s_mi:
                road = graph.edge(u, v)
            else: 
                road = graph.edge(v, u)
            candidates.append(make_route([(road, abs(goal_s - start.s_mi))]))

    if budget_kwh != None:
        new_candidates = []
        for candidate in candidates:
            # candidate with energy <= budget
            if candidate.energy_kwh <= budget_kwh:
                new_candidates.append(candidate)
        candidates = new_candidates

    # find candidate with smallest time
    fastest = None
    for candidate in candidates:
        if fastest is None:
            fastest = candidate
        elif candidate.time_s < fastest.time_s:
            fastest = candidate
    return fastest

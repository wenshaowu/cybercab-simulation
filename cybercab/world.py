# cybercab/world.py
import heapq
import numpy as np 
import random
from math import exp
from dataclasses import dataclass
from cybercab.types import Node, Edge, Location, NodeLoc, EdgeLoc, Passenger, PassStatus, AllPairsTable, Station
from cybercab.graph import SimpleCityGraph
from cybercab.config import Config
from cybercab.search import ucs_order

def build_graph(city: dict, kwh_per_mi: float) -> SimpleCityGraph:
    nodes = []
    all_ids = set()
    kept = set()
    for n in city["nodes"]:
        all_ids.add(n["id"])
        if n["type"] != "none":
            nodes.append(Node(n["id"], n["x"], n["y"], n["type"]))
            kept.add(n["id"])

    lines = {}
    for s in city["edges"]:
        key = (s["from"], s["to"])
        if key in lines:
            raise ValueError(f"Edge from {s['from']} to {s['to']} is listed twice")
        lines[key] = s
    for s in city["edges"]:
        reverse = (s["to"], s["from"])
        if reverse not in lines:
            raise ValueError(f"Edge from {s['from']} to {s['to']} has no reverse edge")
        if lines[reverse]["distance_mi"] != s["distance_mi"]:
            raise ValueError(f"Edge from {s['from']} to {s['to']} reverse edge distance mismatch")
        if lines[reverse]["speed_mph"] != s["speed_mph"]:
            raise ValueError(f"Edge from {s['from']} to {s['to']} reverse edge speed mismatch")

    edges = []
    for s in city["edges"]:
        if s["from"] not in all_ids or s["to"] not in all_ids:
            raise ValueError(f"Edge from {s['from']} to {s['to']} has invalid node id")
        if s["distance_mi"] <= 0 or s["speed_mph"] <= 0:
            raise ValueError(f"Edge from {s['from']} to {s['to']} has invalid distance or speed")
        if s["from"] not in kept or s["to"] not in kept:
            continue
        time = s["distance_mi"] / s["speed_mph"] * 3600
        energy = s["distance_mi"] * kwh_per_mi
        rate = s["arrival_rate_per_h"] / 3600
        edges.append(Edge(s["from"], s["to"], s["distance_mi"], s["speed_mph"], time, energy, rate))

    return SimpleCityGraph(nodes, edges)

def passenger_streets(graph) -> tuple[list[Edge], list[float]]:
    streets = []
    rates = []
    for n in graph.nodes():
        for e in graph.out_edges(n):
            if e.u < e.v:
                streets.append(e)
                try:
                    reverse_edge = graph.edge(e.v, e.u)
                    rates.append(e.rate_per_s + reverse_edge.rate_per_s)
                except KeyError:
                    rates.append(e.rate_per_s)
    return (streets, rates)

def next_arrival(rate: float, now: float, rng: random.Random) -> float:
    return now + rng.expovariate(rate)

def point_on(edge: Edge, rng: random.Random) -> Location:
    s = rng.uniform(0, edge.length_mi)
    if s < 0.001:
        return NodeLoc(edge.u)
    elif s > edge.length_mi - 0.001:
        return NodeLoc(edge.v)
    return EdgeLoc(edge.u, edge.v, s)

def random_point(streets: list[Edge], weights: list[float], rng: random.Random) -> Location:
    e = rng.choices(streets, weights=weights)[0]
    return point_on(e, rng)

def make_passenger(pid: int, t: float, street: Edge, patience_s: float | None, streets: list[Edge], dest_weights: list[float], rng: random.Random) -> Passenger:
    origin = point_on(street, rng)
    dest = random_point(streets, dest_weights, rng)
    while dest == origin:
        dest = random_point(streets, dest_weights, rng)
    if patience_s is None:
        deadline = float("inf")
    else:
        deadline = t + patience_s
    return Passenger(pid, t, origin, dest, deadline, PassStatus.waiting, None, None, None)

def nearest_charger(graph) -> dict[int, tuple[float, int | None]]:
    dist = {}
    owner = {}
    heap = []
    chargers = graph.chargers()
    for c in chargers:
        dist[c] = 0
        owner[c] = c
        heapq.heappush(heap, (0, c))

    while heap:
        d, n = heapq.heappop(heap)
        if d > dist[n]:
            continue
        for e in graph.out_edges(n):
            nd = d + e.energy_kwh
            if nd < dist.get(e.v, float("inf")):
                dist[e.v] = nd
                owner[e.v] = owner[n]
                heapq.heappush(heap, (nd, e.v))

    result = {}
    for n in graph.nodes():
        if n in dist:
            result[n] = (dist[n], owner[n])
        else:
            result[n] = (float("inf"), None)
    return result

def all_pairs(graph) -> AllPairsTable:
    nodes = graph.nodes()
    n = len(nodes)

    node_index = {nodes[i]: i for i in range(n)}

    time_s = np.full((n, n), np.inf)
    energy_kwh = np.full((n, n), np.inf)
    next_hop = np.full((n, n), -1, dtype=int)
    for i in range(n):
        time_s[i][i] = 0
        energy_kwh[i][i] = 0
        next_hop[i][i] = i

    for u in nodes:
        for e in graph.out_edges(u):
            v = e.v
            i = node_index[u]
            j = node_index[v]
            time_s[i][j] = e.travel_time_s
            energy_kwh[i][j] = e.energy_kwh
            next_hop[i][j] = j

    for k in range(n):
        for i in range(n):
            for j in range(n):
                if time_s[i][k] + time_s[k][j] < time_s[i][j]:
                    time_s[i][j] = time_s[i][k] + time_s[k][j]
                    energy_kwh[i][j] = energy_kwh[i][k] + energy_kwh[k][j]
                    next_hop[i][j] = next_hop[i][k]
    return AllPairsTable(node_index, time_s, energy_kwh, next_hop)

def lookup(table: AllPairsTable, a: int, b: int) -> tuple[float, float]:
    i = table.node_index[a]
    j = table.node_index[b]
    return (table.time_s[i][j], table.energy_kwh[i][j])

def demand_score(graph, tau_s: float) -> dict[int, float]:
    demand = {}
    for n in graph.nodes():
        order = ucs_order(graph, n, cutoff=3 * tau_s)
        score = 0.0
        for m, t in order:
            for e in graph.out_edges(m):
                travel_time = t + e.travel_time_s / 2
                score += e.rate_per_s * exp(-travel_time / tau_s)
        demand[n] = score
    return demand

@dataclass
class World:
    graph: SimpleCityGraph
    streets: list[Edge]
    street_rate: list[float]
    dest_weights: list[float]
    stations: list[Station]
    nearest_charger: dict[int, tuple[float, int | None]]
    all_pairs: AllPairsTable
    demand: dict[int, float] | None

def make_stations(city: dict) -> list[Station]:
    stations = []
    for n in city["nodes"]:
        if n["type"] == "charger":
            stations.append(Station(n["id"], n["id"], n["power_kw"], n["slots"])) # station id = its node id
    return stations

def setup_world(config: Config) -> World:
    graph = build_graph(config.city, config.kwh_per_mi)
    stations = make_stations(config.city)
    streets, street_rate = passenger_streets(graph)
    dest_weights = [e.length_mi for e in streets]
    charger_table = nearest_charger(graph)
    pairs_table = all_pairs(graph)
    demand = demand_score(graph, config.tau_s)
    return World(graph, streets, street_rate, dest_weights, stations, charger_table, pairs_table, demand)
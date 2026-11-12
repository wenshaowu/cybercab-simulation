# cybercab/world.py
import heapq
import numpy as np 
import random
from dataclasses import dataclass
from cybercab.types import Node, Edge, Location, NodeLoc, EdgeLoc, Passenger, PassStatus, AllPairsTable, Station
from cybercab.graph import SimpleCityGraph
from cybercab.config import Config

def build_graph(city: dict, base_speed_kmh: float, kwh_per_km: float) -> SimpleCityGraph:
    nodes = []
    all_ids = set()
    kept = set()
    for n in city["nodes"]:
        all_ids.add(n["id"])
        if n["type"] != "none":
            nodes.append(Node(n["id"], n["x"], n["y"], n["type"]))
            kept.add(n["id"])

    edges = []
    for s in city["edges"]:
        if s["from"] not in all_ids or s["to"] not in all_ids:
            raise ValueError(f"Edge from {s['from']} to {s['to']} has invalid node id")
        if s["distance_km"] <= 0 or s["speed_factor"] <= 0:
            raise ValueError(f"Edge from {s['from']} to {s['to']} has invalid distance or speed")
        if s["from"] not in kept or s["to"] not in kept:
            continue
        time = s["distance_km"] / (base_speed_kmh * s["speed_factor"]) * 3600
        energy = s["distance_km"] * kwh_per_km
        rate = s["arrival_rate_per_h"] / 3600
        edges.append(Edge(s["from"], s["to"], s["distance_km"], s["speed_factor"], time, energy, rate))

    return SimpleCityGraph(nodes, edges)

def random_point(streets: list[Edge], weights: list[float], rng: random.Random) -> Location:
    e = rng.choices(streets, weights=weights)[0]
    s = rng.uniform(0, e.length_km)
    if s < 0.001:
        return NodeLoc(e.u)
    elif s > e.length_km - 0.001:
        return NodeLoc(e.v)
    return EdgeLoc(e.u, e.v, s)

def generate_passengers(graph, end_time_s: float, patience_s: float, seed: int) -> list[Passenger]:
    streets = []
    weights = []
    for n in graph.nodes():
        for e in graph.out_edges(n):
            if e.u < e.v:
                streets.append(e)
                try:
                    reverse_edge = graph.edge(e.v, e.u)
                    weights.append(e.rate_per_s + reverse_edge.rate_per_s)
                except KeyError:
                    weights.append(e.rate_per_s)
    
    total = sum(weights)
    if total == 0:
        return []
    
    rng = random.Random(seed)
    t = 0
    passengers = []
    while True:
        t += rng.expovariate(total)
        if t > end_time_s:
            break
        origin = random_point(streets, weights, rng)
        dest = random_point(streets, weights, rng)
        while dest == origin:
            dest = random_point(streets, weights, rng)
        passengers.append(Passenger(len(passengers), t, origin, dest, t + patience_s, PassStatus.waiting, None, None, None))
    return passengers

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

    for n in graph.nodes():
        if n not in dist:
            dist[n] = float("inf")
            owner[n] = None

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

    edges = []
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

@dataclass
class World:
    graph: SimpleCityGraph
    passengers: list[Passenger]
    stations: list[Station]
    nearest_charger: dict[int, tuple[float, int | None]]
    all_pairs: AllPairsTable
    demand: dict[int, float] | None

def make_stations(graph, power_kw: float, slots: int) -> list[Station]:
    stations = []
    for i, charger in enumerate(graph.chargers()):
        stations.append(Station(i, charger, power_kw, slots))
    return stations

def setup_world(config: Config) -> World:
    graph = build_graph(config.city, config.base_speed_kmh, config.kwh_per_km)
    stations = make_stations(graph, config.power_kw, config.slots)
    passengers = generate_passengers(graph, config.end_time_s, config.patience_s, config.seed)
    charger_table = nearest_charger(graph)
    pairs_table = all_pairs(graph)
    return World(graph, passengers, stations, charger_table, pairs_table, None)
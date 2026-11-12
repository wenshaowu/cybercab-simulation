# cybercab/world.py
from cybercab.types import Node, Edge
from cybercab.graph import SimpleCityGraph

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
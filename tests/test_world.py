# tests/test_world.py
from cybercab.types import NodeLoc
from cybercab.world import build_graph, passenger_streets, next_arrival, point_on, make_passenger, nearest_charger, all_pairs, lookup, make_stations, node_arrival_rates
import random
from tests.fixtures.graph import line3, grid2x2, trap

def test_build_graph_example():
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "charger"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": 36},
                  {"from": 1, "to": 0, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": 36}],
    }
    graph = build_graph(city, 0.15)
    for e in [graph.edge(0, 1), graph.edge(1, 0)]:
        assert e.travel_time_s == 120.0
        assert e.energy_kwh == 0.15
        assert e.rate_per_s == 0.01

def test_build_graph_none_node():
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "none"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": 36},
                  {"from": 1, "to": 0, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": 36}],
    }
    graph = build_graph(city, 0.15)
    assert graph.nodes() == [1]
    assert graph.out_edges(1) == []

def small_city(rate):
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "charger"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"},
                  {"id": 2, "x": 3.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": rate},
                  {"from": 1, "to": 0, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": rate},
                  {"from": 1, "to": 2, "distance_mi": 2.0, "speed_mph": 30.0, "arrival_rate_per_h": rate},
                  {"from": 2, "to": 1, "distance_mi": 2.0, "speed_mph": 30.0, "arrival_rate_per_h": rate}],
    }
    return build_graph(city, 0.15)

def test_build_graph_missing_reverse():
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "charger"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_mi": 1.0, "speed_mph": 30.0, "arrival_rate_per_h": 36}],
    }
    refused = False
    try:
        build_graph(city, 0.15)
    except ValueError:
        refused = True
    assert refused

def test_passenger_streets():
    graph = small_city(60)
    streets, rates = passenger_streets(graph)
    assert [(e.u, e.v) for e in streets] == [(0, 1), (1, 2)]
    for rate in rates:
        assert round(rate * 3600) == 120

def test_passenger_same_seed():
    graph = small_city(60)
    streets, rates = passenger_streets(graph)
    weights = [e.length_mi for e in streets]
    p1 = make_passenger(0, 10, streets[1], 300, streets, weights, random.Random(1))
    p2 = make_passenger(0, 10, streets[1], 300, streets, weights, random.Random(1))
    assert p1 == p2
    assert p1.deadline == 310

def test_passenger_no_patience():
    graph = small_city(60)
    streets, rates = passenger_streets(graph)
    weights = [e.length_mi for e in streets]
    p = make_passenger(0, 10, streets[1], None, streets, weights, random.Random(1))
    assert p.deadline == float("inf")

def test_passenger_on_real_street():
    graph = small_city(60)
    streets, rates = passenger_streets(graph)
    weights = [e.length_mi for e in streets]
    rng = random.Random(1)
    for i in range(200):
        p = make_passenger(i, 0, streets[1], 300, streets, weights, rng)
        if isinstance(p.origin, NodeLoc):
            assert p.origin.node in [1, 2]
        else:
            assert (p.origin.u, p.origin.v) == (1, 2)
            assert 0 < p.origin.s_mi < 2.0
        loc = p.dest
        if isinstance(loc, NodeLoc):
            assert loc.node in graph.nodes()
        else:
            assert loc.u < loc.v
            assert 0 < loc.s_mi < graph.edge(loc.u, loc.v).length_mi
        assert p.dest != p.origin

def test_next_arrival_average():
    rng = random.Random(1)
    now = 0
    for i in range(2000):
        now = next_arrival(0.01, now, rng)
    assert 80 < now / 2000 < 120

def test_nearest_charger_grid2x2():
    graph, answers = grid2x2()
    table = nearest_charger(graph)
    assert table[3] == (0.0, 3)
    assert table[1] == (0.1, 3)
    assert table[2] == (0.1, 3)
    assert table[0] == (0.2, 3)

def test_all_pairs_time():
    for make_graph in [line3, grid2x2, trap]:
        graph, answers = make_graph()
        table = all_pairs(graph)
        for (a, b), (time, energy) in answers.items():
            assert lookup(table, a, b)[0] == time

def test_all_pairs_trap_energy():
    graph, answers = trap()
    table = all_pairs(graph)
    assert lookup(table, 0, 2) == (100.0, 0.3)

def test_make_stations_per_charger():
    city = {"nodes": [{"id": 5, "x": 1.0, "y": 1.0, "type": "charger", "power_kw": 150.0, "slots": 4},
                      {"id": 0, "x": 0.0, "y": 0.0, "type": "charger", "power_kw": 50.0, "slots": 2},
                      {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
            "edges": []}
    stations = make_stations(city)
    assert len(stations) == 2
    assert (stations[0].id, stations[0].node, stations[0].power_kw, stations[0].slots) == (5, 5, 150.0, 4)
    assert (stations[1].id, stations[1].node, stations[1].power_kw, stations[1].slots) == (0, 0, 50.0, 2)

def test_node_arrival_rates():
    graph = small_city(0)
    node_rates = node_arrival_rates(graph)
    assert node_rates == {0: 0.0, 1: 0.0, 2: 0.0}

    graph.edge(1, 2).rate_per_s = 0.01
    graph.edge(2, 1).rate_per_s = 0.03

    node_rates = node_arrival_rates(graph)
    assert node_rates == {0: 0.0, 1: 0.02, 2: 0.02}
    _, rates = passenger_streets(graph)
    assert sum(node_rates.values()) == sum(rates)

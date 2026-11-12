# tests/test_world.py
from cybercab.types import NodeLoc
from cybercab.world import build_graph, generate_passengers, nearest_charger, all_pairs, lookup
from tests.fixtures.graph import line3, grid2x2, trap

def test_build_graph_example():
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "charger"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_km": 1.0, "speed_factor": 1.0, "arrival_rate_per_h": 36},
                  {"from": 1, "to": 0, "distance_km": 1.0, "speed_factor": 1.0, "arrival_rate_per_h": 36}],
    }
    graph = build_graph(city, 30, 0.15)
    for e in [graph.edge(0, 1), graph.edge(1, 0)]:
        assert e.travel_time_s == 120.0
        assert e.energy_kwh == 0.15
        assert e.rate_per_s == 0.01

def test_build_graph_none_node():
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "none"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_km": 1.0, "speed_factor": 1.0, "arrival_rate_per_h": 36},
                  {"from": 1, "to": 0, "distance_km": 1.0, "speed_factor": 1.0, "arrival_rate_per_h": 36}],
    }
    graph = build_graph(city, 30, 0.15)
    assert graph.nodes() == [1]
    assert graph.out_edges(1) == []

def small_city(rate):
    city = {
        "nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "charger"},
                  {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"},
                  {"id": 2, "x": 3.0, "y": 0.0, "type": "normal"}],
        "edges": [{"from": 0, "to": 1, "distance_km": 1.0, "speed_factor": 1.0, "arrival_rate_per_h": rate},
                  {"from": 1, "to": 0, "distance_km": 1.0, "speed_factor": 1.0, "arrival_rate_per_h": rate},
                  {"from": 1, "to": 2, "distance_km": 2.0, "speed_factor": 1.0, "arrival_rate_per_h": rate},
                  {"from": 2, "to": 1, "distance_km": 2.0, "speed_factor": 1.0, "arrival_rate_per_h": rate}],
    }
    return build_graph(city, 30, 0.15)

def test_passengers_same_seed():
    graph = small_city(60)
    p1 = generate_passengers(graph, 3600, 300, 1)
    p2 = generate_passengers(graph, 3600, 300, 1)
    assert len(p1) > 0
    assert p1 == p2

def test_passengers_sorted():
    graph = small_city(60)
    p = generate_passengers(graph, 3600, 300, 1)
    for i in range(len(p) - 1):
        assert p[i].t_request <= p[i + 1].t_request

def test_passengers_on_real_street():
    graph = small_city(60)
    p = generate_passengers(graph, 3600, 300, 1)
    for passenger in p:
        for loc in [passenger.origin, passenger.dest]:
            if isinstance(loc, NodeLoc):
                assert loc.node in graph.nodes()
            else:
                assert loc.u < loc.v
                assert 0 < loc.s_km < graph.edge(loc.u, loc.v).length_km

def test_passengers_zero_rate():
    graph = small_city(0)
    assert generate_passengers(graph, 3600, 300, 1) == []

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
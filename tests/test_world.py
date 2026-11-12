from cybercab.world import build_graph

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
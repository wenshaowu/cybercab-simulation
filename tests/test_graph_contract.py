import pytest
from tests.fixtures.graph import line3, grid2x2, trap

def test_nodes():
    assert line3()[0].nodes() == [0, 1, 2]
    assert grid2x2()[0].nodes() == [0, 1, 2, 3]
    assert trap()[0].nodes() == [0, 1, 2, 3]

def test_coords():
    assert line3()[0].coords(2) == (3.0, 0.0)
    assert grid2x2()[0].coords(3) == (1.0, 1.0)
    assert trap()[0].coords(3) == (1.0, 1.0)

def test_out_edges():
    graph = grid2x2()[0]
    # check reachable nodes v from nodes u
    assert [e.v for e in graph.out_edges(0)] == [1, 2]
    assert [e.v for e in graph.out_edges(1)] == [0, 3]
    assert [e.v for e in graph.out_edges(2)] == [0, 3]
    assert [e.v for e in graph.out_edges(3)] == [1, 2]
    # check starting node u
    for n in graph.nodes():
        for e in graph.out_edges(n):
            assert e.u == n

def test_edge():
    graph = trap()[0]
    # get correct edge info
    e = graph.edge(0, 3)
    assert (e.u, e.v, e.travel_time_s, e.energy_kwh) == (0, 3, 50.0, 0.15)
    # incorrect case
    with pytest.raises(KeyError):
        graph.edge(1, 3)

def test_chargers():
    assert line3()[0].chargers() == [0]
    assert grid2x2()[0].chargers() == [3]
    assert trap()[0].chargers() == [3]

def best(graph, start, goal, field):
    if start == goal:
        return 0.0
    result = float("inf")
    stack = [(start, 0.0, {start})]
    while stack:
        n, cost, visited = stack.pop()
        for e in graph.out_edges(n):
            if e.v in visited:
                continue
            c = cost + getattr(e, field)
            if e.v == goal:
                result = min(result, c)
            else:
                stack.append((e.v, c, visited | {e.v}))
    return result

def test_answers():
    for make in (line3, grid2x2, trap):
        graph, answers = make()
        for (s, g), (time, energy) in answers.items():
            assert abs(best(graph, s, g, "travel_time_s") - time) < 1e-9
            assert abs(best(graph, s, g, "energy_kwh") - energy) < 1e-9
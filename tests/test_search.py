# tests/test_search.py
from math import isclose
from cybercab.search import ucs, ucs_order, astar, rcsp
from tests.fixtures.graph import line3, grid2x2, trap

def check_search(graph, ans):
    for (start, goal), (time_ans, energy_ans) in ans.items():
        fastest_u = ucs(graph, start, goal, cost="time")
        assert isclose(fastest_u.time_s, time_ans)

        cheapest = ucs(graph, start, goal, cost="energy")
        assert isclose(cheapest.energy_kwh, energy_ans)

        fastest_a = astar(graph, start, goal)
        assert isclose(fastest_a.time_s, time_ans)

def test_ucs_order_search():
    graph, _ = grid2x2()
    assert ucs_order(graph, 0, 120) == [(0, 0), (1, 50), (2, 100)]

def test_answers():
    graph, ans = line3()
    check_search(graph, ans)

    graph, ans = grid2x2()
    check_search(graph, ans)

    graph, ans = trap()
    check_search(graph, ans)

def test_rcsp():
    graph, _ = trap()
    path = rcsp(graph, 0, 2, 0.2)
    assert path.time_s == 200
    assert isclose(path.energy_kwh, 0.2)
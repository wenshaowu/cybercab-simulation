
# tests/test_policies.py
from cybercab.types import NodeLoc, EdgeLoc, Cab, CabStatus, Station, Passenger, PassStatus, Event, EventType
from cybercab.policies import is_feasible, should_charge, energy_to_charger, fleet_charging, estimate, legs, greedy_pick, make_domains, pick_station, reposition_target, decide, csp_assign
from cybercab.decisions import Assign, Charge, Reposition
from cybercab.world import World, nearest_charger, all_pairs, passenger_streets, node_arrival_rates
from tests.fixtures.graph import grid2x2
from math import isclose
from cybercab.config import load_config
import json

def test_is_feasible_example():
    assert is_feasible(1.0, 0.3, 0.4, 0.2, 0.1, "aware") == True
    assert is_feasible(0.99, 0.3, 0.4, 0.2, 0.1, "aware") == False

def test_is_feasible_inf():
    assert is_feasible(1.0, float("inf"), 0.4, 0.2, 0.1, "aware") == False

def test_should_charge_example():
    assert should_charge(0.15, "reactive", 0.2, 0.8, False) == (True, 1.0)
    assert should_charge(0.5, "reactive", 0.2, 0.8, False) == (False, 0.0)
    assert should_charge(0.5, "proactive", 0.2, 0.8, True) == (True, 0.8)

def grid_world():
    graph, answers = grid2x2()
    streets, rates = passenger_streets(graph)
    dest_weights = [e.length_mi for e in streets]
    return World(graph, streets, rates, dest_weights, [Station(c, c, 22, 2) for c in graph.chargers()], nearest_charger(graph), all_pairs(graph), node_arrival_rates(graph))

def test_energy_to_charger_node():
    world = grid_world()
    assert energy_to_charger(world, NodeLoc(0)) == 0.2

def test_energy_to_charger_street():
    world = grid_world()
    assert energy_to_charger(world, EdgeLoc(1, 3, 0.4)) == 0.06

def make_cab(id, battery_kwh):
    return Cab(id, battery_kwh, 1.0, CabStatus.idle, NodeLoc(0), 0, [], None, None, 0, 0, 0)

def test_fleet_charging_example():
    wanting = [make_cab(0, 0.15), make_cab(1, 0.05), make_cab(2, 0.18), make_cab(3, 0.12), make_cab(4, 0.19)]
    chosen = fleet_charging(wanting, 2, 0.1)
    assert [c.id for c in chosen] == [1, 3]

def test_fleet_charging_hard_low():
    wanting = [make_cab(0, 0.15), make_cab(1, 0.05), make_cab(2, 0.08)]
    chosen = fleet_charging(wanting, 0, 0.1)
    assert [c.id for c in chosen] == [1, 2]

def test_estimate():
    world = grid_world()

    time, energy = estimate(world, NodeLoc(0), NodeLoc(3))
    assert isclose(time, 150.0)
    assert isclose(energy, 0.2)

    time, energy = estimate(world, NodeLoc(0), EdgeLoc(1, 3, 0.4))
    assert isclose(time, 90.0)
    assert isclose(energy, 0.14)

    time, energy = estimate(world, EdgeLoc(1, 3, 0.2), EdgeLoc(1, 3, 0.7))
    assert isclose(time, 50.0)
    assert isclose(energy, 0.05)

def test_legs():
    world = grid_world()
    cab = make_cab(0, 1.0)
    p = Passenger(0, 0, EdgeLoc(1, 3, 0.4), NodeLoc(2), 300, PassStatus.waiting, None, None, None)

    pickup_time, to_pickup, trip, to_charger = legs(cab, p, world)

    assert isclose(pickup_time, 90.0)
    assert isclose(to_pickup, 0.14)
    assert isclose(trip, 0.16)
    assert isclose(to_charger, 0.1)

def test_greedy_pick():
    world = grid_world()
    cab0 = make_cab(0, 0.3)
    cab1 = make_cab(1, 0.8)
    cab1.loc = NodeLoc(3)
    cabs = [cab0, cab1]

    p = Passenger(0, 0, NodeLoc(1), NodeLoc(2), 300, PassStatus.waiting, None, None, None)

    with open("samples/request.json") as f:
        config = load_config(json.load(f))

    config.margin_kwh = 0.05
    config.feasibility = "aware"

    assert greedy_pick(p, cabs, 0, world, config) == cab1
    assert greedy_pick(p, [cab0], 0, world, config) is None

    config.feasibility = "unaware"
    assert greedy_pick(p, cabs, 0, world, config) == cab0

def test_pick_station():
    world = grid_world()
    world.stations = [Station(1, 1, 22, 2), Station(3, 3, 22, 2)]
    cab = make_cab(0, 0.3)

    with open("samples/request.json") as f:
        config = load_config(json.load(f))

    config.battery_kwh = 1.0

    assert pick_station(cab, world, {1: 0, 3: 0}, config) == 1
    assert pick_station(cab, world, {1: 3, 3: 0}, config) == 3

def test_reposition_target():
    world = grid_world()
    cab = make_cab(0, 1.0)

    with open("samples/request.json") as f:
        config = load_config(json.load(f))

    config.forecast_s = 100.0
    config.horizon_s = 200.0

    world.node_rates = {0: 0.01, 1: 0.03, 2: 0.03, 3: 0.05}

    config.scope = "per_cab"
    assert reposition_target(cab, world, {}, config) == 3

    config.scope = "fleet"
    assert reposition_target(cab, world, {0: 2, 1: 2, 3: 5}, config) == 2


def test_decide():
    world = grid_world()

    cab0 = make_cab(0, 0.15)
    cab0.loc = NodeLoc(3)

    cab1 = make_cab(1, 1.0)
    cab1.loc = NodeLoc(1)
    cab1.status = CabStatus.repositioning
    cab1.route = [(world.graph.edge(1, 3), 1.0)]

    cab2 = make_cab(2, 1.0)

    cabs = [cab0, cab1, cab2]
    p = Passenger(0, 0, NodeLoc(1), NodeLoc(2), 300, PassStatus.waiting, None, None, None)

    with open("samples/request.json") as f:
        config = load_config(json.load(f))

    config.dispatch = "greedy"
    config.feasibility = "aware"
    config.charging = "reactive"
    config.scope = "fleet"
    config.low_frac = 0.2
    config.margin_kwh = 0.05
    config.forecast_s = 100.0
    config.horizon_s = 200.0

    world.node_rates = {0: 0.0, 1: 0.0, 2: 0.005, 3: 0.01}

    trigger = Event(10, EventType.standby_timeout, 2, {"cab": 2})
    actions = decide(trigger, 10, cabs, [p], world, config, {3: 0})

    assert actions == [Charge(0, 3, 1.0), Assign(1, 0), Reposition(2, 3)]


def test_make_domains():
    world = grid_world()
    cab0 = make_cab(0, 0.3)
    cab1 = make_cab(1, 0.8)
    cab1.loc = NodeLoc(3)

    p = Passenger(0, 0, NodeLoc(1), NodeLoc(2), 300, PassStatus.waiting, None, None, None)

    with open("samples/request.json") as f:
        config = load_config(json.load(f))

    config.margin_kwh = 0.05
    config.feasibility = "aware"

    domains = make_domains([p], [cab0, cab1], 0, world, config)

    assert domains == {0: [(1, 100.0)]}


def test_csp_assign():
    world = grid_world()

    cab0 = make_cab(0, 0.8)
    cab0.loc = NodeLoc(1)
    cab1 = make_cab(1, 0.3)

    p0 = Passenger(0, 0, NodeLoc(1), NodeLoc(3), 300, PassStatus.waiting, None, None, None)
    p1 = Passenger(1, 0, NodeLoc(3), NodeLoc(0), 300, PassStatus.waiting, None, None, None)

    with open("samples/request.json") as f:
        config = load_config(json.load(f))

    config.feasibility = "aware"
    config.margin_kwh = 0.05

    assignment = csp_assign([p0, p1], [cab0, cab1], 0, world, config)

    assert assignment == {0: 1, 1: 0}
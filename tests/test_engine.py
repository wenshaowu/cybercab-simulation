# tests/test_engine.py
from cybercab.types import Event, EventType, Edge, Passenger, PassStatus, NodeLoc, EdgeLoc, Cab, CabStatus, Station
from cybercab.engine import Engine, drive_step, StationQueue, charge_time, update_passenger, scan_leg, split_leg
from cybercab.world import World, nearest_charger, all_pairs, passenger_streets, node_arrival_rates
from cybercab.config import load_config
from cybercab.decisions import Assign, Reposition
from cybercab.path import make_route
from cybercab import search
from tests.fixtures.graph import grid2x2
import json

def test_queue_same_time():
    engine = make_engine([])
    engine.push(Event(300, EventType.passenger_arrival, 0, {}))
    engine.push(Event(300, EventType.cab_arrived, 0, {}))
    assert engine.pop().kind == EventType.cab_arrived
    assert engine.pop().kind == EventType.passenger_arrival
    assert engine.pop() == None

def test_queue_time_first():
    engine = make_engine([])
    engine.push(Event(500, EventType.dropoff, 0, {}))
    engine.push(Event(100, EventType.dispatch_tick, 0, {}))
    assert engine.pop().t == 100
    assert engine.pop().t == 500

def test_drive_step_deplete():
    edge = Edge(0, 1, 1.0, 30.0, 120.0, 0.15, 0.0)
    assert drive_step(0.075, edge, 1.0, 0) == ("deplete", 60, 0.5)

def test_drive_step_exact():
    edge = Edge(0, 1, 1.0, 30.0, 120.0, 0.15, 0.0)
    assert drive_step(0.15, edge, 1.0, 0) == ("arrive", 120, 0.0)

def test_station_queue_example():
    queue = StationQueue(2)
    assert queue.arrive(1) == True
    assert queue.arrive(2) == True
    assert queue.arrive(3) == False
    assert queue.size() == 3
    assert queue.finish(1) == 3
    assert queue.finish(2) == None
    assert queue.size() == 1

def test_charge_time_example():
    assert round(charge_time(1.2, 6.0, 1.0, 22)) == 785

def test_charge_time_above_target():
    assert charge_time(5.0, 6.0, 0.5, 22) == 0

def test_update_passenger_timeout_after_pickup():
    p = Passenger(0, 10, NodeLoc(0), NodeLoc(2), 310, PassStatus.waiting, None, None, None)
    update_passenger(p, "assign", 10, 0)
    assert p.status == PassStatus.assigned
    assert p.cab == 0
    update_passenger(p, "pickup", 110)
    assert p.status == PassStatus.riding
    assert p.t_pickup == 110
    update_passenger(p, "timeout", 310)
    assert p.status == PassStatus.riding


def leg_example():
    graph, answers = grid2x2()
    steps = [(graph.edge(3, 1), 0.4), (graph.edge(1, 0), 1.0)]
    return EdgeLoc(1, 3, 0.4), steps

def test_scan_leg_arrive():
    start, steps = leg_example()
    result, t, loc, battery = scan_leg(start, steps, 1.0, 0)
    assert result == "arrive"
    assert t == 90
    assert loc == NodeLoc(0)
    assert round(battery, 9) == 0.86

def test_scan_leg_deplete():
    start, steps = leg_example()
    assert scan_leg(start, steps, 0.07, 0) == ("deplete", 55, EdgeLoc(0, 1, 0.7), 0)

def test_split_leg_middle():
    start, steps = leg_example()
    driven, left, loc, battery = split_leg(start, steps, 1.0, 0, 65)
    assert [mi for edge, mi in driven] == [0.4, 0.5]
    assert [mi for edge, mi in left] == [0.5]
    assert loc == EdgeLoc(0, 1, 0.5)
    assert round(battery, 9) == 0.91

def test_split_leg_then_scan():
    start, steps = leg_example()
    driven, left, loc, battery = split_leg(start, steps, 1.0, 0, 65)
    result, t, end, battery = scan_leg(loc, left, battery, 65)
    assert t == 90
    assert end == NodeLoc(0)

def moving_cab():
    start, steps = leg_example()
    return Cab(0, 1.0, 1.0, CabStatus.repositioning, start, 90, steps, None, None, 0, 0, 0)

def test_settle_middle():
    cab = moving_cab()
    engine = make_engine([cab])
    engine.now = 65
    engine.settle(cab)
    assert cab.loc == EdgeLoc(0, 1, 0.5)
    assert round(cab.battery_kwh, 9) == 0.91
    assert [mi for edge, mi in cab.route] == [0.5]
    assert cab.leg_start == 65
    assert cab.available_at == 90
    assert len(engine.log) == 1
    assert engine.log[0].kind == EventType.cab_moved
    assert round(engine.log[0].data["mi"], 9) == 0.9

def test_is_outdated():
    cab = moving_cab()
    engine = make_engine([cab])
    assert engine.is_outdated(Event(90, EventType.cab_arrived, 0, {})) == False
    cab.available_at = 48
    assert engine.is_outdated(Event(90, EventType.cab_arrived, 0, {})) == True



def make_engine(cabs, rate=0.0):
    graph, answers = grid2x2()
    streets, rates = passenger_streets(graph)
    street_rate = [rate for e in streets]
    dest_weights = [e.length_mi for e in streets]
    world = World(graph, streets, street_rate, dest_weights, [Station(c, c, 22, 1) for c in graph.chargers()],
                  nearest_charger(graph), all_pairs(graph), node_arrival_rates(graph))
    config = load_config(json.load(open("samples/request.json")))
    config.end_time_s = 3600
    return Engine(world, cabs, config)

def test_start_and_finish_leg():
    cab = moving_cab()
    engine = make_engine([cab])
    engine.start_leg(cab, cab.route, CabStatus.to_pickup)
    assert cab.available_at == 90
    event = engine.pop()
    assert event.kind == EventType.cab_arrived
    engine.now = event.t
    assert engine.is_outdated(event) == False
    engine.finish_leg(cab)
    assert cab.loc == NodeLoc(0)
    assert round(cab.battery_kwh, 9) == 0.86
    assert cab.route == []
    assert round(engine.log[0].data["mi"], 9) == 1.4

def test_start_leg_deplete():
    cab = moving_cab()
    cab.battery_kwh = 0.07
    engine = make_engine([cab])
    engine.start_leg(cab, cab.route, CabStatus.repositioning)
    event = engine.pop()
    assert event.kind == EventType.cab_depleted
    assert event.t == 55

def test_stop_midway():
    cab = moving_cab()
    engine = make_engine([cab])
    engine.start_leg(cab, cab.route, CabStatus.to_pickup)
    engine.now = 65
    engine.stop(cab)
    assert cab.loc == EdgeLoc(0, 1, 0.5)
    assert cab.available_at == 65
    assert engine.is_outdated(engine.pop()) == True

def test_station_queue_in_engine():
    a = Cab(0, 0.0, 1.0, CabStatus.to_charger, NodeLoc(3), 0, [], None, 3, 1.0, 0, 0)
    b = Cab(1, 0.5, 1.0, CabStatus.to_charger, NodeLoc(3), 0, [], None, 3, 1.0, 0, 0)
    engine = make_engine([a, b])
    engine.station_arrive(a)
    engine.station_arrive(b)
    assert a.status == CabStatus.charging
    assert b.status == CabStatus.charging
    event = engine.pop()
    assert event.kind == EventType.charge_complete
    assert event.entity == 0
    assert engine.pop() == None
    engine.now = event.t
    engine.charge_done(a)
    assert a.status == CabStatus.idle
    assert a.battery_kwh == 1.0
    assert engine.log[0].data["started"] == [1]

def test_standby_ok():
    cab = moving_cab()
    engine = make_engine([cab])
    engine.set_idle(cab)
    limit = engine.config.max_standby_s
    engine.now = limit / 2
    assert engine.standby_ok(cab) == False
    engine.now = limit
    assert engine.standby_ok(cab) == True

def test_initialize_queue_zero_rate():
    engine = make_engine([])
    engine.initialize_queue()
    assert engine.pop() == None

def test_initialize_queue_one_per_street():
    engine = make_engine([], 0.01)
    engine.initialize_queue()
    streets = []
    event = engine.pop()
    while event != None:
        assert event.kind == EventType.passenger_arrival
        streets.append(event.data["street"])
        event = engine.pop()
    assert sorted(streets) == [0, 1, 2, 3]

def test_on_arrival_makes_next():
    engine = make_engine([], 0.01)
    engine.initialize_queue()
    event = engine.pop()
    engine.now = event.t
    p = engine.on_arrival(event)
    assert p.id == 0
    assert p.status == PassStatus.waiting
    assert engine.passengers[0] == p
    kinds = []
    next_event = engine.pop()
    while next_event != None:
        if next_event.data.get("street") == event.data["street"]:
            kinds.append(next_event.kind)
        if next_event.kind == EventType.request_timeout:
            assert next_event.t == p.deadline
        next_event = engine.pop()
    assert EventType.passenger_arrival in kinds
    assert engine.log[0].data == {"street": event.data["street"], "passenger": 0}

def test_on_arrival_no_patience():
    engine = make_engine([], 0.01)
    engine.config.patience_s = None
    engine.config.end_time_s = 1
    engine.push(Event(0.5, EventType.passenger_arrival, 0, {"street": 0}))
    event = engine.pop()
    engine.now = event.t
    p = engine.on_arrival(event)
    assert p.deadline == float("inf")
    next_event = engine.pop()
    while next_event != None:
        assert next_event.kind != EventType.request_timeout
        next_event = engine.pop()

def test_add_passenger():
    engine = make_engine([], 0.01)
    p = Passenger(7, 10, EdgeLoc(1, 3, 0.5), NodeLoc(2), 310, PassStatus.waiting, None, None, None)
    engine.initialize_queue([p])
    event = engine.pop()
    assert event.t == 10
    assert event.data == {"passenger": 7}
    assert engine.pop() == None
    engine.now = event.t
    assert engine.on_arrival(event) == p
    timeout = engine.pop()
    assert timeout.kind == EventType.request_timeout
    assert timeout.t == 310


def test_apply(monkeypatch):
    cab = Cab(0, 1.0, 1.0, CabStatus.idle, NodeLoc(0), 0, [], None, None, 0, 0, 0)
    engine = make_engine([cab])
    engine.config.search = "ucs"

    edge = engine.world.graph.edge(0, 1)
    route = make_route([(edge, 1.0)])

    # use known route for test
    monkeypatch.setattr(search, "make_search", lambda config: None, raising=False)
    monkeypatch.setattr(search, "route_between", lambda *args: route, raising=False)

    engine.apply([Reposition(0, 1)])

    assert cab.status == CabStatus.repositioning
    assert cab.available_at == 50
    assert engine.pop().kind == EventType.cab_arrived

def test_decide_and_apply():
    cab = moving_cab()
    engine = make_engine([cab])
    engine.now = 65

    engine.config.dispatch = "greedy"
    engine.config.feasibility = "unaware"

    p = Passenger(0, 65, NodeLoc(1), NodeLoc(3), 365, PassStatus.waiting, None, None, None)
    engine.passengers[p.id] = p

    # save action without using
    actions = []
    engine.apply = actions.extend

    trigger = Event(65, EventType.passenger_arrival, p.id, {"passenger": p.id})
    engine.decide_and_apply(trigger)

    assert cab.loc == EdgeLoc(0, 1, 0.5)
    assert actions == [Assign(0, 0)]


def test_on_pickup(monkeypatch):
    cab = Cab(0, 1.0, 1.0, CabStatus.to_pickup, NodeLoc(1), 0, [], 0, None, 0, 0, 0)
    engine = make_engine([cab])
    engine.config.search = "ucs"

    p = Passenger(0, 0, NodeLoc(1), NodeLoc(3), 300, PassStatus.assigned, 0, None, None)
    engine.passengers[p.id] = p

    edge = engine.world.graph.edge(1, 3)
    route = make_route([(edge, 1.0)])

    # use known route for test
    monkeypatch.setattr(search, "make_search", lambda config: None, raising=False)
    monkeypatch.setattr(search, "route_between", lambda *args: route, raising=False)

    event = Event(0, EventType.cab_arrived, 0, {"cab": 0, "status": CabStatus.to_pickup})
    engine.on_pickup(cab, event)

    assert cab.status == CabStatus.occupied
    assert p.status == PassStatus.riding
    assert p.t_pickup == 0
    assert cab.available_at == 100
    assert engine.log[0].kind == EventType.pickup


def test_on_dropoff():
    cab = Cab(0, 0.9, 1.0, CabStatus.occupied, NodeLoc(3), 100, [], 0, None, 0, 0, 0)
    engine = make_engine([cab])
    engine.now = 100

    p = Passenger(0, 0, NodeLoc(1), NodeLoc(3), 300, PassStatus.riding, 0, 0, None)
    engine.passengers[p.id] = p

    event = engine.on_dropoff(cab, 1.0)

    assert cab.status == CabStatus.idle
    assert cab.passenger == None
    assert p.status == PassStatus.completed
    assert p.t_dropoff == 100
    assert event.kind == EventType.dropoff
    assert event.data["trip_mi"] == 1.0
    assert engine.log[0] == event


def test_handle():
    engine = make_engine([])

    p = Passenger(0, 10, NodeLoc(0), NodeLoc(1), 310, PassStatus.waiting, None, None, None)
    engine.add_passenger(p)

    event = engine.pop()
    engine.now = event.t
    engine.handle(event)

    assert engine.log[0].kind == EventType.passenger_arrival
    assert engine.pop().kind == EventType.request_timeout


def test_run():
    engine = make_engine([])
    engine.config.end_time_s = 100

    log = engine.run([])

    assert log == []
    assert engine.now == 100
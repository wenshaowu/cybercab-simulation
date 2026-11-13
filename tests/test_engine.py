# tests/test_engine.py
from cybercab.types import Event, EventType, Edge, Passenger, PassStatus, NodeLoc, EdgeLoc, Cab, CabStatus
from cybercab.engine import Engine, drive_step, StationQueue, charge_time, update_passenger, scan_leg, split_leg
from tests.fixtures.graph import grid2x2

def test_queue_same_time():
    engine = Engine(None, [], None)
    engine.push(Event(300, EventType.passenger_arrival, 0, {}))
    engine.push(Event(300, EventType.cab_arrived, 0, {}))
    assert engine.pop().kind == EventType.cab_arrived
    assert engine.pop().kind == EventType.passenger_arrival
    assert engine.pop() == None

def test_queue_time_first():
    engine = Engine(None, [], None)
    engine.push(Event(500, EventType.dropoff, 0, {}))
    engine.push(Event(100, EventType.dispatch_tick, 0, {}))
    assert engine.pop().t == 100
    assert engine.pop().t == 500

def test_drive_step_deplete():
    edge = Edge(0, 1, 1.0, 1.0, 120.0, 0.15, 0.0)
    assert drive_step(0.075, edge, 1.0, 0) == ("deplete", 60, 0.5)

def test_drive_step_exact():
    edge = Edge(0, 1, 1.0, 1.0, 120.0, 0.15, 0.0)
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
    assert [km for edge, km in driven] == [0.4, 0.5]
    assert [km for edge, km in left] == [0.5]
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
    engine = Engine(None, [cab], None)
    engine.now = 65
    engine.settle(cab)
    assert cab.loc == EdgeLoc(0, 1, 0.5)
    assert round(cab.battery_kwh, 9) == 0.91
    assert [km for edge, km in cab.route] == [0.5]
    assert cab.leg_start == 65
    assert cab.available_at == 90
    assert len(engine.log) == 1
    assert engine.log[0].kind == EventType.cab_moved
    assert round(engine.log[0].data["km"], 9) == 0.9

def test_is_outdated():
    cab = moving_cab()
    engine = Engine(None, [cab], None)
    assert engine.is_outdated(Event(90, EventType.cab_arrived, 0, {})) == False
    cab.available_at = 48
    assert engine.is_outdated(Event(90, EventType.cab_arrived, 0, {})) == True
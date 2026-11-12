# tests/test_engine.py
from cybercab.types import Event, EventType, Edge
from cybercab.engine import Engine, drive_step

def test_queue_same_time():
    engine = Engine(None, [], None)
    engine.push(Event(300, EventType.passenger_arrival, 0, {}))
    engine.push(Event(300, EventType.cab_reached_node, 0, {}))
    assert engine.pop().kind == EventType.cab_reached_node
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


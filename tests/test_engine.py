# tests/test_engine.py
from cybercab.types import Event, EventType
from cybercab.engine import Engine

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

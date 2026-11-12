# cybercab/engine.py
import heapq
from cybercab.types import Event, EVENT_PRIORITY, Edge
from cybercab.path import step_cost

class Engine:
    def __init__(self, world, cabs, config):
        self.world = world
        self.config = config
        self.now = 0.0
        self.heap = []
        self.counter = 0
        self.log = []

    def push(self, event: Event):
        heapq.heappush(self.heap, (event.t, EVENT_PRIORITY.index(event.kind), self.counter, event))
        self.counter += 1

    def pop(self) -> Event | None:
        if not self.heap:
            return None
        _, _, _, event = heapq.heappop(self.heap)
        return event

def drive_step(battery_kwh: float, edge: Edge, km: float, now: float) -> tuple[str, float, float]:
    t, e = step_cost(edge, km)
    if battery_kwh >= e:
        return ("arrive", now + t, battery_kwh - e)
    f = battery_kwh / e
    return ("deplete", now + f * t, f * km)
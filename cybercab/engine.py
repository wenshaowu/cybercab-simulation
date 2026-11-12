# cybercab/engine.py
import heapq
from cybercab.types import Event, EVENT_PRIORITY, Edge, Passenger, PassStatus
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


class StationQueue:
    def __init__(self, slots: int):
        self.slots = slots
        self.charging = []
        self.waiting = []

    def arrive(self, cab_id) -> bool:
        if len(self.charging) < self.slots:
            self.charging.append(cab_id)
            return True
        self.waiting.append(cab_id)
        return False

    def finish(self, cab_id) -> int | None:

        self.charging.remove(cab_id)
        if self.waiting:
            next_cab = self.waiting.pop(0)
            self.charging.append(next_cab)
            return next_cab
        return None

    def size(self) -> int:
        return len(self.charging) + len(self.waiting)

def charge_time(battery_kwh, capacity_kwh, target_frac, power_kw) -> float:
    to_charge = max(0, target_frac * capacity_kwh - battery_kwh)
    return to_charge / power_kw * 3600


def update_passenger(p: Passenger, kind: str, now: float, cab_id: int | None = None):
    if kind == "assign" and p.status == PassStatus.waiting:
        p.status = PassStatus.assigned
        p.cab = cab_id
    elif kind == "unassign" and p.status == PassStatus.assigned:
        p.status = PassStatus.waiting
        p.cab = None
    elif kind == "pickup" and p.status == PassStatus.assigned:
        p.status = PassStatus.riding
        p.t_pickup = now
    elif kind == "dropoff" and p.status == PassStatus.riding:
        p.status = PassStatus.completed
        p.t_dropoff = now
    elif kind == "timeout" and (p.status == PassStatus.waiting or p.status == PassStatus.assigned):
        p.status = PassStatus.cancelled
    elif kind == "fail" and p.status == PassStatus.riding:
        p.status = PassStatus.failed
    else:
        pass
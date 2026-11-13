# cybercab/engine.py
import heapq
from cybercab.types import Event, EVENT_PRIORITY, Edge, EventType, Passenger, PassStatus, Location, NodeLoc, Cab, CabStatus
from cybercab.path import step_cost, step_end

class Engine:
    def __init__(self, world, cabs, config):
        self.world = world
        self.passengers = {p.id: p for p in world.passengers}
        self.stations = {s.id: s for s in world.stations}
        self.queues = {s.id: StationQueue(s.slots) for s in world.stations}
        self.cabs = {c.id: c for c in cabs}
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

    def is_outdated(self, event: Event) -> bool:
        return event.t != self.cabs[event.entity].available_at

    def settle(self, cab: Cab):
        if not cab.route or self.now <= cab.leg_start:
            return

        driven, left, loc, battery = split_leg(cab.loc, cab.route, cab.battery_kwh, cab.leg_start, self.now)
        km = sum(km for _, km in driven)
        log_event = Event(self.now, EventType.cab_moved, cab.id, {
            "cab": cab.id, "status": cab.status, "start_t": cab.leg_start,
            "start_loc": cab.loc, "end_loc": loc, "steps": driven, "km": km, "battery": battery})
        self.log.append(log_event)
        
        cab.loc = loc
        cab.battery_kwh = battery
        cab.route = left
        cab.leg_start = self.now
    
    def start_leg(self, cab: Cab, steps, status: CabStatus):
        cab.route = steps
        cab.leg_start = self.now
        cab.status = status
        result, t, loc, battery = scan_leg(cab.loc, steps, cab.battery_kwh, self.now)
        cab.available_at = t
        if result == "arrive":
            self.push(Event(t, EventType.cab_arrived, cab.id, {"cab": cab.id, "status": status}))
        elif result == "deplete":
            self.push(Event(t, EventType.cab_depleted, cab.id, {"cab": cab.id, "status": status, "passenger": cab.passenger}))
        else:
            pass

    def finish_leg(self, cab: Cab):
        self.settle(cab)
        cab.route = []

    def stop(self, cab: Cab):
        self.settle(cab)
        cab.route = []
        cab.available_at = self.now

    def set_idle(self, cab: Cab):
        cab.status = CabStatus.idle
        cab.idle_since = self.now
        cab.available_at = self.now
        cab.route = []
        self.push(Event(self.now + self.config.max_standby_s, EventType.standby_timeout, cab.id, {"cab": cab.id}))

    def station_arrive(self, cab: Cab):
        s = cab.station
        started = self.queues[s].arrive(cab.id)
        cab.status = CabStatus.charging
        if started:
            seconds = charge_time(cab.battery_kwh, cab.capacity_kwh, cab.charge_target, self.stations[s].power_kw)
            self.push(Event(self.now + seconds, EventType.charge_complete, cab.id, {"cab": cab.id, "station": s}))
        else:
            pass

    def charge_done(self, cab: Cab):
        s = cab.station
        cab.battery_kwh = cab.charge_target * cab.capacity_kwh
        next_cab = self.queues[s].finish(cab.id)
        if next_cab is not None:
            n = self.cabs[next_cab]
            seconds = charge_time(n.battery_kwh, n.capacity_kwh, n.charge_target, self.stations[s].power_kw)
            self.push(Event(self.now + seconds, EventType.charge_complete, n.id, {"cab": n.id, "station": s}))
        log_event = Event(self.now, EventType.charge_complete, cab.id, 
                          {"cab": cab.id, "station": s, "battery": cab.battery_kwh,
                           "started": [next_cab] if next_cab is not None else []})
        self.log.append(log_event)
        cab.station = None
        self.set_idle(cab)

    def standby_ok(self, cab: Cab) -> bool:
        return cab.status == CabStatus.idle and self.now - cab.idle_since >= self.config.max_standby_s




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


def start_offset(edge: Edge, loc: Location) -> float:
    if isinstance(loc, NodeLoc):
        return 0.0

    if edge.u == loc.u:
        return loc.s_km
    return edge.length_km - loc.s_km

def scan_leg(start_loc: Location, steps, battery_kwh: float, start_t: float) -> tuple[str, float, Location, float]:
    if not steps:
        return ("arrive", start_t, start_loc, battery_kwh)

    t = start_t
    battery = battery_kwh
    loc = start_loc
    offset = start_offset(steps[0][0], start_loc)

    for edge, km in steps:
        result, a, b = drive_step(battery, edge, km, t)
        if result == "deplete":
            return ("deplete", a, step_end(edge, offset + b), 0)
        t = a
        battery = b
        loc = step_end(edge, offset + km)
        offset = 0

    return ("arrive", t, loc, battery)

def split_leg(start_loc: Location, steps, battery_kwh: float, start_t: float, now: float) -> tuple[list, list, Location, float]:
    driven = []
    left = []
    t = start_t
    battery = battery_kwh
    loc = start_loc

    if not steps:
        return (driven, left, loc, battery)

    offset = start_offset(steps[0][0], start_loc)
    for i in range(len(steps)):
        edge, km = steps[i]
        step_t, step_e = step_cost(edge, km)
        if t + step_t <= now:
            driven.append((edge, km))
            t += step_t
            battery -= step_e
            loc = step_end(edge, offset + km)
            offset = 0
        else:
            d = km * (now - t) / step_t
            if d > 0:
                driven.append((edge, d))
                battery -= step_cost(edge, d)[1]
                loc = step_end(edge, offset + d)
            left.append((edge, km - d))
            left.extend(steps[i + 1:])
            break

    return (driven, left, loc, battery)
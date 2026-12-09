# cybercab/engine.py
import heapq
import random
from cybercab.types import Event, EVENT_PRIORITY, Edge, EventType, Passenger, PassStatus, Location, NodeLoc, Cab, CabStatus
from cybercab.path import step_cost, step_end, location_xy
from cybercab.world import next_arrival, make_passenger
from cybercab.policies import decide
from cybercab.decisions import Action, Assign, Charge, Reposition
from cybercab import search

class Engine:
    def __init__(self, world, cabs, config):
        self.world = world
        self.passengers = {}
        self.stations = {s.id: s for s in world.stations}
        self.queues = {s.id: StationQueue(s.slots) for s in world.stations}
        self.cabs = {c.id: c for c in cabs}
        self.config = config
        self.now = 0.0
        self.heap = []
        self.counter = 0
        self.log = []
        self.state_log = []
        self.rng = random.Random(config.seed)
        self.next_pid = 0

    def record_cab_state(self, cab: Cab, charging_phase=None):
        x, y = location_xy(self.world.graph, cab.loc)
        charge_rate = 0.0

        if charging_phase == "charging":
            station = self.stations[cab.station]
            charge_rate = station.power_kw / cab.capacity_kwh / 3600

        self.state_log.append({
            "t": self.now,
            "type": "cab_state",
            "cab": cab.id,
            "passenger": cab.passenger,
            "x0": x,
            "y0": y,
            "x1": x,
            "y1": y,
            "arrive_t": self.now,
            "battery_frac": cab.battery_kwh / cab.capacity_kwh,
            "status": cab.status.value,
            "station": cab.station,
            "charging_phase": charging_phase,
            "charge_target": cab.charge_target,
            "charge_rate": charge_rate
        })


    def record_passenger_state(self, p: Passenger):
        x0, y0 = location_xy(self.world.graph, p.origin)
        x1, y1 = location_xy(self.world.graph, p.dest)

        self.state_log.append({
            "t": self.now,
            "type": "passenger_state",
            "cab": p.cab,
            "passenger": p.id,
            "x0": x0,
            "y0": y0,
            "x1": x1,
            "y1": y1,
            "arrive_t": self.now,
            "battery_frac": None,
            "status": p.status.value
        })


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
        mi = sum(mi for _, mi in driven)
        log_event = Event(self.now, EventType.cab_moved, cab.id, {
            "cab": cab.id, "status": cab.status, "start_t": cab.leg_start,
            "start_loc": cab.loc, "end_loc": loc, "steps": driven, "mi": mi, "battery": battery})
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

        self.record_cab_state(cab)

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
        self.record_cab_state(cab)

    def station_arrive(self, cab: Cab):
        s = cab.station
        started = self.queues[s].arrive(cab.id)
        cab.status = CabStatus.charging
        if started:
            seconds = charge_time(cab.battery_kwh, cab.capacity_kwh, cab.charge_target, self.stations[s].power_kw)
            self.push(Event(self.now + seconds, EventType.charge_complete, cab.id, {"cab": cab.id, "station": s}))
            self.record_cab_state(cab, "charging")
        else:
            self.record_cab_state(cab, "waiting")

    def charge_done(self, cab: Cab):
        s = cab.station
        cab.battery_kwh = cab.charge_target * cab.capacity_kwh
        next_cab = self.queues[s].finish(cab.id)
        if next_cab is not None:
            n = self.cabs[next_cab]
            seconds = charge_time(n.battery_kwh, n.capacity_kwh, n.charge_target, self.stations[s].power_kw)
            self.push(Event(self.now + seconds, EventType.charge_complete, n.id, {"cab": n.id, "station": s}))
            self.record_cab_state(n, "charging")
        log_event = Event(self.now, EventType.charge_complete, cab.id, 
                          {"cab": cab.id, "station": s, "battery": cab.battery_kwh, "since": cab.available_at,
                           "started": [next_cab] if next_cab is not None else []})
        self.log.append(log_event)
        cab.station = None
        self.set_idle(cab)

    def standby_ok(self, cab: Cab) -> bool:
        return cab.status == CabStatus.idle and self.now - cab.idle_since >= self.config.max_standby_s

    def on_depleted(self, cab: Cab):
        before = cab.status
        self.finish_leg(cab)
        cab.battery_kwh = 0
        cab.status = CabStatus.depleted
        log_event = Event(self.now, EventType.cab_depleted, cab.id, {"cab": cab.id, "status": before, "passenger": cab.passenger, "loc": cab.loc})
        self.log.append(log_event)
        if cab.passenger is not None:
            p = self.passengers[cab.passenger]
            if before == CabStatus.occupied:
                update_passenger(p, "fail", self.now)
            elif before == CabStatus.to_pickup:
                update_passenger(p, "unassign", self.now)
            self.record_passenger_state(p)
            cab.passenger = None

        self.record_cab_state(cab)

    def on_pickup(self, cab: Cab, trigger: Event):
        p = self.passengers[cab.passenger]

        # passenger already cancelled
        if p.status == PassStatus.cancelled:
            cab.passenger = None
            self.set_idle(cab)
            self.decide_and_apply(trigger)
            return

        # set energy budget for rcsp
        budget = None
        if self.config.search == "rcsp":
            budget = cab.battery_kwh

        # calculate route to passenger destination
        graph = self.world.graph
        search_func = search.make_search(self.config)
        route = search.route_between(graph, cab.loc, p.dest, search_func, budget)

        if route is None:
            update_passenger(p, "unassign", self.now)
            self.record_passenger_state(p)
            cab.passenger = None
            self.set_idle(cab)
            return

        # update passenger status and log pickup event
        update_passenger(p, "pickup", self.now)
        log_event = Event(self.now, EventType.pickup, cab.id, {"cab": cab.id, "passenger": p.id})
        self.log.append(log_event)

        self.record_passenger_state(p)

        # start occupied leg
        self.start_leg(cab, route.steps, CabStatus.occupied)

    def on_dropoff(self, cab: Cab, trip_mi: float) -> Event:
        p = self.passengers[cab.passenger]
        update_passenger(p, "dropoff", self.now)
        log_event = Event(self.now, EventType.dropoff, cab.id, {"cab": cab.id, "passenger": p.id, "trip_mi": trip_mi})
        self.log.append(log_event)
        self.record_passenger_state(p)
        cab.passenger = None
        self.set_idle(cab)
        return log_event

    def on_timeout(self, p: Passenger):
        p = self.passengers[p.id]
        if p.status != PassStatus.waiting and p.status != PassStatus.assigned:
            return
        cab_id = p.cab
        update_passenger(p, "timeout", self.now)
        log_event = Event(self.now, EventType.request_timeout, p.id, {"passenger": p.id})
        self.log.append(log_event)
        self.record_passenger_state(p)
        if cab_id is not None:
            cab = self.cabs[cab_id]
            self.stop(cab)
            cab.passenger = None
            self.set_idle(cab)

    def initialize_queue(self, passengers: list[Passenger] | None = None):
        if passengers is None:
            for i in range(len(self.world.streets)):
                rate = self.world.street_rate[i]
                if rate > 0:
                    t = next_arrival(rate, 0, self.rng)
                    if t <= self.config.end_time_s:
                        self.push(Event(t, EventType.passenger_arrival, i, {"street": i}))
        else:
            for p in passengers:
                self.add_passenger(p)
        if self.config.dispatch == "csp":
            t = self.config.batch_window_s
            while t <= self.config.end_time_s:
                self.push(Event(t, EventType.dispatch_tick, 0, {}))
                t += self.config.batch_window_s

    def add_passenger(self, p: Passenger):
        self.passengers[p.id] = p
        self.push(Event(p.t_request, EventType.passenger_arrival, p.id, {"passenger": p.id}))

    def on_arrival(self, event: Event) -> Passenger:
        if "street" in event.data:
            i = event.data["street"]
            p = make_passenger(self.next_pid, self.now, self.world.streets[i], self.config.patience_s, self.world.streets, self.world.dest_weights, self.rng)
            self.next_pid += 1
            self.passengers[p.id] = p
            t = next_arrival(self.world.street_rate[i], self.now, self.rng)
            if t <= self.config.end_time_s:
                self.push(Event(t, EventType.passenger_arrival, i, {"street": i}))
        else:
            i = None
            p = self.passengers[event.data["passenger"]]
        log_event = Event(self.now, EventType.passenger_arrival, p.id, {"street": i, "passenger": p.id})
        self.log.append(log_event)
        self.record_passenger_state(p)
        if p.deadline != float("inf"):
            self.push(Event(p.deadline, EventType.request_timeout, p.id, {"passenger": p.id}))
        return p


    def decide_and_apply(self, trigger: Event):
        cabs = list(self.cabs.values())

        # update current position and battery of reposition cab
        for c in cabs:
            if c.status == CabStatus.repositioning:
                self.settle(c)

        # get passenger waiting at current time
        waiting = []
        for p in self.passengers.values():
            if p.status == PassStatus.waiting and p.t_request <= self.now:
                waiting.append(p)

        # sort passenger by the requested time
        waiting.sort(key=lambda p: p.t_request)

        # get currentqueue size of each charge station
        queue_len = {}
        for station_id, queue in self.queues.items():
            queue_len[station_id] = queue.size()

        # make fianl decision and apply action
        actions = decide(trigger, self.now, cabs, waiting, self.world, self.config, queue_len)
        self.apply(actions)


    def apply(self, actions: list[Action]):
        if not actions:
            return

        graph = self.world.graph
        search_func = search.make_search(self.config)

        # apply each action
        for action in actions:
            cab = self.cabs[action.cab]

            # set energy budget for rcsp
            budget = None
            if self.config.search == "rcsp":
                budget = cab.battery_kwh


            # assign action
            if isinstance(action, Assign):
                p = self.passengers[action.passenger]

                route = search.route_between(graph, cab.loc, p.origin, search_func, budget)

                if route is None:
                    continue

                # update passenger and start pickup leg
                cab.passenger = p.id
                update_passenger(p, "assign", self.now, cab.id)
                self.record_passenger_state(p)
                self.start_leg(cab, route.steps, CabStatus.to_pickup)


            # charge action
            elif isinstance(action, Charge):
                station = self.stations[action.station]
                target = NodeLoc(station.node)

                route = search.route_between(graph, cab.loc, target, search_func, budget)

                if route is None:
                    continue

                # set charge station and target battery level
                cab.station = station.id
                cab.charge_target = action.target_frac
                self.start_leg(cab, route.steps, CabStatus.to_charger)


            # reposition action
            elif isinstance(action, Reposition):
                target = NodeLoc(action.node)

                route = search.route_between(graph, cab.loc, target, search_func, budget)

                if route is None:
                    continue

                self.start_leg(cab, route.steps, CabStatus.repositioning)


    def handle(self, event: Event):

        # passenger arrival event
        if event.kind == EventType.passenger_arrival:
            self.on_arrival(event)
            self.decide_and_apply(event)


        # cab arrived event
        elif event.kind == EventType.cab_arrived:
            cab = self.cabs[event.entity]

            # if outdated, not proceed
            if self.is_outdated(event):
                return

            if event.data["status"] != cab.status:
                return

            # calculate trip distance
            trip_mi = 0.0
            for edge, mi in cab.route:
                trip_mi += mi

            # finish current leg
            self.finish_leg(cab)
            event.data["loc"] = cab.loc
            self.log.append(event)

            # cab arrive at passenger pickup location
            if cab.status == CabStatus.to_pickup:
                self.on_pickup(cab, event)

            # cab arrive at passenger destination
            elif cab.status == CabStatus.occupied:
                trigger = self.on_dropoff(cab, trip_mi)
                self.decide_and_apply(trigger)

            # cab arrive at charge station
            elif cab.status == CabStatus.to_charger:
                self.station_arrive(cab)

            # cab arrive at reposition node
            elif cab.status == CabStatus.repositioning:
                self.set_idle(cab)
                self.decide_and_apply(event)


        # charge complete event
        elif event.kind == EventType.charge_complete:
            cab = self.cabs[event.entity]
            self.charge_done(cab)
            self.decide_and_apply(event)


        # passenger request timeout event
        elif event.kind == EventType.request_timeout:
            p = self.passengers[event.entity]

            if p.status == PassStatus.waiting or p.status == PassStatus.assigned:
                cab_id = p.cab
                self.on_timeout(p)

                # update new decision if cab is released
                if cab_id is not None:
                    self.decide_and_apply(event)


        # cab standby timeout event
        elif event.kind == EventType.standby_timeout:
            cab = self.cabs[event.entity]

            if self.standby_ok(cab):
                self.log.append(event)
                self.decide_and_apply(event)


        # dispatch tick event
        elif event.kind == EventType.dispatch_tick:
            self.log.append(event)
            self.decide_and_apply(event)


        # cab depleted event
        elif event.kind == EventType.cab_depleted:
            cab = self.cabs[event.entity]

            # skip outdated event
            if self.is_outdated(event):
                return

            if event.data["status"] != cab.status:
                return

            self.on_depleted(cab)


    def run(self, passengers: list[Passenger] | None = None) -> list[Event]:

        # initialize event queue
        self.initialize_queue(passengers)

        # initialize cab standby timeout
        for cab in self.cabs.values():
            if cab.status == CabStatus.idle:
                self.set_idle(cab)

        # event loop core
        while True:
            event = self.pop()

            if event is None:
                break

            if event.t > self.config.end_time_s:
                break

            self.now = event.t
            self.handle(event)

        # update moving cab status
        self.now = self.config.end_time_s

        for cab in self.cabs.values():
            if cab.route:
                self.settle(cab)

        return self.log


## end of class Engine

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

## end of class StationQueue

def drive_step(battery_kwh: float, edge: Edge, mi: float, now: float) -> tuple[str, float, float]:
    t, e = step_cost(edge, mi)
    if battery_kwh >= e:
        return ("arrive", now + t, battery_kwh - e)
    f = battery_kwh / e
    return ("deplete", now + f * t, f * mi)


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
        return loc.s_mi
    return edge.length_mi - loc.s_mi

def scan_leg(start_loc: Location, steps, battery_kwh: float, start_t: float) -> tuple[str, float, Location, float]:
    if not steps:
        return ("arrive", start_t, start_loc, battery_kwh)

    t = start_t
    battery = battery_kwh
    loc = start_loc
    offset = start_offset(steps[0][0], start_loc)

    for edge, mi in steps:
        result, a, b = drive_step(battery, edge, mi, t)
        if result == "deplete":
            return ("deplete", a, step_end(edge, offset + b), 0)
        t = a
        battery = b
        loc = step_end(edge, offset + mi)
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
        edge, mi = steps[i]
        step_t, step_e = step_cost(edge, mi)
        if t + step_t <= now:
            driven.append((edge, mi))
            t += step_t
            battery -= step_e
            loc = step_end(edge, offset + mi)
            offset = 0
        else:
            d = mi * (now - t) / step_t
            if d > 0:
                driven.append((edge, d))
                battery -= step_cost(edge, d)[1]
                loc = step_end(edge, offset + d)
            left.append((edge, mi - d))
            left.extend(steps[i + 1:])
            break

    return (driven, left, loc, battery)
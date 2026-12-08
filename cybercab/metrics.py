# cybercab/metrics.py
import math
from cybercab.types import Event, EventType, Passenger, PassStatus, Cab, CabStatus, Summary, NodeLoc
from cybercab.config import Config
from cybercab.path import step_cost, step_end, location_xy
from cybercab.engine import start_offset

def summarize(passengers: list[Passenger], cabs: list[Cab], log: list[Event], config: Config) -> Summary:

    # only get passengers within simulation time
    active_passengers = []

    for p in passengers:
        if p.t_request <= config.end_time_s:
            active_passengers.append(p)

    passengers = active_passengers

    ## passenger metrics
    requests = len(passengers)
    served = sum(1 for p in passengers if p.status == PassStatus.completed)
    cancelled = sum(1 for p in passengers if p.status == PassStatus.cancelled)
    failed = sum(1 for p in passengers if p.status == PassStatus.failed)
    open_at_end = sum(1 for p in passengers if p.status in (PassStatus.waiting, PassStatus.assigned, PassStatus.riding))
    served_ratio = served / requests if requests > 0 else 0.0

    ## wait and ride metrics
    waits = [p.t_pickup - p.t_request for p in passengers if p.t_pickup is not None]
    rides = [p.t_dropoff - p.t_pickup for p in passengers if p.t_dropoff is not None]
    if len(waits) == 0:
        wait_avg_s = 0.0
        wait_p95_s = 0.0
        wait_max_s = 0.0
    else:
        wait_avg_s = sum(waits) / len(waits)
        wait_max_s = max(waits)
        sorted_waits = sorted(waits)
        wait_p95_s = sorted_waits[math.ceil(0.95 * len(waits)) - 1]
    ride_avg_s = sum(rides) / len(rides) if len(rides) > 0 else 0.0

    ## cab metrics
    empty_mi_alloc = 0.0
    empty_mi_repos = 0.0
    empty_mi_charge = 0.0
    occupied_mi = 0.0
    total_mi = 0.0
    revenue = 0.0
    charge_downtime_s = 0.0
    moving = {}
    charging = {}
    depleted_at = {}
    for e in log:
        if e.kind == EventType.cab_moved:
            mi = e.data["mi"]
            status = e.data["status"]
            cab_id = e.data["cab"]
            if status == CabStatus.to_pickup:
                empty_mi_alloc += mi
            elif status == CabStatus.repositioning:
                empty_mi_repos += mi
            elif status == CabStatus.to_charger:
                empty_mi_charge += mi
            elif status == CabStatus.occupied:
                occupied_mi += mi
            total_mi += mi
            moving[cab_id] = moving.get(cab_id, 0) + (e.t - e.data["start_t"])
        elif e.kind == EventType.dropoff:
            extra_mi = max(0.0, e.data["trip_mi"] - config.included_mi)
            revenue += config.base_fee + config.rate_per_mi * extra_mi
        elif e.kind == EventType.charge_complete:
            cab_id = e.data["cab"]
            spent = e.t - e.data["since"]
            charge_downtime_s += spent
            charging[cab_id] = charging.get(cab_id, 0) + spent
        elif e.kind == EventType.cab_depleted:
            depleted_at[e.data["cab"]] = e.t

    # add unfinished charging status
    for cab in cabs:
        if cab.status == CabStatus.charging:
            spent = config.end_time_s - cab.available_at
            charge_downtime_s += spent
            charging[cab.id] = charging.get(cab.id, 0) + spent

    cost = total_mi * config.kwh_per_mi * config.price_per_kwh
    profit = revenue - cost

    ## stranded and idle time metrics
    depleted_cabs = sum(1 for c in cabs if c.status == CabStatus.depleted)
    standby = []
    for c in cabs:
        idle = config.end_time_s - moving.get(c.id, 0) - charging.get(c.id, 0)
        if c.id in depleted_at:
            idle -= config.end_time_s - depleted_at[c.id]
        standby.append(idle)
    if len(standby) == 0:
        standby_avg_s = 0.0
        standby_max_s = 0.0
    else:
        standby_avg_s = sum(standby) / len(standby)
        standby_max_s = max(standby)


    return Summary(
        requests=requests,
        served=served,
        cancelled=cancelled,
        failed=failed,
        open_at_end=open_at_end,
        served_ratio=served_ratio,
        wait_avg_s=wait_avg_s,
        wait_p95_s=wait_p95_s,
        wait_max_s=wait_max_s,
        ride_avg_s=ride_avg_s,
        empty_mi_alloc=empty_mi_alloc,
        empty_mi_repos=empty_mi_repos,
        empty_mi_charge=empty_mi_charge,
        occupied_mi=occupied_mi,
        charge_downtime_s=charge_downtime_s,
        standby_avg_s=standby_avg_s,
        standby_max_s=standby_max_s,
        depleted_cabs=depleted_cabs,
        revenue=revenue,
        cost=cost,
        profit=profit
    )



def to_timeline(log: list[Event], graph, passengers: dict[int, Passenger], capacity_kwh: float) -> list[dict]:
    items = []

    for e in log:
        if e.kind == EventType.cab_moved:
            cab_id = e.data["cab"]
            steps = e.data["steps"]
            if len(steps) == 0:
                continue
            energies = [step_cost(edge, mi)[1] for edge, mi in steps]
            battery = e.data["battery"] + sum(energies)
            t = e.data["start_t"]
            loc = e.data["start_loc"]
            offset = start_offset(steps[0][0], loc)
            for i, (edge, mi) in enumerate(steps):
                step_t = step_cost(edge, mi)[0]
                end = step_end(edge, offset + mi)
                x0, y0 = location_xy(graph, loc)
                x1, y1 = location_xy(graph, end)
                battery -= energies[i]
                items.append({"t": t,
                              "type": "move",
                              "cab": cab_id,
                              "passenger": None,
                              "x0": x0, "y0": y0,
                              "x1": x1, "y1": y1,
                              "arrive_t": t + step_t,
                              "battery_frac": battery / capacity_kwh,
                              "status": e.data["status"].value})
                t += step_t
                loc = end
                offset = 0

        elif e.kind == EventType.passenger_arrival:
            p = passengers[e.data["passenger"]]
            x0, y0 = location_xy(graph, p.origin)
            x1, y1 = location_xy(graph, p.dest)
            items.append({"t": e.t,
                          "type": "request",
                          "cab": None,
                          "passenger": p.id,
                          "x0": x0, "y0": y0,
                          "x1": x1, "y1": y1,
                          "arrive_t": e.t,
                          "battery_frac": None,
                          "status": None})

        elif e.kind == EventType.pickup:
            cab_id = e.data["cab"]
            p = passengers[e.data["passenger"]]
            if e.kind == EventType.pickup:
                item_type = "pickup"
                loc = p.origin
                status_str = CabStatus.occupied.value
            else:
                item_type = "dropoff"
                loc = p.dest
                status_str = CabStatus.idle.value
            x0, y0 = location_xy(graph, loc)
            items.append({"t": e.t,
                          "type": item_type,
                          "cab": cab_id,
                          "passenger": p.id,
                          "x0": x0, "y0": y0,
                          "x1": x0, "y1": y0,
                          "arrive_t": e.t,
                          "battery_frac": None,
                          "status": status_str})
            
        elif e.kind == EventType.dropoff:
            cab_id = e.data["cab"]
            p = passengers[e.data["passenger"]]
            if e.kind == EventType.pickup:
                item_type = "pickup"
                loc = p.origin
                status_str = CabStatus.occupied.value
            else:
                item_type = "dropoff"
                loc = p.dest
                status_str = CabStatus.idle.value
            x0, y0 = location_xy(graph, loc)
            items.append({"t": e.t,
                          "type": item_type,
                          "cab": cab_id,
                          "passenger": p.id,
                          "x0": x0, "y0": y0,
                          "x1": x0, "y1": y0,
                          "arrive_t": e.t,
                          "battery_frac": None,
                          "status": status_str})

        elif e.kind == EventType.request_timeout:
            p = passengers[e.data["passenger"]]
            x0, y0 = location_xy(graph, p.origin)
            items.append({"t": e.t,
                          "type": "cancel",
                          "cab": None,
                          "passenger": p.id,
                          "x0": x0, "y0": y0,
                          "x1": x0, "y1": y0,
                          "arrive_t": e.t,
                          "battery_frac": None,
                          "status": None})

        # cab arrive at charge station
        elif e.kind == EventType.cab_arrived:
            if e.data["status"] == CabStatus.to_charger:
                cab_id = e.data["cab"]
                loc = e.data["loc"]
                x0, y0 = location_xy(graph, loc)
                items.append({"t": e.t,
                              "type": "charge_start",
                              "cab": cab_id,
                              "passenger": None,
                              "x0": x0, "y0": y0,
                              "x1": x0, "y1": y0,
                              "arrive_t": e.t,
                              "battery_frac": None,
                              "status": CabStatus.charging.value})

        elif e.kind == EventType.charge_complete:
            cab_id = e.data["cab"]
            x0, y0 = location_xy(graph, NodeLoc(e.data["station"]))
            items.append({"t": e.t,
                          "type": "charge_end",
                          "cab": cab_id,
                          "passenger": None,
                          "x0": x0, "y0": y0,
                          "x1": x0, "y1": y0,
                          "arrive_t": e.t,
                          "battery_frac": e.data["battery"] / capacity_kwh,
                          "status": CabStatus.idle.value})

        elif e.kind == EventType.cab_depleted:
            cab_id = e.data["cab"]
            loc = e.data["loc"]
            x0, y0 = location_xy(graph, loc)
            items.append({"t": e.t,
                          "type": "depleted",
                          "cab": cab_id,
                          "passenger": None,
                          "x0": x0, "y0": y0,
                          "x1": x0, "y1": y0,
                          "arrive_t": e.t,
                          "battery_frac": 0.0,
                          "status": CabStatus.depleted.value})

        else:
            continue

    items.sort(key=lambda d: d["t"])
    return items
# cybercab/metrics.py
import math
from cybercab.types import Event, EventType, Passenger, PassStatus, Cab, CabStatus, Summary
from cybercab.config import Config

def summarize(passengers: list[Passenger], cabs: list[Cab], log: list[Event], config: Config) -> Summary:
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
    empty_km_alloc = 0.0
    empty_km_repos = 0.0
    empty_km_charge = 0.0
    occupied_km = 0.0
    total_km = 0.0
    revenue = 0.0
    charge_downtime_s = 0.0
    arrived = {}
    moving = {}
    charging = {}
    depleted_at = {}
    for e in log:
        if e.kind == EventType.cab_moved:
            km = e.data["km"]
            status = e.data["status"]
            cab_id = e.data["cab"]
            if status == CabStatus.to_pickup:
                empty_km_alloc += km
            elif status == CabStatus.repositioning:
                empty_km_repos += km
            elif status == CabStatus.to_charger:
                empty_km_charge += km
                arrived[cab_id] = e.t
            elif status == CabStatus.occupied:
                occupied_km += km
            total_km += km
            moving[cab_id] = moving.get(cab_id, 0) + (e.t - e.data["start_t"])
        elif e.kind == EventType.dropoff:
            revenue += config.base_fee + config.rate_per_km * e.data["trip_km"]
        elif e.kind == EventType.charge_complete:
            cab_id = e.data["cab"]
            spent = e.t - arrived[cab_id]
            charge_downtime_s += spent
            charging[cab_id] = charging.get(cab_id, 0) + spent
        elif e.kind == EventType.cab_depleted:
            depleted_at[e.data["cab"]] = e.t
    cost = config.cost_per_km * total_km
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
        empty_km_alloc=empty_km_alloc,
        empty_km_repos=empty_km_repos,
        empty_km_charge=empty_km_charge,
        occupied_km=occupied_km,
        charge_downtime_s=charge_downtime_s,
        standby_avg_s=standby_avg_s,
        standby_max_s=standby_max_s,
        depleted_cabs=depleted_cabs,
        revenue=revenue,
        cost=cost,
        profit=profit
    )

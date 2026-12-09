# cybercab/simulation.py
import sys
import json
from dataclasses import asdict
from cybercab.types import Cab, CabStatus, NodeLoc, Passenger
from cybercab.config import Config, load_config
from cybercab.world import World, setup_world
from cybercab.engine import Engine
from cybercab.metrics import summarize, to_timeline

def make_cabs(config: Config, world: World) -> list[Cab]:
    nodes = world.graph.nodes()
    cabs = []

    for i in range(config.fleet_size):
        node = nodes[i % len(nodes)]
        cab = Cab(
            id=i,
            battery_kwh=config.initial_frac * config.battery_kwh,
            capacity_kwh=config.battery_kwh,
            status=CabStatus.idle,
            loc=NodeLoc(node),
            available_at=0.0,
            route=[],
            passenger=None,
            station=None,
            charge_target=1.0,
            idle_since=0.0,
            leg_start=0.0
        )
        cabs.append(cab)
    return cabs


def run(config: Config, passengers: list[Passenger] | None = None) -> dict:
    world = setup_world(config)
    cabs = make_cabs(config, world)
    engine = Engine(world, cabs, config)
    events = engine.run(passengers)
    summary = summarize(list(engine.passengers.values()), cabs, events, config)
    timeline = to_timeline(events, world.graph, engine.passengers, config.battery_kwh)

    timeline.extend(engine.state_log)
    timeline.sort(key=lambda item: item["t"])

    return {"summary": asdict(summary), "timeline": timeline}


if __name__ == "__main__":
    with open("samples/request.json") as f:
        data = json.load(f)
    config = load_config(data)
    result = run(config)
    with open("out.json", "w") as f:
        json.dump(result, f, indent=2)

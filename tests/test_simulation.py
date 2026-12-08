# tests/test_simulation.py
import json
from cybercab.config import load_config
from cybercab.types import Passenger, PassStatus, NodeLoc
from cybercab.simulation import run


def test_simulation():
    config = load_config(json.load(open("samples/request.json")))

    # simulation settings
    config.fleet_size = 1
    config.battery_kwh = 10.0
    config.initial_frac = 1.0
    config.kwh_per_mi = 0.25
    config.end_time_s = 400
    config.max_standby_s = 1000

    # strategy settings
    config.dispatch = "greedy"
    config.search = "ucs"
    config.feasibility = "unaware"
    config.charging = "reactive"
    config.scope = "per_cab"
    config.low_frac = 0.2

    # create passenger
    p = Passenger(0, 10, NodeLoc(1), NodeLoc(2), 400, PassStatus.waiting, None, None, None)

    # run simulation
    result = run(config, [p])

    assert result["summary"]["requests"] == 1
    assert result["summary"]["served"] == 1
    assert result["summary"]["occupied_mi"] == 1.0


def test_simulation_csp():
    config = load_config(json.load(open("samples/request.json")))

    # simulation settings
    config.fleet_size = 1
    config.battery_kwh = 10.0
    config.initial_frac = 1.0
    config.kwh_per_mi = 0.25
    config.end_time_s = 400
    config.max_standby_s = 1000
    config.batch_window_s = 30
    config.max_batch = 4

    # strategy settings
    config.dispatch = "csp"
    config.search = "ucs"
    config.feasibility = "unaware"
    config.charging = "reactive"
    config.scope = "per_cab"
    config.low_frac = 0.2

    # create passenger
    p = Passenger(0, 10, NodeLoc(1), NodeLoc(2), 400, PassStatus.waiting, None, None, None)

    # run simulation
    result = run(config, [p])

    assert result["summary"]["served"] == 1
    assert p.t_pickup == 174

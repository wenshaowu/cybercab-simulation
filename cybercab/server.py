# cybercab/server.py
import asyncio
import hashlib
import json
import os
import re
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from cybercab.config import load_config
from cybercab.simulation import run
from cybercab.world import build_graph

RESULTS = Path("results")
SCENARIOS = Path("scenarios")
DEFAULT_SETTINGS = Path("default_settings.json")
USE_FAKE = True # use dummy page

jobs = asyncio.Queue()
status = {}
pool = None


def now_time() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


## run names
def run_name(scenario: str, request: dict) -> str:
    text = json.dumps(request, sort_keys=True)
    h = hashlib.sha256(text.encode()).hexdigest()[:6]
    s = request["strategy"]
    parts = [scenario,
             s["dispatch"],
             s["search"],
             s["feasibility"],
             s["charging"],
             s["scope"],
             f"f{request['fleet']['size']}",
             f"s{request['params']['seed']}",
             h]

    return "-".join(parts)


## run store
def has_run(name: str) -> bool:
    return (RESULTS / name).exists()

def save_run(name: str, meta: dict, timeline: list | None):
    tmp = RESULTS / f".tmp-{name}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)

    with open(tmp / "meta.json", "w") as f:
        json.dump(meta, f, indent=2)

    if timeline is not None:
        with open(tmp / "timeline.json", "w") as f:
            json.dump(timeline, f, indent=2)
    os.rename(tmp, RESULTS / name)

def load_run(name: str) -> dict:
    meta_path = RESULTS / name / "meta.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"no run {name}")

    with open(meta_path, "r") as f:
        meta = json.load(f)

    timeline_path = RESULTS / name / "timeline.json"
    timeline = None
    if timeline_path.exists():
        with open(timeline_path, "r") as f:
            timeline = json.load(f)

    return {"meta": meta, "timeline": timeline}

def list_history() -> list[dict]:
    if not RESULTS.exists():
        return []

    items = []
    for d in RESULTS.iterdir():
        if d.name.startswith(".tmp-"):
            continue
        meta_path = d / "meta.json"
        if not meta_path.exists():
            continue
        with open(meta_path, "r") as f:
            meta = json.load(f)
        items.append({k: meta.get(k) for k in ["name", "scenario", "status", "submitted_at", "finished_at", "summary"]})

    items.sort(key=lambda m: m["submitted_at"], reverse=True)
    return items

def clear_tmp():
    clear_tmp = RESULTS.glob(".tmp-*")
    for d in clear_tmp:
        shutil.rmtree(d)


## scenarios
def load_scenario(name: str) -> dict:
    path = SCENARIOS / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"no scenario {name}")
    with open(path, "r") as f:
        return json.load(f)

def check_scenario(city: dict, stations: dict):
    graph = build_graph(city, 1.0)
    nodes = graph.nodes()
    if len(nodes) == 0:
        raise ValueError("no open nodes")
    if len(graph.chargers()) == 0:
        raise ValueError("needs at least one charger")
    if stations["power_kw"] <= 0 or stations["slots"] < 1:
        raise ValueError("charger power must be > 0 and slots at least 1")

    seen = {nodes[0]}
    todo = [nodes[0]]
    while todo:
        n = todo.pop()
        for e in graph.out_edges(n):
            if e.v not in seen:
                seen.add(e.v)
                todo.append(e.v)
    if len(seen) != len(nodes):
        raise ValueError("open nodes are not all connected")

    rate = 0.0
    for n in nodes:
        for e in graph.out_edges(n):
            rate += e.rate_per_s
    if rate <= 0:
        raise ValueError("passenger rate is 0 on every street")

def find_same_scenario(city: dict, stations: dict) -> str | None:
    if not SCENARIOS.exists():
        return None
    for p in SCENARIOS.glob("*.json"):
        with open(p, "r") as f:
            other = json.load(f)
        if other.get("city") == city and other.get("stations") == stations:
            return p.stem
    return None

def save_scenario(name: str, city: dict, stations: dict):
    SCENARIOS.mkdir(exist_ok=True)
    with open(SCENARIOS / f"{name}.json", "w") as f:
        json.dump({"city": city, "stations": stations}, f, indent=2)


## settings
def fill_settings(given: dict) -> dict:
    # start from default_settings.json and overwrite only the values the caller sent
    with open(DEFAULT_SETTINGS, "r") as f:
        settings = json.load(f)
    for group in given:
        if group not in settings:
            raise ValueError(f"unknown settings group {group}")
        for key in given[group]:
            if key not in settings[group]:
                raise ValueError(f"unknown setting {group}.{key}")
            settings[group][key] = given[group][key]
    return settings


## job queue
def run_job(request: dict) -> dict:
    if USE_FAKE:
        time.sleep(5)
        return {"summary": {"requests": 0}, "timeline": []}
    else:
        return run(load_config(request))

async def worker():
    loop = asyncio.get_running_loop()
    while True:
        name, scenario, request, submitted_at = await jobs.get()
        status[name] = "running"
        meta = {"name": name,
                "scenario": scenario,
                "request": request,
                "submitted_at": submitted_at,
                "started_at": now_time()}
        try:
            result = await loop.run_in_executor(pool, run_job, request)
            meta["status"] = "done"
            meta["summary"] = result["summary"]
            meta["finished_at"] = now_time()
            save_run(name, meta, result["timeline"])
        except Exception as e:
            meta["status"] = "failed"
            meta["error"] = str(e)
            meta["finished_at"] = now_time()
            save_run(name, meta, None)
        del status[name]



## app
@asynccontextmanager
async def lifespan(app):
    global pool
    pool = ProcessPoolExecutor(max_workers=1)
    clear_tmp()
    task = asyncio.create_task(worker())
    yield
    task.cancel()
    pool.shutdown()

app = FastAPI(lifespan=lifespan)



## api routes
@app.get("/api/scenarios")
def list_scenarios() -> list[str]:
    if not SCENARIOS.exists():
        return []
    return sorted(p.stem for p in SCENARIOS.glob("*.json"))

@app.get("/api/scenarios/{name}")
def get_scenario(name: str) -> dict:
    try:
        return load_scenario(name)
    except FileNotFoundError:
        raise HTTPException(404, f"no scenario {name}")

@app.post("/api/scenarios")
def create_scenario(body: dict) -> dict:
    name = body.get("name", "")
    if re.fullmatch(r"[A-Za-z0-9_-]+", name) is None:
        raise HTTPException(400, "name: letters, digits, - and _ only")
    if (SCENARIOS / f"{name}.json").exists():
        raise HTTPException(409, f"scenario {name} already exists")
    try:
        city = body["city"]
        stations = body["stations"]
        check_scenario(city, stations)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(400, f"bad scenario: {e}")
    same = find_same_scenario(city, stations)
    if same is not None:
        raise HTTPException(409, f"same map already saved as {same}")
    save_scenario(name, city, stations)
    return {"name": name}


@app.get("/api/default_settings")
def get_default_settings() -> dict:
    with open(DEFAULT_SETTINGS, "r") as f:
        return json.load(f)

@app.post("/api/runs")
async def submit(body: dict) -> dict:
    if "scenario" not in body:
        raise HTTPException(400, "missing scenario")
    scenario = body["scenario"]
    try:
        sc = load_scenario(scenario)
    except FileNotFoundError:
        raise HTTPException(404, f"no scenario {scenario}")
    try:
        settings = fill_settings(body.get("settings", {}))
        request = {"city": sc["city"], "stations": sc["stations"], **settings}
        load_config(request)
        name = run_name(scenario, request)
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        raise HTTPException(400, f"bad request: {e}")
    if has_run(name):
        return {"name": name, "status": "done"}
    if name in status:
        return {"name": name, "status": status[name]}
    status[name] = "queued"
    jobs.put_nowait((name, scenario, request, now_time()))
    return {"name": name, "status": "queued"}

@app.get("/api/queue")
def get_queue() -> list[dict]:
    return [{"name": n, "status": s} for n, s in status.items()]

@app.get("/api/runs/{name}")
def get_run(name: str) -> dict:
    if has_run(name):
        r = load_run(name)
        if r["meta"]["status"] == "failed":
            return {"status": "failed", "error": r["meta"]["error"]}
        return {"status": "done", "summary": r["meta"]["summary"], "timeline": r["timeline"]}
    if name in status:
        return {"status": status[name]}
    raise HTTPException(404, f"no run {name}")

@app.get("/api/history")
def get_history() -> list[dict]:
    return list_history()


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")



if __name__=="__main__":
    RESULTS = Path("dev/results")

    with open("samples/request.json") as f:
        request = json.load(f)

    ## run names
    name = run_name("uniform", request)
    print(f"run_name: {name}")
    request2 = json.loads(json.dumps(request))
    request2["fleet"]["battery_kwh"] = 99.0
    print(f"change battery: {run_name('uniform', request2)}")

    ## run store
    print("=======================")
    save_run(name, {"name": name, "status": "done", "submitted_at": now_time(), "summary": {"served": 3}}, [{"t": 0}])
    print(f"has_run: {has_run(name)} {has_run('nope')}")
    print(f"load_run: {load_run(name)}")
    print(f"history: {[h['name'] for h in list_history()]}")

    ## scenarios
    print("=======================")
    SCENARIOS = Path("dev/scenarios")
    city = {"nodes": [{"id": 0, "x": 0.0, "y": 0.0, "type": "charger"},
                      {"id": 1, "x": 1.0, "y": 0.0, "type": "normal"}],
            "edges": [{"from": 0, "to": 1, "distance_mi": 10.0, "speed_mph": 25.0, "arrival_rate_per_h": 0.5},
                      {"from": 1, "to": 0, "distance_mi": 10.0, "speed_mph": 25.0, "arrival_rate_per_h": 0.5}]}
    stations = {"power_kw": 1.0, "slots": 1}
    check_scenario(city, stations)
    print("check two nodes: ok")
    no_street = {"nodes": city["nodes"], "edges": []}
    try:
        check_scenario(no_street, stations)
    except ValueError as e:
        print(f"check no street: {e}")
    print(f"same before save: {find_same_scenario(city, stations)}")
    save_scenario("two-nodes", city, stations)
    print(f"same after save: {find_same_scenario(city, stations)}")
    print(f"load_scenario: {load_scenario('two-nodes')}")

    ## settings
    print("=======================")
    filled = fill_settings({"fleet": {"size": 5}, "params": {"seed": 7}})
    print(f"fill_settings: size {filled['fleet']['size']}, seed {filled['params']['seed']}, battery {filled['fleet']['battery_kwh']} (default)")
    try:
        fill_settings({"fleet": {"sizes": 5}})
    except ValueError as e:
        print(f"fill_settings typo: {e}")

    ## job queue
    print("=======================")
    async def try_queue():
        async with lifespan(app):
            print(f"submit seed 1: {await submit({'scenario': 'two-nodes', 'settings': {}})}")
            print(f"submit seed 2: {await submit({'scenario': 'two-nodes', 'settings': {'params': {'seed': 2}}})}")
            print(f"submit seed 3: {await submit({'scenario': 'two-nodes', 'settings': {'params': {'seed': 3}}})}")
            print(f"submit seed 2 again: {await submit({'scenario': 'two-nodes', 'settings': {'params': {'seed': 2}}})}")
            await asyncio.sleep(1)
            print(f"queue after 1 s: {get_queue()}")
            await asyncio.sleep(5)
            print(f"queue after 6 s: {get_queue()}")
            await asyncio.sleep(5)
            print(f"queue after 11 s: {get_queue()}")
            print(f"history: {[h['name'] for h in list_history()]}")
    asyncio.run(try_queue())

    shutil.rmtree("dev")

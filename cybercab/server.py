# cybercab/server.py
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
RESULTS = Path("results")


def now_time() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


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



if __name__=="__main__":
    RESULTS = Path("dev/results")

    with open("samples/request.json") as f:
        request = json.load(f)

    name = run_name("uniform", request)
    print(f"run_name: {name}")
    request2 = json.loads(json.dumps(request))
    request2["fleet"]["battery_kwh"] = 99.0
    print(f"change battery: {run_name('uniform', request2)}")

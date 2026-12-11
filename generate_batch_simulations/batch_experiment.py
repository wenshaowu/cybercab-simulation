import json
import csv
import time
from itertools import product

from cybercab.config import load_config
from cybercab.simulation import run
from cybercab import search as search_module


SCENARIO = "express_energy_stress_4x4"
FLEET_SIZE = 10
SEED = 1

OUTPUT_JSON = "batch_results_energy_stress.json"
OUTPUT_CSV = "batch_results_energy_stress.csv"


# search performance metrics
search_stats = {
    "calls": 0,
    "successful": 0,
    "expanded": 0
}

original_make_search = search_module.make_search


# measure search performance without modifying search.py
def measured_make_search(config):
    search_func = original_make_search(config)

    def measured_search(graph, start, goal, budget):
        path = search_func(graph, start, goal, budget)

        search_stats["calls"] += 1

        if path is not None:
            search_stats["successful"] += 1
            search_stats["expanded"] += path.expanded

        return path

    return measured_search


search_module.make_search = measured_make_search


def main():

    # load scenario
    with open(f"scenarios/{SCENARIO}.json") as f:
        scenario = json.load(f)

    # strategy combinations
    dispatches = ["greedy", "csp"]
    searches = ["ucs", "astar", "rcsp"]
    feasibilities = ["unaware", "aware"]
    chargings = ["reactive", "proactive"]
    scopes = ["per_cab", "fleet"]
    patiences = [None, 300, 600]

    combinations = list(product(
        dispatches,
        searches,
        feasibilities,
        chargings,
        scopes,
        patiences
    ))

    results = []
    total = len(combinations)

    for i, combination in enumerate(combinations):

        dispatch, search, feasibility, charging, scope, patience = combination

        request = {
            "city": scenario["city"],

            "fleet": {
                "size": FLEET_SIZE,
                "battery_kwh": 6.0,
                "initial_frac": 1.0,
                "kwh_per_mi": 0.25
            },

            "money": {
                "base_fee": 3.10,
                "included_mi": 0.11,
                "rate_per_mi": 2.97,
                "price_per_kwh": 0.26
            },

            "params": {
                "end_time_s": 86400.0,
                "patience_s": patience,
                "max_standby_s": 300.0,
                "batch_window_s": 30.0,
                "seed": SEED,
                "margin_kwh": 0.25,
                "low_frac": 0.2,
                "high_frac": 0.8,
                "forecast_s": 300.0,
                "horizon_s": 200.0,
                "max_batch": 4
            },

            "strategy": {
                "dispatch": dispatch,
                "search": search,
                "feasibility": feasibility,
                "charging": charging,
                "scope": scope
            }
        }

        patience_name = "unlimited"
        if patience is not None:
            patience_name = str(patience)

        row = {
            "scenario": SCENARIO,
            "fleet_size": FLEET_SIZE,
            "seed": SEED,
            "battery_kwh": request["fleet"]["battery_kwh"],
            "initial_frac": request["fleet"]["initial_frac"],
            "kwh_per_mi": request["fleet"]["kwh_per_mi"],
            "margin_kwh": request["params"]["margin_kwh"],
            "end_time_s": request["params"]["end_time_s"],
            "dispatch": dispatch,
            "search": search,
            "feasibility": feasibility,
            "charging": charging,
            "scope": scope,
            "patience": patience_name
        }

        print(
            f"[{i + 1}/{total}] "
            f"{dispatch} / {search} / {feasibility} / "
            f"{charging} / {scope} / {patience_name}",
            flush=True
        )

        start_time = time.perf_counter()

        try:
            config = load_config(request)

            # reset search metrics before each simulation
            search_stats["calls"] = 0
            search_stats["successful"] = 0
            search_stats["expanded"] = 0

            result = run(config)

            summary = result["summary"]
            row.update(summary)

            # count successful pickups
            picked_up = set()

            for event in result["timeline"]:
                if event["type"] == "pickup":
                    picked_up.add(event["passenger"])

            row["picked_up"] = len(picked_up)

            # additional passenger metrics
            requests = summary["requests"]

            if requests > 0:
                row["pickup_ratio"] = len(picked_up) / requests
                row["cancelled_ratio"] = summary["cancelled"] / requests
            else:
                row["pickup_ratio"] = 0.0
                row["cancelled_ratio"] = 0.0

            # total empty mileage
            row["empty_mi_total"] = (
                summary["empty_mi_alloc"]
                + summary["empty_mi_repos"]
                + summary["empty_mi_charge"]
            )

            # search performance metrics
            row["search_calls"] = search_stats["calls"]
            row["search_successful"] = search_stats["successful"]
            row["search_failed"] = (
                search_stats["calls"]
                - search_stats["successful"]
            )
            row["search_expanded"] = search_stats["expanded"]

            if search_stats["calls"] > 0:
                row["search_success_ratio"] = (
                    search_stats["successful"]
                    / search_stats["calls"]
                )
            else:
                row["search_success_ratio"] = 0.0

            if search_stats["successful"] > 0:
                row["search_avg_expanded"] = (
                    search_stats["expanded"]
                    / search_stats["successful"]
                )
            else:
                row["search_avg_expanded"] = None

            row["status"] = "done"

            print(
                f"  Served: {summary['served_ratio']:.2%} | "
                f"Wait: {summary['wait_avg_s']:.2f}s | "
                f"Profit: ${summary['profit']:.2f} | "
                f"Depleted: {summary['depleted_cabs']}",
                flush=True
            )

            avg_expanded = "N/A"
            if row["search_avg_expanded"] is not None:
                avg_expanded = f"{row['search_avg_expanded']:.2f}"

            print(
                f"  Search calls: {row['search_calls']} | "
                f"Success: {row['search_success_ratio']:.2%} | "
                f"Avg expanded: {avg_expanded}",
                flush=True
            )

        except Exception as e:
            row["status"] = "failed"
            row["error"] = str(e)

            print(f"  FAILED: {e}", flush=True)

        row["runtime_s"] = time.perf_counter() - start_time
        results.append(row)

        # save after every simulation
        with open(OUTPUT_JSON, "w") as f:
            json.dump(results, f, indent=2)

    # export all results to CSV
    fields = []

    for row in results:
        for key in row:
            if key not in fields:
                fields.append(key)

    with open(OUTPUT_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    print("All experiments finished.")
    print(f"Results saved to {OUTPUT_JSON} and {OUTPUT_CSV}")


if __name__ == "__main__":
    main()

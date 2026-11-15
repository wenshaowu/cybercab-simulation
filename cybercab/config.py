from dataclasses import dataclass
import json

@dataclass
class Config:
    city: dict
    fleet_size: int
    battery_kwh: float
    initial_frac: float
    kwh_per_mi: float
    base_speed_mph: float
    power_kw: float
    slots: int
    base_fee: float
    rate_per_mi: float
    cost_per_mi: float
    end_time_s: float
    patience_s: float | None
    max_standby_s: float
    batch_window_s: float
    seed: int
    margin_kwh: float
    low_frac: float
    high_frac: float
    alpha: float
    tau_s: float
    horizon_s: float
    max_batch: int
    feasibility: str
    charging: str
    scope: str
    dispatch: str
    search: str

def load_config(data: dict) -> Config:
    try:
        sample_data = Config(
            city=data.get("city"),
            fleet_size=data.get("fleet").get("size"),
            battery_kwh=data.get("fleet").get("battery_kwh"),
            initial_frac=data.get("fleet").get("initial_frac"),   
            kwh_per_mi=data.get("fleet").get("kwh_per_mi"),
            base_speed_mph=data.get("fleet").get("base_speed_mph"),
            power_kw=data.get("stations").get("power_kw"),
            slots=data.get("stations").get("slots"),
            base_fee=data.get("money").get("base_fee"),
            rate_per_mi=data.get("money").get("rate_per_mi"),
            cost_per_mi=data.get("money").get("cost_per_mi"),
            end_time_s=data.get("params").get("end_time_s"),
            patience_s=data.get("params").get("patience_s"),
            max_standby_s=data.get("params").get("max_standby_s"),
            batch_window_s=data.get("params").get("batch_window_s"),
            seed=data.get("params").get("seed"),
            margin_kwh=data.get("params").get("margin_kwh"),
            low_frac=data.get("params").get("low_frac"),
            high_frac=data.get("params").get("high_frac"),
            alpha=data.get("params").get("alpha"),
            tau_s=data.get("params").get("tau_s"),
            horizon_s=data.get("params").get("horizon_s"),
            max_batch=data.get("params").get("max_batch"),
            feasibility=data.get("strategy").get("feasibility"),
            charging=data.get("strategy").get("charging"),
            scope=data.get("strategy").get("scope"),
            dispatch=data.get("strategy").get("dispatch"),
            search=data.get("strategy").get("search")
        )
        return sample_data
    except KeyError as e:
        print("Key error detected", e)
        raise

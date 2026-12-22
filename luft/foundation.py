"""Forecast with Chronos-3 Small, a pretrained model that has never seen these stations.

    pip install -r requirements-foundation.txt
    python -m luft.foundation               # slow: about an hour on four CPU cores

The model shares information between all series in a batch. If one batch held several days,
an early forecast could peek at the readings of a later one. So each batch is a single day.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from .config import CITIES, POLLUTANTS, QUANTILES, RESULTS, STATIONS, TEST_END
from .features import HOUR, hourly_grid, last_known, load_readings, load_weather, target_hours
from .models import BANDS

MODEL = "amazon/chronos-3-small"
CONTEXT = 1032  # 43 days of hourly history
COVARIATES = ["t2m", "hpbl", "wind", "u10", "v10"]


def weather_as_known(weather, first, last):
    """For every local day, the forecast issued the day before. One gap-free series per city."""
    hours = target_hours(first, last)
    hours["run"] = hours["day"] - pd.Timedelta(days=1)
    joined = hours.merge(weather, on=["run", "end"])
    return {c: part.set_index("end")[COVARIATES] for c, part in joined.groupby("city")}


def inputs_for(day, grids, weather, with_weather):
    """What the model may see at 20:00 on the evening before `day`."""
    known = last_known([day])[0]
    stop = target_hours(day, day)["end"].iloc[-1]
    past = pd.date_range(end=known, periods=CONTEXT, freq="h")
    future = pd.date_range(known + HOUR, stop, freq="h")
    items, labels = [], []
    for city in CITIES:
        series = [(s, p) for s in STATIONS if STATIONS[s][0] == city for p in POLLUTANTS if s in grids[p]]
        item = {"target": np.stack([grids[p][s].reindex(past).to_numpy("float32") for s, p in series])}
        if with_weather:
            for key, hours in [("past_covariates", past), ("future_covariates", future)]:
                block = weather[city].reindex(hours)
                item[key] = {c: block[c].to_numpy("float32") for c in COVARIATES}
        items.append(item)
        labels.append(series)
    return items, labels, future


def forecast_days(days):
    import torch
    from chronos import Chronos3Pipeline

    torch.set_num_threads(1)
    pipeline = Chronos3Pipeline.from_pretrained(MODEL, device_map="cpu")
    readings = load_readings()
    grids = {p: hourly_grid(readings, p) for p in POLLUTANTS}
    weather = weather_as_known(load_weather(), "2023-10-01", TEST_END)
    rows = []
    for n, day in enumerate(days, 1):
        wanted = set(target_hours(day, day)["end"])
        for name, with_weather in [("chronos", False), ("chronos_weather", True)]:
            items, labels, future = inputs_for(day, grids, weather, with_weather)
            # Cities can hold different numbers of series, so group equal shapes; still one day per call.
            for size in {len(s) for s in labels}:
                chosen = [i for i, s in enumerate(labels) if len(s) == size]
                bands, _ = pipeline.predict_quantiles(
                    [items[i] for i in chosen], prediction_length=len(future), quantile_levels=QUANTILES)
                for i, result in zip(chosen, bands):
                    for (station, pollutant), values in zip(labels[i], result.numpy()):
                        part = pd.DataFrame(values, columns=BANDS).assign(end=future)
                        part = part[part["end"].isin(wanted)]
                        rows.append(part.assign(station=station, pollutant=pollutant, model=name, day=day))
        if n % 10 == 0:
            print(f"{n} of {len(days)} days", flush=True)
    return pd.concat(rows, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--first", default="2025-11-01")
    parser.add_argument("--last", default=TEST_END)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    days = list(pd.date_range(args.first, args.last))
    with ProcessPoolExecutor(args.workers) as pool:
        out = pd.concat(pool.map(forecast_days, [days[i :: args.workers] for i in range(args.workers)]))
    out[BANDS] = out[BANDS].astype("float32")
    RESULTS.mkdir(exist_ok=True)
    out.to_parquet(RESULTS / "forecasts_foundation.parquet", index=False)
    print(f"{len(out):,} forecasts saved")


if __name__ == "__main__":
    main()

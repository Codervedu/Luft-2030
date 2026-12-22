"""Replay history: every month, refit on the past only, then forecast each day of that month.

    python -m luft.backtest                 # 2026, the final exam
    python -m luft.backtest --year 2025     # 2025, where the settings were chosen
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product

import pandas as pd

from .config import DEV_START, POLLUTANTS, RESULTS, TEST_END
from .features import build, load_readings, load_weather
from .models import BANDS, Trees, same_as_yesterday, typical_week

FIRST_TRAINING_DAY = "2023-10-15"
KEEP = ["station", "end", "day", "hour", "y"]


def month(job):
    """Forecast one month with a model that has seen nothing from that month or later."""
    table, pollutant, start = job
    stop = start + pd.DateOffset(months=1)
    past, now = table[table["day"] < start], table[(table["day"] >= start) & (table["day"] < stop)]
    parts = []
    for name, guess in [("yesterday", same_as_yesterday), ("typical_week", typical_week)]:
        parts.append(now[KEEP].assign(model=name, q50=guess(now)))
    for name, with_weather in [("trees", False), ("trees_weather", True)]:
        forecast = Trees(with_weather, n_jobs=1).fit(past).predict(now)
        parts.append(now[KEEP].assign(model=name).join(forecast))
    return pd.concat(parts).assign(pollutant=pollutant)


def run(first, last, workers=4):
    readings, weather = load_readings(), load_weather()
    tables = {}
    for pollutant in POLLUTANTS:
        table = build(readings, weather, pollutant, FIRST_TRAINING_DAY, last)
        table["station"] = table["station"].astype("category")
        tables[pollutant] = table
    months = pd.date_range(first, last, freq="MS")
    jobs = [(tables[p], p, m) for p, m in product(POLLUTANTS, months)]
    with ProcessPoolExecutor(workers) as pool:
        out = pd.concat(pool.map(month, jobs), ignore_index=True)
    out["station"] = out["station"].astype(int)
    out[BANDS] = out[BANDS].astype("float32")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--year", choices=["2025", "2026"], default="2026")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    # The final exam starts two months early: those forecasts only calibrate the bands.
    first, last = (DEV_START, "2025-12-31") if args.year == "2025" else ("2025-11-01", TEST_END)
    RESULTS.mkdir(exist_ok=True)
    out = run(first, last, args.workers)
    out.to_parquet(RESULTS / f"forecasts_{args.year}.parquet", index=False)
    print(f"{len(out):,} forecasts saved. Now run: python -m luft.score --year {args.year}")


if __name__ == "__main__":
    main()

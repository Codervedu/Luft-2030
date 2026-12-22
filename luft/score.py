"""Mark the forecasts: typical error, honesty of the bands, and warnings for bad days.

    python -m luft.score                # 2026
    python -m luft.score --year 2025    # the year used for choosing settings
"""

import argparse
import json

import numpy as np
import pandas as pd

from .config import DEV_START, LIMITS_2030, RESULTS, TEST_START
from .models import BANDS

WINDOW = 60  # days of past misses used to adjust the bands
TARGET = 0.8  # the bands should catch the truth 80% of the time


def load(year):
    data = pd.read_parquet(RESULTS / f"forecasts_{year}.parquet")
    extra = RESULTS / "forecasts_foundation.parquet"
    if year == "2026" and extra.exists():
        truth = data.loc[data["model"] == "yesterday", ["station", "pollutant", "end", "hour", "y"]]
        foundation = pd.read_parquet(extra).merge(truth, on=["station", "pollutant", "end"])
        data = pd.concat([data, foundation], ignore_index=True)
    return data


def adjust_bands(data):
    """Widen or narrow each band so that it would have been right 80% of the time lately.

    A forecast made this evening for tomorrow uses misses up to yesterday, because today is
    not over yet.
    """
    data = data.sort_values("end").reset_index(drop=True)
    low, high = data["q10"].to_numpy(float), data["q90"].to_numpy(float)
    miss = np.maximum(low - data["y"], data["y"] - high).to_numpy(float)
    shift = np.full(len(data), np.nan)
    days = data["day"].to_numpy()
    banded = data["q10"].notna().to_numpy()
    for _, rows in data.groupby(["model", "station", "pollutant"]).indices.items():
        if not banded[rows].any():
            continue
        own_days, own_miss = days[rows], miss[rows]
        for day in np.unique(own_days):
            stop = np.searchsorted(own_days, day - np.timedelta64(1, "D"))
            start = np.searchsorted(own_days, day - np.timedelta64(WINDOW + 1, "D"))
            recent = own_miss[start:stop]
            recent = recent[~np.isnan(recent)]
            if len(recent) >= 24 * 14:
                shift[rows[own_days == day]] = np.quantile(recent, TARGET)
    middle = data["q50"].to_numpy(float)
    data["low"] = np.minimum(low - shift, middle)
    data["high"] = np.maximum(high + shift, middle)
    return data


def pinball(data):
    losses = []
    for column, q in zip(BANDS, [0.1, 0.5, 0.9]):
        gap = data["y"] - data[column]
        losses.append(np.maximum(q * gap, (q - 1) * gap))
    return sum(losses) / len(losses)


def comparable(data, first):
    """Only hours that were measured and that every model forecast."""
    data = data[(data["day"] >= first) & data["y"].notna() & data["q50"].notna()]
    size = data.groupby(["station", "pollutant", "end"])["model"].transform("size")
    return data[size == data["model"].nunique()]


def day_warnings(data):
    """Would an evening warning have caught the days above the 2030 daily limit?"""
    days = data.groupby(["model", "pollutant", "station", "day"]).agg(
        y=("y", "mean"), guess=("q50", "mean"),
        top=("high", "mean"), n=("y", "size"))
    days = days[days["n"] >= 18].reset_index()
    limit = days["pollutant"].map({p: v["day"] for p, v in LIMITS_2030.items()})
    days["bad"], days["warned"] = days["y"].round() > limit, days["guess"].round() > limit
    days["caught"] = days["bad"] & days["warned"]
    # A cautious warning goes out as soon as the top of the band, averaged over the day, is too high.
    days["warned_cautious"] = days["top"].round() > limit
    days["caught_cautious"] = days["bad"] & days["warned_cautious"]
    columns = ["bad", "warned", "caught", "warned_cautious", "caught_cautious"]
    return days.groupby("model")[columns].sum()


def difference(data, a, b, draws=2000):
    """How much lower is a's error than b's? 95% interval from resampling whole weeks."""
    error = (data["y"] - data["q50"]).abs()
    week = data["day"].dt.to_period("W")
    table = pd.DataFrame({"model": data["model"], "week": week, "error": error})
    sums = table.groupby(["week", "model"])["error"].agg(["sum", "size"]).unstack()
    gap = (sums["sum"][b] - sums["sum"][a]).to_numpy()
    n = sums["size"][a].to_numpy()
    pick = np.random.default_rng(0).integers(0, len(gap), (draws, len(gap)))
    low, high = np.quantile(gap[pick].sum(1) / n[pick].sum(1), [0.025, 0.975])
    return {"better": a, "than": b, "by": gap.sum() / n.sum(), "low": low, "high": high}


def summary(data):
    data = data.assign(
        error=(data["y"] - data["q50"]).abs(),
        inside=data["y"].between(data["q10"], data["q90"]).astype(float),
        inside_adjusted=data["y"].between(data["low"], data["high"]).astype(float),
        width=data["high"] - data["low"],
        pinball=pinball(data),
    )
    data.loc[data["q10"].isna(), ["inside"]] = np.nan
    data.loc[data["low"].isna(), ["inside_adjusted"]] = np.nan
    columns = ["error", "pinball", "inside", "inside_adjusted", "width"]
    return {
        "overall": data.groupby("model")[columns].mean(),
        "pollutant": data.groupby(["pollutant", "model"])[columns].mean(),
        "station": data.groupby(["station", "pollutant", "model"])["error"].mean(),
        "month": data.groupby([data["day"].dt.month, "model"])["error"].mean(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--year", choices=["2025", "2026"], default="2026")
    year = parser.parse_args().year
    data = comparable(adjust_bands(load(year)), TEST_START if year == "2026" else DEV_START)
    tables, warned = summary(data), day_warnings(data)
    print(f"{len(data) // data['model'].nunique():,} hours scored, {data['day'].min():%d %b %Y} to {data['day'].max():%d %b %Y}\n")
    print("All pollutants together (error in µg/m³)\n", tables["overall"].round(3).to_string())
    print("\nTypical error by pollutant\n", tables["pollutant"]["error"].unstack(0).round(2).to_string())
    print("\nDays above the 2030 daily limit\n", warned.to_string())
    models = set(data["model"])
    pairs = [("trees_weather", "yesterday"), ("trees_weather", "trees"), ("chronos_weather", "chronos"),
             ("trees_weather", "chronos_weather"), ("chronos", "trees")]
    gaps = [difference(data, a, b) for a, b in pairs if {a, b} <= models]
    print()
    for g in gaps:
        print(f"{g['better']} beats {g['than']} by {g['by']:.2f} µg/m³ (95% interval {g['low']:.2f} to {g['high']:.2f})")
    scores = {
        "hours": len(data) // data["model"].nunique(),
        "first": f"{data['day'].min():%Y-%m-%d}", "last": f"{data['day'].max():%Y-%m-%d}",
        "overall": tables["overall"].round(4).to_dict("index"),
        "pollutant": {p: t.droplevel(0).round(4).to_dict("index") for p, t in tables["pollutant"].groupby(level=0)},
        "station": [dict(station=int(s), pollutant=p, model=m, error=round(v, 4)) for (s, p, m), v in tables["station"].items()],
        "month": [dict(month=int(k), model=m, error=round(v, 4)) for (k, m), v in tables["month"].items()],
        "warnings": warned.to_dict("index"),
        "differences": gaps,
    }
    text = json.dumps(scores, indent=1).replace("NaN", "null")
    (RESULTS / f"scores_{year}.json").write_text(text)


if __name__ == "__main__":
    main()

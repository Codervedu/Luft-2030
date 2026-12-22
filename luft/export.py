"""Write the files the web page reads: python -m luft.export"""

import argparse
import json

import numpy as np
import pandas as pd

from .check2030 import load as load_verdicts
from .config import DEV_START, LIMITS_2030, LIMITS_NOW, POLLUTANTS, RESULTS, ROOT, STATIONS, TEST_START
from .score import adjust_bands, load

OUT = ROOT / "docs" / "data"
SHOWN = ["trees_weather", "chronos_weather"]


def whole(values):
    """Whole numbers are plenty for a chart and keep the files small. Gaps become null."""
    return [None if pd.isna(v) else int(round(v)) for v in np.asarray(values, float)]


def save(name, content):
    (OUT / name).write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")))


def germany():
    stations = []
    for (_, name, state, lat, lon), rows in load_verdicts().groupby(["id", "name", "state", "lat", "lon"]):
        readings = {r.pollutant: [round(r.mean_, 1), r.days_over, r.verdict]
                    for r in rows.rename(columns={"mean": "mean_"}).itertuples()}
        stations.append({"name": name, "state": state, "lat": round(lat, 3), "lon": round(lon, 3), **readings})
    save("germany.json", {"now": LIMITS_NOW, "future": LIMITS_2030, "stations": stations})


def replay(year):
    first = TEST_START if year == "2026" else DEV_START
    data = adjust_bands(load(year))
    data = data[data["day"] >= first]
    days = pd.date_range(data["day"].min(), data["day"].max())
    grid = pd.MultiIndex.from_product([days, range(24)], names=["day", "hour"])
    shown = [m for m in SHOWN if m in set(data["model"])]
    for station, rows in data.groupby("station"):
        rows = rows.drop_duplicates(["model", "pollutant", "day", "hour"])
        out = {}
        for pollutant in POLLUTANTS:
            part = rows[rows["pollutant"] == pollutant].set_index(["day", "hour"])
            if part.empty:
                continue
            simple = part[part["model"] == "yesterday"].reindex(grid)
            out[pollutant] = {"measured": whole(simple["y"]), "yesterday": whole(simple["q50"])}
            for model in shown:
                own = part[part["model"] == model].reindex(grid)
                out[pollutant][model] = {k: whole(own[c].clip(lower=0)) for k, c in
                                         [("low", "low"), ("mid", "q50"), ("high", "high")]}
        save(f"station-{station}.json", out)
    stations = [{"id": i, "city": c, "name": n, "kind": k} for i, (c, n, k) in STATIONS.items()]
    save("replay.json", {"first": f"{days[0]:%Y-%m-%d}", "days": len(days), "models": shown, "stations": stations})
    scores = json.loads((RESULTS / f"scores_{year}.json").read_text())
    save("scores.json", {k: scores[k] for k in ["hours", "first", "last", "overall", "pollutant", "warnings"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", choices=["2025", "2026"], default="2026")
    germany()
    replay(parser.parse_args().year)
    print(f"Page data written to {OUT}")


if __name__ == "__main__":
    main()

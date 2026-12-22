"""Which German stations would break the 2030 limits, judged on 2025 readings?

    python -m luft.check2030
"""

import pandas as pd

from .config import ALLOWED_DAYS, DATA, LIMITS_2030, LIMITS_NOW, READS_HIGH_BY, READS_LOW_BY

NAMES = {"no2": "NO2", "pm10": "PM10", "pm25": "PM2.5"}


def verdict(row):
    """'above', 'close' or 'within'. Averages are rounded before comparing, as in official reports."""
    limits, p = LIMITS_2030[row["pollutant"]], row["pollutant"]
    if round(row["mean"] - READS_HIGH_BY[p]) > limits["year"] or row["days_clearly_over"] > ALLOWED_DAYS:
        return "above"
    if round(row["mean"] + READS_LOW_BY[p]) > limits["year"] or row["days_over"] > ALLOWED_DAYS:
        return "close"
    return "within"


def load():
    stations = pd.read_csv(DATA / "germany_2025.csv")
    stations["verdict"] = stations.apply(verdict, axis=1)
    return stations


def compare_with_official(stations):
    """Live readings minus the final averages published by Bavaria's environment agency."""
    official = pd.read_csv(DATA / "bavaria_official_2025.csv")
    official = official.melt("id", var_name="pollutant", value_name="official").dropna()
    both = stations.merge(official, on=["id", "pollutant"])
    return (both["mean"] - both["official"]).groupby(both["pollutant"]).agg(["size", "mean", "min", "max"])


def main():
    stations = load()
    table = stations.groupby(["pollutant", "verdict"]).size().unstack(fill_value=0)
    table = table[["above", "close", "within"]]
    table["stations"] = table.sum(axis=1)
    now = stations["mean"].round() > stations["pollutant"].map({p: LIMITS_NOW[p]["year"] for p in NAMES})
    table["above today's annual limit"] = now.groupby(stations["pollutant"]).sum()
    print("Stations judged against the 2030 limits, 2025 readings\n")
    print(table.rename(index=NAMES).to_string())
    print("\nLive readings minus official averages, Bavaria, µg/m³\n")
    print(compare_with_official(stations).rename(index=NAMES).round(2).to_string())


if __name__ == "__main__":
    main()

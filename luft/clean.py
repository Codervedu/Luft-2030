"""Turn the raw downloads into the small tidy files in data/."""

import json

import numpy as np
import pandas as pd

from .config import DATA, LIMITS_2030, READS_HIGH_BY, STATIONS, TZ
from .download import RAW

MIN_HOURS_PER_DAY = 18  # three quarters of a day, or its average does not count


def tidy(raw):
    """One row per station, pollutant and hour. `end` is the end of the hour, in UTC."""
    raw = raw.assign(end=pd.to_datetime(raw["datetime"], utc=True)).drop(columns="datetime")
    return raw.drop_duplicates(["station", "pollutant", "end"]).sort_values(["station", "pollutant", "end"])


def local_day(end, tz=TZ):
    """The calendar day an hour belongs to. The hour ending at 00:00 belongs to the day before."""
    return (end - pd.Timedelta(hours=1)).dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()


def daily_means(tidy_readings, tz=TZ):
    days = tidy_readings.assign(day=local_day(tidy_readings["end"], tz))
    days = days.groupby(["station", "pollutant", "day"])["value"].agg(["mean", "size"])
    return days.loc[days["size"] >= MIN_HOURS_PER_DAY, "mean"].rename("value").reset_index()


def hourly_weather(raw):
    """Three-hourly forecast steps to hourly values, one block per run and city."""
    raw = raw.assign(run=pd.to_datetime(raw["run"]))
    wide = raw.pivot_table(index=["run", "city", "lead"], columns="field", values="value")
    hours = np.arange(9, 37)
    blocks = []
    for (run, city), block in wide.groupby(level=["run", "city"]):
        block = block.droplevel(["run", "city"]).reindex(hours).interpolate("index")
        end = pd.Timestamp(run, tz="UTC") + pd.to_timedelta(12 + hours, unit="h")
        blocks.append(block.assign(run=run, city=city, end=end))
    out = pd.concat(blocks, ignore_index=True)
    out["t2m"] -= 273.15
    out["prate"] *= 3600  # mm per hour
    return out


def germany_summary(raw, stations, year=2025):
    """Annual average and number of days above the 2030 daily limit, for every station."""
    data = tidy(raw)
    winter = "Etc/GMT-1"  # the law counts days in local winter time all year
    data = data[local_day(data["end"], winter).dt.year == year]
    annual = data.groupby(["station", "pollutant"])["value"].agg(mean="mean", hours="size")
    days = daily_means(data, winter)
    limit = days["pollutant"].map({p: LIMITS_2030[p]["day"] for p in LIMITS_2030})
    slack = days["pollutant"].map(READS_HIGH_BY)
    counts = {
        "days_over": days["value"].round() > limit,
        "days_clearly_over": (days["value"] - slack).round() > limit,
    }
    for name, over in counts.items():
        annual[name] = days[over].groupby(["station", "pollutant"]).size()
        annual[name] = annual[name].fillna(0).astype(int)
    annual = annual.reset_index()
    annual = annual[annual["hours"] >= 0.75 * 8760]
    return stations.merge(annual, left_on="id", right_on="station").drop(columns="station")


def main():
    cities = tidy(pd.read_parquet(RAW / "cities.parquet"))
    cities = cities[cities["station"].isin(STATIONS)]
    cities["value"] = cities["value"].astype("float32")
    cities.to_parquet(DATA / "readings.parquet", index=False)

    weather = hourly_weather(pd.read_parquet(RAW / "weather.parquet"))
    weather[list(weather.columns[:6])] = weather[list(weather.columns[:6])].astype("float32")
    weather.to_parquet(DATA / "weather.parquet", index=False)

    stations = pd.DataFrame(json.loads((DATA / "german_stations.json").read_text()))
    summary = germany_summary(pd.read_parquet(RAW / "germany.parquet"), stations)
    summary.round({"mean": 3}).to_csv(DATA / "germany_2025.csv", index=False)
    print(f"{len(cities):,} readings, {len(weather):,} weather hours, {summary['id'].nunique()} German stations")


if __name__ == "__main__":
    main()

"""Build the table the models learn from. The one rule: never look past the moment of issue."""

import holidays
import numpy as np
import pandas as pd

from .config import CITIES, DATA, LAST_KNOWN_HOUR, STATIONS, TZ

HOUR = pd.Timedelta(hours=1)
CALENDAR = ["station", "hour", "weekday", "day_off", "season_sin", "season_cos", "hours_ahead"]
WEATHER = ["t2m", "rh2m", "prate", "hpbl", "wind", "wind_from_sin", "wind_from_cos",
           "wind_day", "hpbl_day", "rain_day", "wind_change", "hpbl_change", "t2m_change"]


def load_readings():
    return pd.read_parquet(DATA / "readings.parquet")


def load_weather():
    w = pd.read_parquet(DATA / "weather.parquet")
    w["wind"] = np.hypot(w["u10"], w["v10"])
    return w


def hourly_grid(readings, pollutant):
    """Hours down the side, stations across the top, gaps left empty."""
    part = readings[readings["pollutant"] == pollutant]
    grid = part.pivot(index="end", columns="station", values="value")
    hours = pd.date_range(readings["end"].min(), readings["end"].max(), freq="h")
    return grid.reindex(hours)


def last_known(day):
    """End of the newest hour we may use when forecasting `day`, in UTC."""
    evening_before = pd.DatetimeIndex(day) - pd.Timedelta(days=1) + LAST_KNOWN_HOUR * HOUR
    return evening_before.tz_localize(TZ).tz_convert("UTC")


def target_hours(first, last):
    """Every hour of every local day from first to last. Clock changes give 23 or 25 hours."""
    start = pd.Timestamp(first, tz=TZ).tz_convert("UTC")
    stop = (pd.Timestamp(last) + pd.Timedelta(days=1)).tz_localize(TZ).tz_convert("UTC")
    end = pd.date_range(start + HOUR, stop, freq="h")
    begin = (end - HOUR).tz_convert(TZ)
    day = begin.tz_localize(None).normalize()
    return pd.DataFrame({"end": end, "day": day, "hour": begin.hour, "known": last_known(day)})


def weather_table(weather, first, last):
    """Tomorrow's forecast weather per city and hour, from the run issued today at 12:00 UTC."""
    day_before = pd.Timestamp(first) - pd.Timedelta(days=1)  # needed for the day-to-day changes
    hours = target_hours(day_before, last)
    hours["run"] = hours["day"] - pd.Timedelta(days=1)
    table = pd.concat([hours.assign(city=c) for c in CITIES], ignore_index=True)
    table = table.merge(weather, on=["run", "city", "end"], how="left")
    angle = np.arctan2(-table["u10"], -table["v10"])
    table["wind_from_sin"], table["wind_from_cos"] = np.sin(angle), np.cos(angle)
    by_day = table.groupby(["city", "day"])
    table["wind_day"] = by_day["wind"].transform("mean")
    table["hpbl_day"] = by_day["hpbl"].transform("mean")
    table["rain_day"] = by_day["prate"].transform("sum")
    # Compare with what the previous run said about today, which was also known by then.
    daily = by_day[["wind", "hpbl", "t2m"]].mean().reset_index()
    daily["day"] += pd.Timedelta(days=1)
    table = table.merge(daily, on=["city", "day"], how="left", suffixes=("", "_today"))
    for name, base in [("wind", "wind_day"), ("hpbl", "hpbl_day")]:
        table[f"{name}_change"] = table[base] - table[f"{name}_today"]
    table["t2m_change"] = by_day["t2m"].transform("mean") - table["t2m_today"]
    return table.loc[table["day"] >= first, ["city", "end"] + WEATHER]


def recent_mean(grid, hours):
    return grid.rolling(hours, min_periods=max(1, hours // 2)).mean()


def build(readings, weather, pollutant, first, last):
    """One row per station and hour to forecast, with the answer in column `y`."""
    grid = hourly_grid(readings, pollutant)
    hours = target_hours(first, last)
    filled = grid.ffill(limit=6)
    summaries = {
        "latest": filled,
        "mean_3h": recent_mean(grid, 3),
        "mean_24h": recent_mean(grid, 24),
        "mean_7d": recent_mean(grid, 168),
        "max_24h": grid.rolling(24, min_periods=12).max(),
    }
    offs = {c: holidays.Germany(subdiv=state, years=range(2023, 2028)) for c, (_, _, state) in CITIES.items()}
    blocks = []
    for station in grid.columns:
        city, series = STATIONS[station][0], grid[station]
        row = hours.assign(station=station, city=city, y=series.reindex(hours["end"]).to_numpy())
        row["hours_ahead"] = (row["end"] - row["known"]) / HOUR
        row["weekday"] = row["day"].dt.weekday
        row["day_off"] = (row["weekday"] == 6) | row["day"].dt.date.isin(offs[city])
        turn = 2 * np.pi * row["day"].dt.dayofyear / 365.25
        row["season_sin"], row["season_cos"] = np.sin(turn), np.cos(turn)
        for name, table in summaries.items():
            row[name] = table[station].reindex(row["known"]).to_numpy()
        others = summaries["mean_3h"].drop(columns=station).mean(axis=1)
        row["other_stations_3h"] = others.reindex(row["known"]).to_numpy()
        # The same hour on earlier days, stepping back until the reading was already known.
        same_hour = []
        for back in range(1, 9):
            when = row["end"] - pd.Timedelta(days=back)
            same_hour.append(series.reindex(when).where((when <= row["known"]).to_numpy()).to_numpy())
        same_hour = pd.DataFrame(np.column_stack(same_hour))
        row["same_hour_latest"] = same_hour.bfill(axis=1)[0].to_numpy()
        row["same_hour_week_mean"] = same_hour.mean(axis=1).to_numpy()
        row["same_hour_week_ago"] = same_hour[6].to_numpy()
        blocks.append(row)
    table = pd.concat(blocks, ignore_index=True)
    return table.merge(weather_table(weather, first, last), on=["city", "end"], how="left")


READINGS = ["latest", "mean_3h", "mean_24h", "mean_7d", "max_24h", "other_stations_3h",
            "same_hour_latest", "same_hour_week_mean", "same_hour_week_ago"]

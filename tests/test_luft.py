"""The tests that matter most here check that no forecast can see the future."""

import numpy as np
import pandas as pd
import pytest

from luft import check2030, clean, features, foundation, score
from luft.backtest import month
from luft.config import DATA, POLLUTANTS

DAY = pd.Timestamp("2026-02-10")


@pytest.fixture(scope="module")
def readings():
    data = features.load_readings()
    return data[(data["end"] >= "2025-12-01") & (data["end"] < "2026-03-01")]


@pytest.fixture(scope="module")
def weather():
    data = features.load_weather()
    return data[(data["run"] >= "2025-12-01") & (data["run"] < "2026-03-01")]


def test_forecast_is_issued_the_evening_before():
    winter, summer = features.last_known(["2026-02-10", "2026-07-10"])
    assert winter == pd.Timestamp("2026-02-09 18:00", tz="UTC")  # 19:00 in Berlin
    assert summer == pd.Timestamp("2026-07-09 17:00", tz="UTC")


@pytest.mark.parametrize("day, hours", [("2026-03-28", 24), ("2026-03-29", 23), ("2026-10-25", 25)])
def test_clock_changes(day, hours):
    assert len(features.target_hours(day, day)) == hours


def test_features_ignore_everything_after_issue(readings, weather):
    known = features.last_known([DAY])[0]
    honest = features.build(readings, weather, "no2", DAY, DAY)
    spoiled = readings.copy()
    spoiled["value"] = spoiled["value"].where(spoiled["end"] <= known, 9999)
    later = weather.copy()
    late = later["run"] >= DAY
    later.loc[late, ["t2m", "wind", "hpbl"]] = 9999
    changed = features.build(spoiled, later, "no2", DAY, DAY)
    columns = features.CALENDAR + features.READINGS + features.WEATHER
    pd.testing.assert_frame_equal(honest[columns], changed[columns])
    assert (changed["y"].dropna() == 9999).all()  # the spoiling did reach the answers


def test_features_do_use_the_last_known_hour(readings, weather):
    known = features.last_known([DAY])[0]
    row = features.build(readings, weather, "no2", DAY, DAY).query("station == 3099").iloc[0]
    truth = readings.query("station == 3099 and pollutant == 'no2'").set_index("end")["value"]
    assert row["latest"] == pytest.approx(truth[known])


def test_weather_run_was_out_in_time(weather):
    """The 12:00 UTC run is complete about five hours later, before 20:00 in Berlin."""
    first = weather.groupby("run")["end"].min()
    assert (first == first.index.tz_localize("UTC") + pd.Timedelta(hours=21)).all()
    table = features.weather_table(weather, DAY, DAY)
    assert table[features.WEATHER].notna().all().all()


def test_foundation_inputs_stop_at_issue(readings, weather):
    grids = {p: features.hourly_grid(readings, p) for p in POLLUTANTS}
    known_weather = foundation.weather_as_known(weather, "2025-12-02", "2026-02-20")
    items, labels, future = foundation.inputs_for(DAY, grids, known_weather, True)
    known = features.last_known([DAY])[0]
    assert future[0] == known + features.HOUR
    station, pollutant = labels[0][0]
    last = grids[pollutant][station][known]
    assert items[0]["target"][0, -1] == pytest.approx(last, nan_ok=True)
    assert items[0]["target"].shape == (len(labels[0]), foundation.CONTEXT)
    assert len(items[0]["future_covariates"]["wind"]) == len(future)


def test_monthly_refit_never_trains_on_its_own_month(monkeypatch):
    seen = {}

    class Spy:
        def __init__(self, *args, **kwargs):
            pass

        def fit(self, rows):
            seen["last"] = rows["day"].max()
            return self

        def predict(self, rows):
            return pd.DataFrame({"q10": 0.0, "q50": 0.0, "q90": 0.0}, index=rows.index)

    monkeypatch.setattr("luft.backtest.Trees", Spy)
    days = pd.date_range("2025-01-01", "2025-04-30")
    table = pd.DataFrame({"day": days, "station": 1, "end": days, "hour": 0, "y": 1.0})
    for column in ["same_hour_latest", "same_hour_week_mean", "latest", "mean_7d"]:
        table[column] = 1.0
    out = month((table, "no2", pd.Timestamp("2025-03-01")))
    assert seen["last"] == pd.Timestamp("2025-02-28")
    assert out["day"].min() == pd.Timestamp("2025-03-01") and out["day"].max() == pd.Timestamp("2025-03-31")


def banded(days, y):
    hours = pd.date_range("2025-01-01", periods=days * 24, freq="h")
    return pd.DataFrame({
        "model": "m", "station": 1, "pollutant": "no2", "end": hours, "day": hours.normalize(),
        "y": y, "q10": -1.0, "q50": 0.0, "q90": 1.0})


def test_bands_reach_their_target():
    noise = np.random.default_rng(0).normal(0, 3, 200 * 24)
    out = score.adjust_bands(banded(200, noise))
    out = out[out["low"].notna()]
    assert out["y"].between(out["low"], out["high"]).mean() == pytest.approx(0.8, abs=0.02)


def test_bands_do_not_use_today_or_yesterday_evening():
    calm = np.random.default_rng(0).normal(0, 3, 100 * 24)
    shock = calm.copy()
    shock[89 * 24:] = 500  # everything from day 89 on goes wild
    one, two = (score.adjust_bands(banded(100, y)) for y in (calm, shock))
    early = one["day"] <= one["day"].min() + pd.Timedelta(days=90)
    pd.testing.assert_series_equal(one.loc[early, "high"], two.loc[early, "high"])
    assert not one.loc[~early, "high"].equals(two.loc[~early, "high"])


def test_midnight_belongs_to_the_day_before():
    end = pd.Series(pd.to_datetime(["2025-01-01T00:00+01:00", "2025-01-01T01:00+01:00"], utc=True))
    assert list(clean.local_day(end)) == [pd.Timestamp("2024-12-31"), pd.Timestamp("2025-01-01")]


@pytest.mark.parametrize("mean, days, sure, expected", [
    (15, 0, 0, "within"), (19.4, 0, 0, "within"), (20.4, 0, 0, "close"), (21.0, 0, 0, "close"),
    (22, 0, 0, "above"), (15, 19, 18, "close"), (15, 25, 19, "above"), (15, 18, 18, "within")])
def test_verdict_for_no2(mean, days, sure, expected):
    row = {"pollutant": "no2", "mean": mean, "days_over": days, "days_clearly_over": sure}
    assert check2030.verdict(row) == expected


def test_live_no2_matches_official_averages():
    gaps = check2030.compare_with_official(check2030.load())
    assert gaps.loc["no2", "size"] == 41
    assert gaps.loc["no2", ["min", "max"]].abs().max() < 1


def test_station_list_and_summary_agree():
    summary = pd.read_csv(DATA / "germany_2025.csv")
    assert not summary.duplicated(["id", "pollutant"]).any()
    assert summary["lat"].between(47.2, 55.1).all() and summary["lon"].between(5.8, 15.1).all()

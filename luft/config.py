"""Places, pollutants and rules used everywhere else."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
TZ = "Europe/Berlin"

# City: (latitude, longitude, federal state for public holidays)
CITIES = {
    "Berlin": (52.51, 13.41, "BE"),
    "Munich": (48.15, 11.57, "BY"),
    "Frankfurt": (50.11, 8.65, "HE"),
    "Essen": (51.47, 7.01, "NW"),
}

# Two stations per city: one beside a busy road, one away from it. Keys are OpenAQ location ids.
STATIONS = {
    4767: ("Berlin", "Frankfurter Allee", "busy road"),
    4761: ("Berlin", "Wedding", "away from traffic"),
    3099: ("Munich", "Landshuter Allee", "busy road"),
    3093: ("Munich", "Johanneskirchen", "away from traffic"),
    4757: ("Frankfurt", "Friedberger Landstraße", "busy road"),
    4758: ("Frankfurt", "Höchst", "away from traffic"),
    3060: ("Essen", "Gladbecker Straße", "busy road"),  # has no PM2.5 sensor
    3147: ("Essen", "Vogelheim", "away from traffic"),
}

POLLUTANTS = ["no2", "pm10", "pm25"]

# EU limits in µg/m³. Directive (EU) 2024/2881 applies from 2030.
# The daily limits may be broken on at most 18 days a year.
LIMITS_2030 = {
    "no2": {"year": 20, "day": 50},
    "pm10": {"year": 20, "day": 45},
    "pm25": {"year": 10, "day": 25},
}
LIMITS_NOW = {"no2": {"year": 40}, "pm10": {"year": 40}, "pm25": {"year": 25}}
ALLOWED_DAYS = 18

# The forecast is made at 20:00 local time. We assume a reading takes up to an hour to be
# published, so the newest one we may use covers 18:00 to 19:00.
ISSUE_HOUR = 20
LAST_KNOWN_HOUR = 19

QUANTILES = [0.1, 0.5, 0.9]
DEV_START, TEST_START, TEST_END = "2025-01-01", "2026-01-01", "2026-11-22"

# How far the live 2025 readings strayed from the final official averages at Bavarian stations
# (luft/check2030.py prints this). Stations closer to a limit than this are "too close to call".
READS_HIGH_BY = {"no2": 1.0, "pm10": 1.2, "pm25": 3.8}
READS_LOW_BY = {"no2": 1.0, "pm10": 0.5, "pm25": 0.0}

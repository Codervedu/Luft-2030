"""Fetch raw data from two public archives. You only need this to refresh or extend the data.

    python -m luft.download cities     # hourly readings for the eight forecast stations
    python -m luft.download weather    # weather forecasts as they were issued at the time
    python -m luft.download germany    # every German station in the archive, one year

The files land in data/raw. Then run `python -m luft.clean`.
"""

import argparse
import csv
import datetime as dt
import gzip
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

import pandas as pd
import urllib3

from .config import CITIES, DATA, POLLUTANTS, STATIONS

OPENAQ = "https://openaq-data-archive.s3.amazonaws.com/records/csv.gz"
GFS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
RAW = DATA / "raw"
LEADS = range(9, 37, 3)  # hours after the 12:00 UTC run; covers all of tomorrow
FIELDS = {
    "t2m": ":TMP:2 m above ground:",
    "rh2m": ":RH:2 m above ground:",
    "u10": ":UGRD:10 m above ground:",
    "v10": ":VGRD:10 m above ground:",
    "prate": ":PRATE:surface:{lead} hour fcst",
    "hpbl": ":HPBL:surface:",
}


def http(connections):
    proxy = os.environ.get("HTTPS_PROXY")
    certs = os.environ.get("SSL_CERT_FILE")
    options = dict(maxsize=connections, retries=urllib3.Retry(6, backoff_factor=0.3))
    if certs:
        options["ca_certs"] = certs
    return urllib3.ProxyManager(proxy, **options) if proxy else urllib3.PoolManager(**options)


def days_between(first, last):
    first, last = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    return [first + dt.timedelta(n) for n in range((last - first).days + 1)]


def station_day(client, station, day):
    url = f"{OPENAQ}/locationid={station}/year={day:%Y}/month={day:%m}/location-{station}-{day:%Y%m%d}.csv.gz"
    reply = client.request("GET", url)
    if reply.status in (403, 404):  # no file for this day
        return []
    if reply.status != 200:
        raise RuntimeError(f"{url}: HTTP {reply.status}")
    text = gzip.decompress(reply.data).decode()
    return [
        (station, r["datetime"], r["parameter"], float(r["value"]))
        for r in csv.DictReader(io.StringIO(text))
        if r["parameter"] in POLLUTANTS and r["units"] == "µg/m³"
    ]


def readings(stations, first, last, target):
    client, rows = http(64), []
    jobs = [(s, d) for s in stations for d in days_between(first, last)]
    with ThreadPoolExecutor(64) as pool:
        for n, part in enumerate(pool.map(lambda job: station_day(client, *job), jobs), 1):
            rows += part
            if n % 5000 == 0:
                print(f"{n:,} of {len(jobs):,} files", flush=True)
    pd.DataFrame(rows, columns=["station", "datetime", "pollutant", "value"]).to_parquet(target)
    print(f"{len(rows):,} readings saved to {target}")


def at_cities(message):
    """Read one GRIB field and interpolate it to each city. The grid is one degree wide."""
    import eccodes

    handle = eccodes.codes_new_from_message(message)
    grid = eccodes.codes_get_values(handle).reshape(181, 360)
    eccodes.codes_release(handle)
    values = {}
    for city, (lat, lon, _) in CITIES.items():
        row, col = 90 - lat, lon % 360
        i, j = int(row), int(col)
        a, b, k = row - i, col - j, (j + 1) % 360
        north = grid[i, j] * (1 - b) + grid[i, k] * b
        south = grid[i + 1, j] * (1 - b) + grid[i + 1, k] * b
        values[city] = float(north * (1 - a) + south * a)
    return values


def weather_step(client, day, lead):
    """Fetch only the six fields we need out of a 40 MB file, using its index."""
    url = f"{GFS}/gfs.{day:%Y%m%d}/12/atmos/gfs.t12z.pgrb2.1p00.f{lead:03d}"
    index = client.request("GET", url + ".idx")
    if index.status != 200:
        print(f"no weather for {day} +{lead} h")
        return []
    lines = index.data.decode().splitlines()
    offsets = [int(line.split(":")[1]) for line in lines]
    rows = []
    for name, pattern in FIELDS.items():
        n = next(i for i, line in enumerate(lines) if pattern.format(lead=lead) in line)
        span = {"Range": f"bytes={offsets[n]}-{offsets[n + 1] - 1}"}
        part = client.request("GET", url, headers=span)
        if part.status != 206:
            raise RuntimeError(f"{url}: HTTP {part.status}")
        rows += [(day, lead, name, city, v) for city, v in at_cities(part.data).items()]
    return rows


def weather_days(days):
    client = http(16)
    with ThreadPoolExecutor(16) as pool:
        parts = pool.map(lambda job: weather_step(client, *job), [(d, h) for d in days for h in LEADS])
        return [row for part in parts for row in part]


def weather(first, last, target):
    days, rows = days_between(first, last), []
    chunks = [days[i : i + 8] for i in range(0, len(days), 8)]
    with Pool() as pool:
        for n, part in enumerate(pool.imap_unordered(weather_days, chunks), 1):
            rows += part
            print(f"{n * 8:,} of {len(days):,} days", flush=True)
    pd.DataFrame(rows, columns=["run", "lead", "field", "city", "value"]).to_parquet(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("what", choices=["cities", "weather", "germany"])
    parser.add_argument("--first")
    parser.add_argument("--last")
    args = parser.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    if args.what == "cities":
        readings(STATIONS, args.first or "2023-10-01", args.last or "2026-11-23", RAW / "cities.parquet")
    elif args.what == "weather":
        weather(args.first or "2023-09-30", args.last or "2026-11-22", RAW / "weather.parquet")
    else:
        stations = json.loads((DATA / "german_stations.json").read_text())
        readings([s["id"] for s in stations], args.first or "2024-12-31", args.last or "2026-01-01", RAW / "germany.parquet")


if __name__ == "__main__":
    main()

"""Download Digitraffic rail data and store it in the local PostgreSQL database."""

import datetime as dt
import os
import sys
import time
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DB_URL = os.environ["DATABASE_URL_WRITER"]
BASE = "https://rata.digitraffic.fi/api/v1"
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
PAUSE_SECONDS = 1.5

session = requests.Session()
session.headers.update({"Digitraffic-User": "RailOpsAgent/0.1"})


def get(path):
    response = session.get(f"{BASE}{path}", timeout=120)
    response.raise_for_status()
    return response.json()


def ts(value):
    if not value:
        return None
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_metadata(cur):
    stations = get("/metadata/stations")
    cur.executemany(
        """INSERT INTO stations (short_code, name, uic_code, country_code,
                                 latitude, longitude, passenger_traffic)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (short_code) DO UPDATE SET name = EXCLUDED.name""",
        [
            (
                s["stationShortCode"],
                s["stationName"],
                s.get("stationUICCode"),
                s.get("countryCode"),
                s.get("latitude"),
                s.get("longitude"),
                s.get("passengerTraffic"),
            )
            for s in stations
        ],
    )
    print(f"Stations: {len(stations)}")

    sources = [
        (1, "/metadata/cause-category-codes", "categoryCode", "categoryName"),
        (
            2,
            "/metadata/detailed-cause-category-codes",
            "detailedCategoryCode",
            "detailedCategoryName",
        ),
        (
            3,
            "/metadata/third-cause-category-codes",
            "thirdCategoryCode",
            "thirdCategoryName",
        ),
    ]
    for level, path, code_key, name_key in sources:
        codes = [c for c in get(path) if c.get(code_key)]
        cur.executemany(
            """INSERT INTO cause_codes (level, code, name) VALUES (%s, %s, %s)
               ON CONFLICT (level, code) DO UPDATE SET name = EXCLUDED.name""",
            [(level, c[code_key], c.get(name_key)) for c in codes],
        )
        print(f"Cause codes level {level}: {len(codes)}")


def load_day(cur, day):
    trains = get(f"/trains/{day.isoformat()}")
    train_rows, timetable_rows, cause_rows = [], [], []

    for t in trains:
        key = (t["departureDate"], t["trainNumber"])
        train_rows.append(
            key
            + (
                t.get("trainType"),
                t.get("trainCategory"),
                t.get("operatorShortCode"),
                t.get("commuterLineID") or None,
                t.get("cancelled"),
            )
        )
        for i, r in enumerate(t.get("timeTableRows", [])):
            timetable_rows.append(
                key
                + (
                    i,
                    r["stationShortCode"],
                    r["type"],
                    r.get("commercialStop"),
                    r.get("cancelled"),
                    ts(r.get("scheduledTime")),
                    ts(r.get("actualTime")),
                    r.get("differenceInMinutes"),
                )
            )
            for j, c in enumerate(r.get("causes", [])):
                cause_rows.append(
                    key
                    + (
                        i,
                        j,
                        c.get("categoryCode"),
                        c.get("detailedCategoryCode"),
                        c.get("thirdCategoryCode"),
                    )
                )

    cur.executemany(
        """INSERT INTO trains (departure_date, train_number, train_type, train_category,
                               operator, commuter_line, cancelled)
           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        train_rows,
    )
    cur.executemany(
        """INSERT INTO timetable_rows (departure_date, train_number, row_index, station_code,
                                       row_type, commercial_stop, cancelled, scheduled_time,
                                       actual_time, difference_minutes)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        timetable_rows,
    )
    cur.executemany(
        """INSERT INTO row_causes (departure_date, train_number, row_index, cause_index,
                                   category_code, detailed_code, third_code)
           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        cause_rows,
    )
    return len(train_rows), len(timetable_rows), len(cause_rows)


def main():
    today = dt.date.today()
    days = [today - dt.timedelta(days=d) for d in range(DAYS, 0, -1)]

    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            load_metadata(cur)
        conn.commit()

        for day in days:
            with conn.cursor() as cur:
                n_trains, n_rows, n_causes = load_day(cur, day)
            conn.commit()
            print(f"{day}: {n_trains} trains, {n_rows} rows, {n_causes} causes")
            time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()

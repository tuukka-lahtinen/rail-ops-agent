"""MCP server exposing read-only rail traffic tools."""

import datetime as dt
import os
import re
from pathlib import Path
from typing import Optional

import psycopg
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DB_URL = os.environ["DATABASE_URL_READER"]

LATE_THRESHOLD_MIN = 5
MAX_RANGE_DAYS = 31
EARLY_RUNNING_CODE = "E"
STATION_CODE = re.compile(r"^[A-ZÅÄÖ]{1,6}$")

mcp = MCPServer("rail-ops")


# ---------- helpers ----------


def query(sql, params=()):
    with psycopg.connect(DB_URL, row_factory=dict_row) as conn:
        conn.read_only = True
        return conn.execute(sql, params).fetchall()


def parse_date(value):
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid date '{value}'. Use YYYY-MM-DD.")


def parse_range(date_from, date_to):
    start, end = parse_date(date_from), parse_date(date_to)
    if end < start:
        raise ValueError("date_to must be on or after date_from.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValueError(f"Date range can be at most {MAX_RANGE_DAYS} days.")
    return start, end


def check_station(code):
    code = (code or "").strip().upper()
    if not STATION_CODE.match(code):
        raise ValueError(f"Invalid station code '{code}'. Use find_station first.")
    if not query("SELECT 1 FROM stations WHERE short_code = %s", (code,)):
        raise ValueError(f"Unknown station code '{code}'. Use find_station first.")
    return code


# ---------- tools ----------


@mcp.tool()
def find_station(name: str) -> dict:
    """Find station short codes by full or partial station name.
    Example: 'Tampere' returns code 'TPE'. Call this first whenever the user
    gives a station name instead of a station code."""
    if not name or len(name) > 50:
        return {"error": "Give a station name of 1-50 characters."}
    rows = query(
        """SELECT short_code, name FROM stations
           WHERE name ILIKE %s
           ORDER BY passenger_traffic DESC NULLS LAST, length(name)
           LIMIT 5""",
        (f"%{name.strip()}%",),
    )
    if not rows:
        return {"matches": [], "note": f"No station found for '{name}'."}
    return {"matches": rows}


@mcp.tool()
def get_train_delay(train_number: int, date: str) -> dict:
    """Delay of one train on one departure date (YYYY-MM-DD).
    Returns the largest arrival delay in minutes and the station where it occurred,
    the delay at the final arrival, and recorded delay causes with names.
    Early running (category E) is excluded from causes because it is not a delay cause.
    Returns no_data if the train is not in the database for that date."""
    try:
        day = parse_date(date)
    except ValueError as e:
        return {"error": str(e)}

    rows = query(
        """SELECT r.row_index, r.station_code, s.name AS station_name, r.difference_minutes
           FROM timetable_rows r
           LEFT JOIN stations s ON s.short_code = r.station_code
           WHERE r.departure_date = %s AND r.train_number = %s
             AND r.row_type = 'ARRIVAL' AND r.actual_time IS NOT NULL
           ORDER BY r.row_index""",
        (day, train_number),
    )
    if not rows:
        return {
            "no_data": True,
            "note": f"No arrival data for train {train_number} on {day}.",
        }

    worst = max(rows, key=lambda r: r["difference_minutes"] or 0)
    causes = query(
        """SELECT r.station_code, s.name AS station_name,
                  c.category_code, c1.name AS category_name,
                  c.detailed_code, c2.name AS detailed_name
           FROM row_causes c
           JOIN timetable_rows r USING (departure_date, train_number, row_index)
           LEFT JOIN stations s ON s.short_code = r.station_code
           LEFT JOIN cause_codes c1 ON c1.level = 1 AND c1.code = c.category_code
           LEFT JOIN cause_codes c2 ON c2.level = 2 AND c2.code = c.detailed_code
           WHERE c.departure_date = %s AND c.train_number = %s
             AND c.category_code <> %s
           ORDER BY r.row_index""",
        (day, train_number, EARLY_RUNNING_CODE),
    )
    return {
        "train_number": train_number,
        "date": str(day),
        "max_arrival_delay_min": worst["difference_minutes"],
        "max_delay_station": f"{worst['station_name']} ({worst['station_code']})",
        "final_arrival_delay_min": rows[-1]["difference_minutes"],
        "recorded_causes": causes if causes else "No delay cause recorded.",
    }


@mcp.tool()
def station_delay_summary(station_code: str, date_from: str, date_to: str) -> dict:
    """Punctuality of arrivals at one station over a date range (YYYY-MM-DD, max 31 days).
    Dates refer to the train's departure date. Counts commercial-stop arrivals that have
    an actual arrival time, so cancelled trains are excluded. Returns the number of
    arrivals, the average arrival delay in minutes (one decimal) and the share of
    arrivals at least 5 minutes late.
    Needs a station code; call find_station first if you only know the name."""
    try:
        code = check_station(station_code)
        start, end = parse_range(date_from, date_to)
    except ValueError as e:
        return {"error": str(e)}

    row = query(
        """SELECT COUNT(*) AS arrivals,
                  ROUND(AVG(difference_minutes)::numeric, 1) AS avg_delay,
                  ROUND(100.0 * AVG((difference_minutes >= %s)::int), 1) AS pct_late
           FROM timetable_rows
           WHERE station_code = %s AND departure_date BETWEEN %s AND %s
             AND row_type = 'ARRIVAL' AND commercial_stop AND actual_time IS NOT NULL""",
        (LATE_THRESHOLD_MIN, code, start, end),
    )[0]
    if row["arrivals"] == 0:
        return {
            "no_data": True,
            "note": f"No arrivals at {code} between {start} and {end}.",
        }
    return {
        "station_code": code,
        "date_from": str(start),
        "date_to": str(end),
        "arrivals": row["arrivals"],
        "avg_arrival_delay_min": float(row["avg_delay"]),
        "pct_arrivals_5min_or_more_late": float(row["pct_late"]),
    }


@mcp.tool()
def top_delay_causes(
    date_from: str, date_to: str, station_code: Optional[str] = None
) -> dict:
    """Most common recorded delay cause categories over a date range (YYYY-MM-DD,
    max 31 days), optionally for one station. Returns up to 5 categories with code,
    name and count. Causes are recorded only for about two thirds of delayed trains.
    Early running (category E) is excluded because it is not a delay cause.
    Needs a station code; call find_station first if you only know the name."""
    try:
        start, end = parse_range(date_from, date_to)
        code = check_station(station_code) if station_code else None
    except ValueError as e:
        return {"error": str(e)}

    rows = query(
        """SELECT c.category_code, cc.name AS category_name, COUNT(*) AS n
           FROM row_causes c
           JOIN timetable_rows r USING (departure_date, train_number, row_index)
           LEFT JOIN cause_codes cc ON cc.level = 1 AND cc.code = c.category_code
           WHERE c.departure_date BETWEEN %s AND %s
             AND c.category_code <> %s
             AND (%s::text IS NULL OR r.station_code = %s)
           GROUP BY c.category_code, cc.name
           ORDER BY n DESC
           LIMIT 5""",
        (start, end, EARLY_RUNNING_CODE, code, code),
    )
    if not rows:
        return {
            "no_data": True,
            "note": "No recorded delay causes for this selection.",
        }
    return {
        "date_from": str(start),
        "date_to": str(end),
        "station_code": code,
        "top_causes": rows,
    }


if __name__ == "__main__":
    mcp.run()

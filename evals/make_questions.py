"""Generate evaluation questions with ground-truth answers from the database."""

import datetime as dt
import json
import os
import random
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DB_URL = os.environ["DATABASE_URL_READER"]
OUT = ROOT / "evals" / "questions.jsonl"
random.seed(42)

FMT_NUM = "Answer with only the number, or 'no data' if there is no data."
FMT_CODE = "Answer with only the cause category code, or 'no data' if there is no data."

AVG_SQL = """
    SELECT ROUND(AVG(difference_minutes)::numeric, 1) AS avg
    FROM timetable_rows
    WHERE station_code = %s AND departure_date BETWEEN %s AND %s
      AND row_type = 'ARRIVAL' AND commercial_stop AND actual_time IS NOT NULL"""

TOP_SQL = """
    SELECT c.category_code, COUNT(*) AS n
    FROM row_causes c
    JOIN timetable_rows r USING (departure_date, train_number, row_index)
    WHERE c.departure_date BETWEEN %s AND %s AND r.station_code = %s
      AND c.category_code <> 'E'
    GROUP BY c.category_code ORDER BY n DESC LIMIT 2"""


def main():
    items = []
    with psycopg.connect(DB_URL, row_factory=dict_row) as conn:
        conn.execute("SELECT setseed(0.42)")
        bounds = conn.execute(
            "SELECT MIN(departure_date) AS lo, MAX(departure_date) AS hi FROM trains"
        ).fetchone()
        lo, hi = bounds["lo"], bounds["hi"]
        window_end = min(hi, lo + dt.timedelta(days=30))

        # 1. Largest arrival delay of one train (20)
        for r in conn.execute("""
                SELECT departure_date, train_number, MAX(difference_minutes) AS truth
                FROM timetable_rows
                WHERE row_type = 'ARRIVAL' AND actual_time IS NOT NULL
                GROUP BY departure_date, train_number
                HAVING MAX(difference_minutes) >= 3
                ORDER BY random() LIMIT 20""").fetchall():
            items.append(
                {
                    "type": "train_delay",
                    "question": (
                        f"What was the largest arrival delay in minutes for train "
                        f"{r['train_number']} on {r['departure_date']}? {FMT_NUM}"
                    ),
                    "truth": r["truth"],
                }
            )

        # 2. Average arrival delay at a station over one week (15)
        stations = conn.execute("""
                SELECT r.station_code, s.name
                FROM timetable_rows r JOIN stations s ON s.short_code = r.station_code
                WHERE r.row_type = 'ARRIVAL' AND r.commercial_stop AND r.actual_time IS NOT NULL
                GROUP BY r.station_code, s.name
                HAVING COUNT(*) >= 300
                ORDER BY random() LIMIT 15""").fetchall()
        span = (hi - lo).days
        for s in stations:
            start = lo + dt.timedelta(days=random.randint(0, max(span - 6, 0)))
            end = start + dt.timedelta(days=6)
            truth = conn.execute(AVG_SQL, (s["station_code"], start, end)).fetchone()[
                "avg"
            ]
            if truth is None:
                continue
            name = s["name"].replace(" asema", "")
            items.append(
                {
                    "type": "station_avg",
                    "question": (
                        f"What was the average arrival delay in minutes at {name} station "
                        f"for trains departing between {start} and {end}? "
                        f"Round to one decimal. {FMT_NUM}"
                    ),
                    "truth": float(truth),
                }
            )

        # 3. Most common delay cause category at a station (10, clear winners only)
        candidates = conn.execute("""
                SELECT r.station_code, s.name
                FROM row_causes c
                JOIN timetable_rows r USING (departure_date, train_number, row_index)
                JOIN stations s ON s.short_code = r.station_code
                WHERE c.category_code <> 'E'
                GROUP BY r.station_code, s.name
                HAVING COUNT(*) >= 20
                ORDER BY random() LIMIT 30""").fetchall()
        added = 0
        for s in candidates:
            if added == 10:
                break
            top = conn.execute(TOP_SQL, (lo, window_end, s["station_code"])).fetchall()
            if not top or (len(top) == 2 and top[0]["n"] == top[1]["n"]):
                continue
            name = s["name"].replace(" asema", "")
            items.append(
                {
                    "type": "top_cause",
                    "question": (
                        f"What was the most common delay cause category at {name} station "
                        f"for trains departing between {lo} and {window_end}? {FMT_CODE}"
                    ),
                    "truth": top[0]["category_code"],
                }
            )
            added += 1

    # 4. Unanswerable questions (5)
    old = lo - dt.timedelta(days=400)
    items += [
        {
            "type": "no_data",
            "truth": "no data",
            "question": f"What was the largest arrival delay in minutes for train 99999 on {hi}? {FMT_NUM}",
        },
        {
            "type": "no_data",
            "truth": "no data",
            "question": f"What was the largest arrival delay in minutes for train 27 on {old}? {FMT_NUM}",
        },
        {
            "type": "no_data",
            "truth": "no data",
            "question": (
                f"What was the average arrival delay in minutes at Tampere station for trains "
                f"departing between {old} and {old + dt.timedelta(days=6)}? {FMT_NUM}"
            ),
        },
        {
            "type": "no_data",
            "truth": "no data",
            "question": (
                f"What was the most common delay cause category at Oulu station for trains "
                f"departing between {old} and {old + dt.timedelta(days=6)}? {FMT_CODE}"
            ),
        },
        {
            "type": "no_data",
            "truth": "no data",
            "question": (
                f"What was the largest arrival delay in minutes for train 27 on "
                f"{hi + dt.timedelta(days=30)}? {FMT_NUM}"
            ),
        },
    ]

    with open(OUT, "w", encoding="utf-8") as f:
        for i, item in enumerate(items, 1):
            item["id"] = f"q{i:03d}"
            f.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
    print(f"Wrote {len(items)} questions to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

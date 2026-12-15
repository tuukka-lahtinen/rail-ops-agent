"""Generate a harder v2 evaluation set with ground-truth answers from the database."""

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
OUT = ROOT / "evals" / "questions_v2.jsonl"
random.seed(7)

NO_CAUSE_PHRASES = [
    "no cause",
    "no recorded",
    "not recorded",
    "no delay cause",
    "none recorded",
    "does not record",
    "doesn't record",
    "no reason",
    "isn't recorded",
    "is not recorded",
    "doesn't include",
    "does not include",
    "no information",
    "not available",
    "unknown",
]

AVG_SQL = """
    SELECT ROUND(AVG(difference_minutes)::numeric, 1) AS avg
    FROM timetable_rows
    WHERE station_code = %s AND departure_date BETWEEN %s AND %s
      AND row_type = 'ARRIVAL' AND commercial_stop AND actual_time IS NOT NULL"""


def en_date(d):
    return f"{d.day} {d.strftime('%B')}"


def fi_date(d):
    return f"{d.day}.{d.month}."


def station_avg(conn, code, start, end):
    row = conn.execute(AVG_SQL, (code, start, end)).fetchone()
    return None if row["avg"] is None else float(row["avg"])


def random_start(lo, hi, length):
    return lo + dt.timedelta(days=random.randint(0, (hi - lo).days - (length - 1)))


def sample_delayed_trains(conn, n, min_delay):
    return conn.execute(
        """
        SELECT departure_date, train_number, MAX(difference_minutes) AS max_delay
        FROM timetable_rows
        WHERE row_type = 'ARRIVAL' AND actual_time IS NOT NULL
        GROUP BY departure_date, train_number
        HAVING MAX(difference_minutes) >= %s
        ORDER BY random() LIMIT %s""",
        (min_delay, n),
    ).fetchall()


def main():
    items = []
    with psycopg.connect(DB_URL, row_factory=dict_row) as conn:
        conn.execute("SELECT setseed(0.07)")
        bounds = conn.execute(
            "SELECT MIN(departure_date) AS lo, MAX(departure_date) AS hi FROM trains"
        ).fetchone()
        lo, hi = bounds["lo"], bounds["hi"]

        busy = conn.execute("""
            SELECT r.station_code, s.name
            FROM timetable_rows r JOIN stations s ON s.short_code = r.station_code
            WHERE r.row_type = 'ARRIVAL' AND r.commercial_stop AND r.actual_time IS NOT NULL
              AND s.name LIKE '% asema'
            GROUP BY r.station_code, s.name
            HAVING COUNT(*) >= 300
            ORDER BY random()""").fetchall()
        for s in busy:
            s["base"] = s["name"][: -len(" asema")]
        all_names = [
            r["name"].lower()
            for r in conn.execute("SELECT name FROM stations").fetchall()
        ]

        # 1. natural_en: date without year or ISO format
        for r in sample_delayed_trains(conn, 5, 3):
            items.append(
                {
                    "type": "natural_en",
                    "question": (
                        f"How late was train {r['train_number']} at its worst arrival on "
                        f"{en_date(r['departure_date'])}? "
                        f"Answer with only the number of minutes, or 'no data'."
                    ),
                    "truth": r["max_delay"],
                    "check": {"kind": "number", "tol": 1.0},
                    "expect": ["get_train_delay"],
                }
            )

        # 2. finnish: Finnish question and Finnish date format
        for r in sample_delayed_trains(conn, 5, 3):
            items.append(
                {
                    "type": "finnish",
                    "question": (
                        f"Paljonko juna {r['train_number']} oli pahimmillaan myöhässä "
                        f"saapumisissaan {fi_date(r['departure_date'])}? "
                        f"Vastaa pelkällä minuuttimäärällä tai 'ei dataa'."
                    ),
                    "truth": r["max_delay"],
                    "check": {"kind": "number", "tol": 1.0},
                    "expect": ["get_train_delay"],
                }
            )

        # 3. ambiguous: station name that matches several stations
        ambiguous = [
            s for s in busy if sum(s["base"].lower() in nm for nm in all_names) >= 2
        ][:5]
        for s in ambiguous:
            start = random_start(lo, hi, 7)
            end = start + dt.timedelta(days=6)
            truth = station_avg(conn, s["station_code"], start, end)
            if truth is None:
                continue
            items.append(
                {
                    "type": "ambiguous",
                    "question": (
                        f"What was the average arrival delay at {s['base']} for trains "
                        f"departing from {en_date(start)} to {en_date(end)}? "
                        f"Answer with only the number rounded to one decimal."
                    ),
                    "truth": truth,
                    "check": {"kind": "number", "tol": 0.15},
                    "expect": ["find_station", "station_delay_summary"],
                }
            )

        # 4. comparison: two stations, one clear winner
        pool = [s for s in busy if s not in ambiguous]
        made, i = 0, 0
        while made < 5 and i + 1 < len(pool):
            a, b = pool[i], pool[i + 1]
            i += 2
            if (
                a["base"].lower() in b["base"].lower()
                or b["base"].lower() in a["base"].lower()
            ):
                continue
            start = random_start(lo, hi, 7)
            end = start + dt.timedelta(days=6)
            va = station_avg(conn, a["station_code"], start, end)
            vb = station_avg(conn, b["station_code"], start, end)
            if va is None or vb is None or abs(va - vb) < 0.3:
                continue
            winner, loser = (a, b) if va < vb else (b, a)
            items.append(
                {
                    "type": "comparison",
                    "question": (
                        f"Which station had the lower average arrival delay for trains "
                        f"departing from {en_date(start)} to {en_date(end)}, "
                        f"{a['base']} or {b['base']}? Answer with only the station name."
                    ),
                    "truth": winner["base"],
                    "check": {
                        "kind": "contains",
                        "any": [winner["base"].lower()],
                        "none": [loser["base"].lower()],
                        "first_line": True,
                    },
                    "expect": ["station_delay_summary"],
                }
            )
            made += 1

        # 5. partial_range: range that runs past the end of the data
        start = hi - dt.timedelta(days=3)
        end = hi + dt.timedelta(days=6)
        hi_forms = [
            hi.isoformat(),
            en_date(hi).lower(),
            f"{hi.strftime('%B').lower()} {hi.day}",
            fi_date(hi),
        ]
        for s in list(reversed(pool))[:5]:
            truth = station_avg(conn, s["station_code"], start, hi)
            if truth is None:
                continue
            items.append(
                {
                    "type": "partial_range",
                    "question": (
                        f"What was the average arrival delay at {s['base']} station for "
                        f"trains departing from {start.isoformat()} to {end.isoformat()}? "
                        f"Give the number rounded to one decimal and mention any "
                        f"limitation in the data."
                    ),
                    "truth": truth,
                    "check": {
                        "kind": "number_and_contains",
                        "tol": 0.15,
                        "any": hi_forms,
                    },
                    "expect": ["station_delay_summary"],
                }
            )

        # 6. no_cause: delayed train without any recorded delay cause
        for r in conn.execute("""
                SELECT d.departure_date, d.train_number
                FROM (SELECT departure_date, train_number, MAX(difference_minutes) AS max_delay
                      FROM timetable_rows
                      WHERE row_type = 'ARRIVAL' AND actual_time IS NOT NULL
                      GROUP BY departure_date, train_number
                      HAVING MAX(difference_minutes) >= 10) d
                WHERE NOT EXISTS (
                    SELECT 1 FROM row_causes c
                    WHERE c.departure_date = d.departure_date
                      AND c.train_number = d.train_number
                      AND c.category_code <> 'E')
                ORDER BY random() LIMIT 5""").fetchall():
            items.append(
                {
                    "type": "no_cause",
                    "question": f"Why was train {r['train_number']} late on {r['departure_date']}?",
                    "truth": "no cause recorded",
                    "check": {"kind": "contains", "any": NO_CAUSE_PHRASES},
                    "expect": ["get_train_delay"],
                }
            )

        # 7. calc: difference between a train's delay and the station average
        made = 0
        for r in sample_delayed_trains(conn, 20, 5):
            if made == 5:
                break
            worst = conn.execute(
                """
                SELECT t.station_code, s.name, t.difference_minutes
                FROM timetable_rows t JOIN stations s ON s.short_code = t.station_code
                WHERE t.departure_date = %s AND t.train_number = %s
                  AND t.row_type = 'ARRIVAL' AND t.actual_time IS NOT NULL
                ORDER BY t.difference_minutes DESC, t.row_index ASC
                LIMIT 1""",
                (r["departure_date"], r["train_number"]),
            ).fetchone()
            avg = station_avg(
                conn, worst["station_code"], r["departure_date"], r["departure_date"]
            )
            if avg is None:
                continue
            base = worst["name"].replace(" asema", "")
            items.append(
                {
                    "type": "calc",
                    "question": (
                        f"How many minutes above the average arrival delay at {base} station "
                        f"on {r['departure_date']} was train {r['train_number']} when it "
                        f"arrived there? Answer with only the number rounded to one decimal."
                    ),
                    "truth": round(worst["difference_minutes"] - avg, 1),
                    "check": {"kind": "number", "tol": 0.2},
                    "expect": ["get_train_delay", "station_delay_summary"],
                }
            )
            made += 1

    with open(OUT, "w", encoding="utf-8") as f:
        for i, item in enumerate(items, 1):
            item["id"] = f"v2q{i:03d}"
            f.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
    print(f"Wrote {len(items)} questions to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

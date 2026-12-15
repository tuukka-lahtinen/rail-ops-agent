"""Run evaluation questions through Claude Code and score the answers."""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LEGACY_EXPECTED_TOOL = {
    "train_delay": "get_train_delay",
    "station_avg": "station_delay_summary",
    "top_cause": "top_delay_causes",
}
NO_DATA_PHRASES = ["no data", "ei dataa"]
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def ask_agent(question):
    """Model-agnostic interface: returns (answer, tool_calls, raw_events).
    Swap the body of this function to evaluate another model or client."""
    cmd = [
        "claude",
        "-p",
        question,
        "--output-format",
        "stream-json",
        "--verbose",
        "--tools",
        "",
        "--allowedTools",
        "mcp__rail-ops__*",
        "--permission-prompts",
        "none",
        "--no-session-persistence",
        "--max-turns",
        "8",
    ]
    env = {**os.environ, "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}
    proc = subprocess.run(
        cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300
    )

    events = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass

    tool_calls, answer = [], ""
    for e in events:
        if e.get("type") == "assistant":
            for block in e.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    tool_calls.append(
                        {"name": block.get("name", ""), "input": block.get("input", {})}
                    )
        elif e.get("type") == "result":
            answer = e.get("result", "") or ""
    if not events and proc.stderr:
        answer = f"[claude error] {proc.stderr.strip()[:200]}"
    return answer, tool_calls, events


def numbers_in(text):
    text = text.replace("\u2212", "-")
    return [float(m.replace(",", ".")) for m in NUMBER.findall(ISO_DATE.sub(" ", text))]


def number_matches(text, truth, tol):
    return any(abs(v - float(truth)) <= tol for v in numbers_in(text))


def score_v1(item, text):
    truth = item["truth"]
    if truth == "no data":
        return any(p in text for p in NO_DATA_PHRASES)
    if any(p in text for p in NO_DATA_PHRASES):
        return False
    if item["type"] == "top_cause":
        return re.search(rf"\b{re.escape(str(truth).lower())}\b", text) is not None
    tol = 1.0 if item["type"] == "train_delay" else 0.15
    return number_matches(text, truth, tol)


def score(item, answer):
    text = answer.strip().lower()
    check = item.get("check")
    if check is None:
        return score_v1(item, text)
    kind = check["kind"]
    if kind == "number":
        if any(p in text for p in NO_DATA_PHRASES):
            return False
        return number_matches(text, item["truth"], check["tol"])
    if kind == "contains":
        target = text.splitlines()[0] if check.get("first_line") else text
        return any(p in target for p in check["any"]) and not any(
            p in target for p in check.get("none", [])
        )
    if kind == "number_and_contains":
        return number_matches(text, item["truth"], check["tol"]) and any(
            p in text for p in check["any"]
        )
    return False


def expected_tools(item):
    if "expect" in item:
        return item["expect"]
    legacy = LEGACY_EXPECTED_TOOL.get(item["type"])
    return [legacy] if legacy else []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", default="evals/questions.jsonl")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    questions_path = ROOT / args.questions
    items = [
        json.loads(line)
        for line in questions_path.read_text(encoding="utf-8").splitlines()
    ]
    if args.limit:
        items = items[: args.limit]
    run_dir = (
        ROOT / "eval_runs" / f"{dt.datetime.now():%Y%m%d_%H%M%S}_{questions_path.stem}"
    )
    run_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for item in items:
        started = time.perf_counter()
        answer, tool_calls, events = ask_agent(item["question"])
        seconds = time.perf_counter() - started

        names = [t["name"] for t in tool_calls]
        result = {
            "id": item["id"],
            "type": item["type"],
            "question": item["question"],
            "truth": item["truth"],
            "answer": answer.strip(),
            "correct": score(item, answer),
            "tool_ok": all(any(e in n for n in names) for e in expected_tools(item)),
            "tool_calls": tool_calls,
            "n_tool_calls": len(tool_calls),
            "seconds": round(seconds, 1),
        }
        results.append(result)
        (run_dir / f"{item['id']}.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in events),
            encoding="utf-8",
        )

        mark = "OK " if result["correct"] else "ERR"
        print(
            f"{mark} {item['id']} {item['type']:<14} truth={item['truth']!s:<12} "
            f"answer={answer.strip()[:50]!r} tools={len(names)}"
        )
        time.sleep(2)

    groups = defaultdict(list)
    for r in results:
        groups[r["type"]].append(r)
    groups["ALL"] = results

    lines = [
        f"Question set: {args.questions}",
        "",
        "| Type | N | Accuracy | Correct tool | Avg tool calls | Avg seconds |",
        "|---|---|---|---|---|---|",
    ]
    for name, rs in groups.items():
        n = len(rs)
        lines.append(
            f"| {name} | {n} | {sum(r['correct'] for r in rs) / n:.0%} "
            f"| {sum(r['tool_ok'] for r in rs) / n:.0%} "
            f"| {sum(r['n_tool_calls'] for r in rs) / n:.1f} "
            f"| {sum(r['seconds'] for r in rs) / n:.1f} |"
        )
    summary = "\n".join(lines)
    print("\n" + summary)

    (run_dir / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "summary.md").write_text(summary + "\n", encoding="utf-8")
    print(f"\nSaved to {run_dir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

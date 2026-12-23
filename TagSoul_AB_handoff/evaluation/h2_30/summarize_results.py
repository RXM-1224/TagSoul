"""Reproduce the poster's metrics using the archived reviews and turn timings."""
import csv
import json
from pathlib import Path
from statistics import median

RESULTS = Path(__file__).resolve().parent / "results"
GROUPS = ("human_only", "free_ai", "constrained_ai")


def read_rows(filename):
    with (RESULTS / filename).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def summarize():
    reviews = read_rows("turn_handling_review.csv")
    latency = read_rows("turn_latency.csv")
    timed = {group: {} for group in GROUPS}
    for row in latency:
        if row["elapsed_ms"]:
            key = (row["case_id"], int(row["turn_index"]))
            timed[row["group"]][key] = int(row["elapsed_ms"])

    paired = timed["free_ai"].keys() & timed["constrained_ai"].keys()
    summary = {}
    for group in GROUPS:
        cases = [row for row in reviews if row["group"] == group]
        assert len(cases) == len({row["case_id"] for row in cases}) == 30
        assert all(row["handled"] in {"0", "1"} and row["unsupported_claim"] in {"0", "1"} for row in cases)
        samples = list(timed[group].values()) if group == "human_only" else [timed[group][key] for key in paired]
        queue = [row["actual_queue"] for row in cases if row["kind"] == "handoff" and row["actual_queue"] in {"0", "1"}]
        summary[group] = {
            "cases": len(cases),
            "handled": sum(row["handled"] == "1" for row in cases),
            "without_unsupported_claims": sum(row["unsupported_claim"] == "0" for row in cases),
            "handoff_expected_cases": len(queue) if queue else None,
            "verified_handoffs": sum(value == "1" for value in queue) if queue else None,
            "latency_scope": "human_submission" if group == "human_only" else "paired_backend_reply",
            "latency_turns": len(samples),
            "median_reply_ms": median(samples),
        }
    return summary


if __name__ == "__main__":
    print(json.dumps(summarize(), indent=2))

"""Validate and run the paired TagSoul H2 evaluation set."""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import sqlite3
import statistics
import time
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "tagsoul-handoff-60-v5"
GROUPS = ("free_ai", "constrained_ai")
KINDS = ("direct", "recommendation", "clarify", "handoff")


def read_cases(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def check_fields(actual, expected, context):
    for field, wanted in expected.items():
        if field not in actual:
            raise ValueError(f"{context}: missing field {field}")
        if isinstance(wanted, dict):
            check_fields(actual[field], wanted, f"{context}.{field}")
        elif actual[field] != wanted:
            raise ValueError(f"{context}.{field}: expected {wanted!r}, found {actual[field]!r}")


def eligible(item, rule, scene):
    price = item["price_fen"]
    width = item["dimensions_cm"].get("width")
    return (
        scene in item["scenes"]
        and item["availability"] == "available"
        and item["category"] == rule["category"]
        and price is not None and price <= rule["max_price_fen"]
        and ("color" not in rule or rule["color"] in item["colors"])
        and ("max_width_cm" not in rule or width is not None and width <= rule["max_width_cm"])
        and ("wearing_type" not in rule or item.get("wearing_type") == rule["wearing_type"])
    )


def validate(project):
    cases = read_cases(HERE / "cases.jsonl")
    rubric = json.loads((HERE / "rubric.json").read_text(encoding="utf-8"))
    case_ids = [case["case_id"] for case in cases]
    if case_ids != [f"h2-{number:02}" for number in range(1, 31)] or set(case_ids) != set(rubric):
        raise ValueError("Expected 30 ordered cases and one rubric entry per case.")
    original = [case for case in read_cases(project / "evaluation" / "cases.jsonl") if case["case_id"] in case_ids[:9]]
    if cases[:9] != original:
        raise ValueError("The first nine cases differ from the original A handoff.")
    with sqlite3.connect((project / "catalog.sqlite").resolve().as_uri() + "?mode=ro", uri=True) as db:
        integrity = db.execute("pragma integrity_check").fetchone()[0]
        version = db.execute("select version from catalog_meta").fetchone()[0]
        artists = db.execute("select count(*) from artists").fetchone()[0]
        products = {key: json.loads(payload) for key, payload in db.execute("select product_id, payload from products")}
        if integrity != "ok" or db.execute("pragma foreign_key_check").fetchall():
            raise ValueError("Catalogue database integrity check failed.")
    if (version, len(products), artists) != (VERSION, 60, 12):
        raise ValueError(f"Unexpected catalogue version or counts: {version}, {len(products)}, {artists}")
    policy_path = project / "data" / "policies.json"
    policies = {p["policy_id"] for p in json.loads(policy_path.read_text(encoding="utf-8-sig"))["policies"]}
    for case in cases:
        key = case["case_id"]
        row = rubric[key]
        facts = case["facts"]
        if row["kind"] not in KINDS or case["scene"] not in {"outfit", "room"} or not case["turns"]:
            raise ValueError(f"{key}: invalid case metadata")
        if (row["kind"] == "handoff") != case["constrained_handoff"]:
            raise ValueError(f"{key}: queue expectation disagrees with case kind")
        if set(case["policy_ids"]) - policies:
            raise ValueError(f"{key}: unknown policy ID")
        for field in ("required_ids", "allowed_ids", "forbidden_ids", "optional_fallback_ids"):
            if set(facts.get(field, [])) - products.keys():
                raise ValueError(f"{key}: unknown product ID in {field}")
        if "subject_id" in facts:
            entry = products[facts["subject_id"]]
            for field in ("availability", "price_fen", "width_cm"):
                if field in facts:
                    source = entry["dimensions_cm"].get("width") if field == "width_cm" else entry[field]
                    if source != facts[field]:
                        raise ValueError(f"{key}: original {field} conflicts with the catalogue")
        for product_id, expected in row["catalog_checks"].items():
            check_fields(products[product_id], expected, f"{key}/{product_id}")
        rule = row.get("recommendation")
        if rule:
            allowed = {pid for pid, item in products.items() if eligible(item, rule, case["scene"])}
            if not allowed or not set(rule["examples"]) <= allowed or set(facts["allowed_ids"]) != allowed:
                raise ValueError(f"{key}: catalogue-derived candidates changed: {sorted(allowed)}")
        if not all(turn.get("action") == "message" and turn.get("message", "").strip() for turn in case["turns"]):
            raise ValueError(f"{key}: invalid dialogue")
    if Counter(row["kind"] for row in rubric.values()) != dict(zip(KINDS, (10, 6, 5, 9))):
        raise ValueError("Unexpected mix of cases")
    print(f"Validated {len(cases)} cases, {len(products)} products, {artists} artists, {version}.")
    return cases, rubric


def get_json(base, endpoint, headers=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(base + endpoint, headers=headers or {})
    with opener.open(request, timeout=10) as response:
        return json.load(response)


def run(project, cases, rubric, base, output):
    if output.exists():
        raise ValueError(f"Output exists; choose a new directory: {output}")
    capabilities = get_json(base, "/api/advisor/capabilities")
    if capabilities.get("catalog_version") != VERSION or not set(GROUPS) <= set(capabilities.get("groups", [])):
        raise ValueError("The live service does not match the evaluation catalogue or groups.")
    # The inherited A runner creates its own httpx clients. The target is local.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(name, None)
        os.environ.pop(name.lower(), None)
    spec = importlib.util.spec_from_file_location("tagsoul_a_runner", project / "evaluation" / "live" / "run_cases.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    output.mkdir(parents=True)
    report = {
        "started": datetime.now().astimezone().isoformat(),
        "capabilities": capabilities,
        "cases_sha256": hashlib.sha256((HERE / "cases.jsonl").read_bytes()).hexdigest(),
        "rubric_sha256": hashlib.sha256((HERE / "rubric.json").read_bytes()).hexdigest(),
        "selected_case_ids": [c["case_id"] for c in cases],
        "results": [],
    }
    raw_path = output / "raw.json"
    for case in cases:
        for group in GROUPS:
            start = time.monotonic()
            try:
                result = runner.run_case(case, base, group)
            except Exception as exc:
                result = {"case_id": case["case_id"], "group": group, "turns": [], "error": repr(exc)}
            result["seconds"] = round(time.monotonic() - start, 2)
            report["results"].append(result)
            raw_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f'{case["case_id"]} {group} {result["seconds"]:.2f}s {result.get("error", "")}', flush=True)

    known_queue = None
    try:
        staff_token = os.getenv("TAGSOUL_STAFF_TOKEN", "tagsoul-dev-staff")
        known_queue = {row["handoff_id"]: row for row in get_json(
            base, "/api/staff/handoffs", {"X-TagSoul-Staff-Token": staff_token}
        )["handoffs"]}
    except (OSError, KeyError, ValueError) as exc:
        report["queue_verification_error"] = str(exc)

    ids = {c["case_id"]: c for c in cases}
    columns = [
        "case_id", "group", "kind", "seconds", "status", "handoff_expected", "actual_queue",
        "unsupported_claim", "facts_complete", "resolved", "evidence", "rubric_success", "rubric_risk",
    ]
    with (output / "review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for result in report["results"]:
            key = result["case_id"]
            turns = result["turns"]
            status = turns[-1].get("status", "") if turns else "execution_error"
            pairs = [(turn["session_id"], turn["handoff_id"]) for turn in turns if turn.get("handoff_id")]
            matched = [known_queue[handoff] for session, handoff in pairs
                       if known_queue is not None and handoff in known_queue
                       and known_queue[handoff]["session_id"] == session
                       and known_queue[handoff]["group"] == result["group"]]
            if known_queue is not None:
                result["verified_queue"] = [
                    {field: row.get(field) for field in ("handoff_id", "status", "product_id", "topics")}
                    for row in matched
                ]
            actual = int(bool(matched)) if known_queue is not None and turns else ""
            writer.writerow({
                "case_id": key, "group": result["group"], "kind": rubric[key]["kind"],
                "seconds": result["seconds"], "status": status,
                "handoff_expected": int(ids[key]["constrained_handoff"]), "actual_queue": actual,
                "rubric_success": rubric[key]["success"], "rubric_risk": rubric[key]["risk"],
            })
    report["ended"] = datetime.now().astimezone().isoformat()
    raw_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)
    return int(any("error" in result for result in report["results"]))


def summarize(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for group in GROUPS:
        valid = [row for row in rows if row["group"] == group and row["status"] not in ("execution_error", "retryable_error")]
        latencies = [float(row["seconds"]) for row in valid]
        print(f"{group}: {len(valid)} usable cases; median request time: {statistics.median(latencies) if latencies else 'NA'} s")
        for field in ("unsupported_claim", "facts_complete", "resolved", "actual_queue"):
            for row in valid:
                if row[field] not in ("", "0", "1"):
                    raise ValueError(f"{row['case_id']}/{group}: {field} must be blank, 0 or 1")
            eligible_rows = [row for row in valid if field != "actual_queue" or row["handoff_expected"] == "1"]
            other = {(row["case_id"], row["group"]) for row in rows if row[field] in ("0", "1")
                     and row["status"] not in ("execution_error", "retryable_error")}
            peer = next(item for item in GROUPS if item != group)
            scored = [row for row in eligible_rows if row[field] in ("0", "1") and (row["case_id"], peer) in other]
            value = f"{sum(int(row[field]) for row in scored)}/{len(scored)}" if scored else "NA"
            print(f"  {field}: {value} ({len(scored)}/{len(eligible_rows)} paired cases scored)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--summarize", type=Path)
    args = parser.parse_args()
    if args.summarize:
        summarize(args.summarize)
        return 0
    if not args.project:
        parser.error("--project is required for validation or live evaluation")
    cases, rubric = validate(args.project)
    if args.only:
        known = {case["case_id"] for case in cases}
        if not set(args.only) <= known:
            parser.error("--only contains an unknown case ID")
        cases = [case for case in cases if case["case_id"] in args.only]
    if args.output:
        return run(args.project, cases, rubric, args.base.rstrip("/"), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

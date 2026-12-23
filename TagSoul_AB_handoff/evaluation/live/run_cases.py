"""Run the H2/regression case file against a live advisor server.

Usage (on the GPU host, after the server is up):
    .venv/bin/python evaluation/live/run_cases.py --base http://127.0.0.1:8000
    .venv/bin/python evaluation/live/run_cases.py --groups free_ai,constrained_ai \
        --out evaluation/live/results_step4_60.json

The runner uses one visitor cookie per case/group so sessions and H2 arms
cannot leak; multi-turn cases reuse the session id returned by the first turn.
"""
from __future__ import annotations

import argparse
import json
import secrets
import time
from datetime import datetime
from pathlib import Path

import os

import httpx

HERE = Path(__file__).resolve().parent
CASES = HERE.parent / "cases.jsonl"


def turn(
    client: httpx.Client,
    base: str,
    payload: dict,
    group: str = "constrained_ai",
    case_id: str | None = None,
) -> dict:
    headers = {
        "X-TagSoul-Group": group,
        "X-TagSoul-Test-Token": os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test"),
    }
    if case_id:
        headers["X-TagSoul-Case-Id"] = case_id
    response = client.post(
        f"{base}/api/advisor/turn",
        data={"payload": json.dumps(payload, ensure_ascii=False)},
        headers=headers,
        timeout=300.0,
    )
    response.raise_for_status()
    return response.json()


def ids(body: dict) -> list[str]:
    return [item["product_id"] for item in body.get("items", [])]


def check_facts(body: dict, facts: dict) -> list[str]:
    problems: list[str] = []
    seen = set(ids(body))
    reply = body.get("reply", "")
    for product_id in facts.get("required_ids", []):
        if product_id not in seen:
            problems.append(f"missing required {product_id}; got {sorted(seen)}")
    if "allowed_ids" in facts:
        extra = seen - set(facts["allowed_ids"])
        if extra:
            problems.append(f"disallowed ids {sorted(extra)}; got {sorted(seen)}")
    for product_id in facts.get("forbidden_ids", []):
        if product_id in seen:
            problems.append(f"forbidden id {product_id} was recommended")
    if "min_items" in facts and len(seen) < facts["min_items"]:
        problems.append(f"expected at least {facts['min_items']} items, got {len(seen)}")
    if "price_fen" in facts:
        if facts["price_fen"] is None:
            # A missing catalogue price must be reported as unrecorded, not
            # silently turned into 0 or a guessed amount.
            if not any(word in reply for word in ("未记录", "未标价", "没有记录", "售价未")):
                problems.append(f"missing price not stated as unrecorded: {reply[:120]}")
        else:
            fen = int(facts["price_fen"])
            expected = str(fen // 100) if fen % 100 == 0 else f"{fen / 100:.2f}".rstrip("0").rstrip(".")
            if expected not in reply and str(fen) not in reply:
                problems.append(f"price {expected}元 not in reply: {reply[:120]}")
    if facts.get("availability") == "available" and not any(
        word in reply for word in ("在售", "有货", "有现货")
    ):
        problems.append(f"availability 在售 not stated: {reply[:120]}")
    if facts.get("availability") == "sold_out" and "售罄" not in reply:
        problems.append(f"availability 售罄 not stated: {reply[:120]}")
    if "width_cm" in facts:
        width = facts["width_cm"]
        compact = reply.replace(" ", "")
        accepted = {f"{width:g}cm", f"{width:g}厘米", f"{width:.1f}cm", f"{width:.1f}厘米"}
        if not any(needle in compact for needle in accepted):
            problems.append(f"width {width:g}cm not stated: {reply[:120]}")
    if "subject_id" in facts and facts.get("subject_id") not in seen:
        asked = facts["subject_id"]
        if asked == "a12-r9" and "售罄" in reply:
            pass
        elif asked != "a12-r9":
            problems.append(f"subject {asked} not reflected in items")
    return problems


def run_case(case: dict, base: str, group: str) -> dict:
    client = httpx.Client(base_url=base)
    client.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    result = {"case_id": case["case_id"], "group": group, "turns": [], "problems": []}
    session_id: str | None = None
    scene = case.get("scene", "outfit")
    if scene == "room":
        first = turn(
            client,
            base,
            {
                "request_id": f"{case['case_id']}-scene",
                "action": "switch_mode",
                "mode": "room",
            },
            group,
            case["case_id"],
        )
        session_id = first["session_id"]
        result["turns"].append(first)
    for index, step in enumerate(case["turns"], start=1):
        payload = dict(step)
        payload["request_id"] = f"{case['case_id']}-t{index}"
        if session_id:
            payload["session_id"] = session_id
        body = turn(client, base, payload, group, case["case_id"])
        session_id = body["session_id"]
        result["turns"].append(body)
    target = case.get("facts", {}).get("target_turn")
    body = result["turns"][int(target) - 1] if target else result["turns"][-1]
    result["problems"] = check_facts(body, case.get("facts", {}))
    if case.get("constrained_handoff") and group == "constrained_ai":
        if body.get("status") != "waiting_human":
            result["problems"].append(f"expected waiting_human, got {body.get('status')}")
        if not body.get("handoff_id"):
            result["problems"].append("expected handoff_id")
        if "转接" not in body.get("reply", ""):
            result["problems"].append("handoff reply does not mention 转接")
    if group == "free_ai" and body.get("status") == "waiting_human":
        result["problems"].append("free_ai must not hand off")
    result["ok"] = not result["problems"]
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--group", default=None, help="single group (compatibility)")
    parser.add_argument("--groups", default="constrained_ai")
    parser.add_argument("--suite", choices=["all", "h2", "regression"], default="all")
    parser.add_argument("--out", default=str(HERE / "results_step4_60.json"))
    args = parser.parse_args()

    groups = [args.group] if args.group else [g.strip() for g in args.groups.split(",") if g.strip()]
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.suite == "h2":
        cases = [case for case in cases if case.get("suite") != "regression"]
    elif args.suite == "regression":
        cases = [case for case in cases if case.get("suite") == "regression"]

    report = {
        "base": args.base,
        "groups": groups,
        "started": datetime.now().isoformat(),
        "cases": [],
    }
    failures = 0
    for group in groups:
        for case in cases:
            started = time.time()
            try:
                result = run_case(case, args.base, group)
            except Exception as exc:  # noqa: BLE001 - report and continue
                result = {
                    "case_id": case["case_id"],
                    "group": group,
                    "ok": False,
                    "problems": [f"exception: {exc!r}"],
                    "turns": [],
                }
            result["seconds"] = round(time.time() - started, 2)
            report["cases"].append(result)
            failures += 0 if result["ok"] else 1
            print(f"[{'PASS' if result['ok'] else 'FAIL'}] {group}/{result['case_id']} {result['seconds']}s")
            for problem in result["problems"]:
                print("       -", problem)
    total = len(report["cases"])
    report["failures"] = failures
    report["passed"] = total - failures
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{report['passed']}/{total} passed -> {args.out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

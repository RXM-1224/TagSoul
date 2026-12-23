"""Concurrency probe: same request_id must be replayed, not computed twice."""
from __future__ import annotations

import json
import secrets
import sys
import threading

import os

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
HEADERS = {"X-TagSoul-Group": "constrained_ai", "X-TagSoul-Test-Token": os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test")}


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=300.0)
    client.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    setup = client.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({"request_id": "c-0", "message": "预算200元以内，想要银色耳钉"}, ensure_ascii=False)},
        headers=HEADERS,
    ).json()
    session_id = setup["session_id"]

    payload = {
        "request_id": "c-select",
        "session_id": session_id,
        "action": "select",
        "message": "第一件",
    }
    barrier = threading.Barrier(2)
    results: list[tuple[int, str, dict]] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        response = client.post(
            "/api/advisor/turn",
            data={"payload": json.dumps(payload, ensure_ascii=False)},
            headers=HEADERS,
        )
        with lock:
            results.append((response.status_code, response.headers.get("X-TagSoul-Replayed"), response.json()))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    failures: list[str] = []
    if any(status != 200 for status, _, _ in results):
        failures.append(f"status codes {[status for status, _, _ in results]}")
    plans = [body["plan"] for _, _, body in results]
    if not (plans[0] == plans[1]):
        failures.append(f"plans differ: {plans}")
    flags = sorted(str(flag) for _, flag, _ in results)
    if flags != ["false", "true"]:
        failures.append(f"replay flags {flags}")

    # Different visitors must not share an idempotency record.
    other = httpx.Client(base_url=BASE, timeout=300.0)
    other.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    other_setup = other.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({"request_id": "c0-other", "message": "预算200元以内，想要银色耳钉"}, ensure_ascii=False)},
        headers=HEADERS,
    ).json()
    other_response = other.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({**payload, "session_id": other_setup["session_id"], "message": "第二件"}, ensure_ascii=False)},
        headers=HEADERS,
    )
    other_body = other_response.json()
    expected_other = [item["product_id"] for item in other_setup["items"]][1]
    if other_body.get("plan", {}).get("selected_ids") != [expected_other]:
        failures.append(f"visitor isolation broken: {other_body.get('plan')} expected {expected_other}")
    if other_response.headers.get("X-TagSoul-Replayed") != "false":
        failures.append("other visitor replayed another visitor's request")

    report = {"failures": failures, "flags": flags, "plans": plans}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

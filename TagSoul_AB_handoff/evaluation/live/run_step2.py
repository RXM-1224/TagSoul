"""Step-2 flow probe: selection, switch, idempotency and explore on a live server."""
from __future__ import annotations

import json
import secrets
import sys

import os

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
TOKEN = os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test")


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=300.0)
    visitor = "vis_" + secrets.token_urlsafe(12)
    client.cookies.set("tagsoul_visitor", visitor)
    headers = {"X-TagSoul-Group": "constrained_ai", "X-TagSoul-Test-Token": TOKEN}
    failures: list[str] = []

    def call(payload: dict) -> tuple[httpx.Response, dict]:
        response = client.post(
            "/api/advisor/turn",
            data={"payload": json.dumps(payload, ensure_ascii=False)},
            headers=headers,
        )
        return response, response.json()

    def ids(body: dict) -> list[str]:
        return [item["product_id"] for item in body.get("items", [])]

    def expect(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    response, first = call({"request_id": "s2-1", "message": "预算200元以内，想要银色耳钉"})
    session_id = first["session_id"]
    expect({"a03-r9", "a03-r10"} <= set(ids(first)), f"initial items {ids(first)}")

    _, second = call({"request_id": "s2-2", "session_id": session_id, "message": "预算降到120元"})
    expect(ids(second)[0] == "a03-r9", f"budget filter items {ids(second)}")

    select_payload = {
        "request_id": "s2-3",
        "session_id": session_id,
        "action": "select",
        "message": "第一件",
    }
    response, third = call(select_payload)
    expect(third["status"] == "ok", f"select status {third['status']} {third.get('reply')}")
    expect(third["plan"]["selected_ids"] == ["a03-r9"], f"selected {third['plan']}")
    expect(third["plan"]["remaining_budget_fen"] == 2200, f"remaining {third['plan']}")

    replay_response, replay = call(select_payload)
    expect(replay_response.headers.get("X-TagSoul-Replayed") in ("1", "true"), "replayed header missing")
    expect(replay["plan"] == third["plan"], "replayed body differs")

    conflict_response, _ = call({**select_payload, "message": "第二件"})
    expect(conflict_response.status_code == 409, f"conflict status {conflict_response.status_code}")

    _, expensive = call(
        {
            "request_id": "s2-4",
            "session_id": session_id,
            "action": "select",
            "product_id": "a03-r10",
        }
    )
    expect(expensive["status"] == "clarify" and expensive["code"] == "budget_exceeded",
           f"expensive select {expensive['status']} {expensive['code']}")

    _, removed = call({"request_id": "s2-5", "session_id": session_id, "action": "remove", "product_id": "a03-r9"})
    expect(removed["plan"]["selected_ids"] == [], f"remove selected {removed['plan']}")
    expect(removed["plan"]["remaining_budget_fen"] == 12000, f"remove remaining {removed['plan']}")

    _, room = call({"request_id": "s2-6", "session_id": session_id, "action": "switch_mode", "mode": "room"})
    expect(room["mode"] == "room", f"switch room {room['mode']}")
    _, room_select = call(
        {
            "request_id": "s2-7",
            "session_id": session_id,
            "action": "select",
            "product_id": "a07-r19",
        }
    )
    expect(room_select["plan"]["selected_ids"] == ["a07-r19"], f"room select {room_select['plan']}")
    expect(room_select["plan"]["remaining_budget_fen"] is None, f"room remaining {room_select['plan']}")

    _, back = call({"request_id": "s2-8", "session_id": session_id, "action": "switch_mode", "mode": "outfit"})
    expect(back["mode"] == "outfit", f"back mode {back['mode']}")
    expect(back["profile"]["budget_max_fen"] == 12000, f"budget not preserved {back['profile']}")
    expect(back["plan"]["selected_ids"] == [], f"outfit selection leaked {back['plan']}")

    _, explore = call(
        {
            "request_id": "s2-9",
            "session_id": session_id,
            "action": "explore",
            "message": "预算200元，想看看不一样的银色耳钉",
        }
    )
    kinds = [item.get("kind") for item in explore.get("items", [])]
    expect("explore" in kinds, f"no explore card: {kinds} / {explore.get('reply')}")
    expect(len(explore.get("items", [])) <= 3, f"too many cards {len(explore.get('items', []))}")

    report = {"session_id": session_id, "failures": failures, "explore_reply": explore.get("reply")}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

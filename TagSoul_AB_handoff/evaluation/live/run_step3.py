"""Step 3 live checks: natural-language scene/ordinal, fixed groups, handoff."""
from __future__ import annotations

import argparse
import json
import secrets
from datetime import datetime
from pathlib import Path

import os

import httpx

HERE = Path(__file__).resolve().parent


def make_client(base: str) -> httpx.Client:
    client = httpx.Client(base_url=base, timeout=300.0)
    client.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    return client


def post(
    client: httpx.Client,
    payload: dict,
    group: str = "constrained_ai",
    case_id: str | None = None,
    image: Path | None = None,
) -> dict:
    headers = {"X-TagSoul-Group": group, "X-TagSoul-Test-Token": os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test")}
    if case_id:
        headers["X-TagSoul-Case-Id"] = case_id
    data = {"payload": json.dumps(payload, ensure_ascii=False)}
    files = None
    if image is not None:
        files = {"image": (image.name, image.read_bytes(), "image/png")}
    response = client.post("/api/advisor/turn", data=data, headers=headers, files=files)
    response.raise_for_status()
    return response.json()


def ids(body: dict) -> list[str]:
    return [item["product_id"] for item in body.get("items", [])]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--image", default="")
    parser.add_argument("--out", default=str(HERE / "results_step3_60.json"))
    args = parser.parse_args()

    checks: list[dict] = []

    def record(name: str, condition: bool, detail: str) -> None:
        checks.append({"check": name, "ok": bool(condition), "detail": detail})

    # 1. First message with room intent, no switch_mode.
    client = make_client(args.base)
    room = post(
        client,
        {
            "request_id": "s3-room-1",
            "message": "新家书桌一角想放摆件或水瓶，预算180元，宽20厘米以内",
        },
        case_id="s3-room",
    )
    record(
        "first-message-room",
        room.get("mode") == "room"
        and room.get("profile", {}).get("budget_max_fen") == 18000
        and room.get("profile", {}).get("max_width_cm") == 20
        and set(ids(room)) <= {"a05-r12", "a07-r19"}
        and bool(ids(room)),
        json.dumps({"mode": room.get("mode"), "ids": ids(room), "profile": room.get("profile")}, ensure_ascii=False),
    )
    snapshot = client.get(f"/api/advisor/session/{room['session_id']}").json()
    record("first-message-room-persisted", snapshot.get("mode") == "room", snapshot.get("mode", ""))

    # 2. Ordinal in ordinary chat reads the actual second displayed shape.
    client = make_client(args.base)
    first = post(
        client,
        {"request_id": "s3-ord-1", "message": "预算200元以内，想要银色耳钉"},
        case_id="s3-ordinal",
    )
    second_id = ids(first)[1]
    second = post(
        client,
        {
            "request_id": "s3-ord-2",
            "session_id": first["session_id"],
            "message": "第二件的形状我喜欢",
        },
        case_id="s3-ordinal",
    )
    product = httpx.get(f"{args.base}/api/products/{second_id}").json()
    record(
        "ordinal-shape",
        second.get("profile", {}).get("shapes") == list(product.get("shapes") or [])
        and second.get("profile", {}).get("budget_max_fen") == 20000
        and second.get("profile", {}).get("categories") == ["earring"],
        json.dumps({"second": second_id, "shapes": second.get("profile", {}).get("shapes")}, ensure_ascii=False),
    )
    select = post(
        client,
        {
            "request_id": "s3-ord-3",
            "session_id": first["session_id"],
            "message": "把第二件加入清单",
        },
        case_id="s3-ordinal",
    )
    expected = (second.get("items") or [{}])[1].get("product_id")
    record(
        "ordinal-select",
        select.get("plan", {}).get("selected_ids") == [expected],
        json.dumps({"expected": expected, "selected": select.get("plan", {}).get("selected_ids")}),
    )

    # 3. Group is fixed at session creation and survives a scene switch.
    client = make_client(args.base)
    human = post(client, {"request_id": "s3-g-1", "message": "你好，想看看耳钉"}, group="human_only", case_id="s3-group")
    human_id = human["session_id"]
    switched = post(
        client,
        {"request_id": "s3-g-2", "session_id": human_id, "action": "switch_mode", "mode": "room"},
        group="constrained_ai",
        case_id="s3-group",
    )
    record(
        "group-fixed",
        human.get("group") == "human_only"
        and switched.get("group") == "human_only"
        and switched.get("mode") == "room",
        json.dumps({"human": human.get("group"), "after_switch": switched.get("group"), "mode": switched.get("mode")}),
    )
    snapshot = client.get(f"/api/advisor/session/{human_id}").json()
    record("group-in-snapshot", snapshot.get("group") == "human_only", snapshot.get("group", ""))

    # 4. Human-only turn must not call the model: the log has no model version.
    logs = client.get(
        "/api/advisor/logs",
        params={"session_id": human_id},
        headers={"X-TagSoul-Test-Token": os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test")},
    ).json()["logs"]
    record(
        "human-only-model-zero",
        bool(logs) and all(item.get("model_version") is None for item in logs),
        json.dumps([{ "status": item.get("status"), "model": item.get("model_version")} for item in logs], ensure_ascii=False),
    )

    # 5. Policy handoff: request id, queue, idempotent staff reply, snapshot.
    client = make_client(args.base)
    policy = post(
        client,
        {"request_id": "s3-h-1", "message": "这个能打八折留货吗"},
        case_id="s3-handoff",
    )
    handoff_id = policy.get("handoff_id")
    staff_headers = {"X-TagSoul-Staff-Token": os.getenv("TAGSOUL_STAFF_TOKEN", "tagsoul-dev-staff")}
    queue = client.get("/api/staff/handoffs?status=pending", headers=staff_headers).json()["handoffs"]
    reply = client.post(
        f"/api/staff/handoffs/{handoff_id}/reply",
        json={"message": "可以打八折，留货到周五。"},
        headers=staff_headers,
    )
    retry = client.post(
        f"/api/staff/handoffs/{handoff_id}/reply",
        json={"message": "可以打八折，留货到周五。"},
        headers=staff_headers,
    )
    answered = client.get(f"/api/advisor/session/{policy['session_id']}").json()
    record(
        "policy-handoff",
        policy.get("status") == "waiting_human"
        and any(item["handoff_id"] == handoff_id and item.get("request_id") == "s3-h-1" for item in queue)
        and reply.status_code == 200
        and retry.status_code == 200
        and "八折" in answered.get("reply", ""),
        json.dumps({"handoff": handoff_id, "reply": answered.get("reply", "")[:80]}, ensure_ascii=False),
    )

    # 6. Optional real image: clue is a proposal until the customer confirms.
    if args.image:
        image_path = Path(args.image)
        client = make_client(args.base)
        image_turn = post(
            client,
            {"request_id": "s3-i-1", "message": "类似照片里的耳钉，预算120元"},
            case_id="s3-image",
            image=image_path,
        )
        confirmed = post(
            client,
            {
                "request_id": "s3-i-2",
                "session_id": image_turn["session_id"],
                "message": "确认，预算120元，耳钉",
            },
            case_id="s3-image",
        )
        record(
            "image-confirm-first",
            image_turn.get("status") == "clarify"
            and image_turn.get("code") == "image_confirmation"
            and image_turn.get("profile", {}).get("colors") == [],
            image_turn.get("reply", "")[:100],
        )
        record(
            "image-confirm-then-recommend",
            confirmed.get("status") == "ok" and bool(ids(confirmed)),
            json.dumps({"ids": ids(confirmed), "profile": confirmed.get("profile")}, ensure_ascii=False),
        )

    failures = [item for item in checks if not item["ok"]]
    report = {
        "base": args.base,
        "started": datetime.now().isoformat(),
        "checks": checks,
        "passed": len(checks) - len(failures),
        "failures": len(failures),
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in checks:
        print(f"[{'PASS' if item['ok'] else 'FAIL'}] {item['check']}: {item['detail'][:160]}")
    print(f"\n{report['passed']}/{len(checks)} passed -> {args.out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

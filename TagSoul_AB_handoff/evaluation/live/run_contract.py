"""Contract smoke test for the B/C hand-off (no model call)."""
from __future__ import annotations

import argparse
import json
import secrets

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--expect-version", default="0.5.4")
    args = parser.parse_args()
    base = args.base
    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    c = httpx.Client(base_url=base, timeout=60.0)
    caps = c.get("/api/advisor/capabilities").json()
    record(
        "capabilities",
        caps.get("app_version") == args.expect_version
        and caps.get("group_scope") == "session"
        and set(caps.get("groups") or []) == {"human_only", "free_ai", "constrained_ai"},
        json.dumps({k: caps.get(k) for k in ("app_version", "model", "ranker", "group_scope")}, ensure_ascii=False),
    )

    products = c.get("/api/products").json()
    image = c.get("/images/a03-r9.webp")
    record("catalog-and-images", len(products) == 60 and image.status_code == 200, f"{len(products)} products, image {image.status_code}")

    bad_group = c.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({"request_id": "ct-1", "message": "你好"})},
        headers={"X-TagSoul-Group": "free_ai"},
    )
    record("group-override-without-token", bad_group.status_code == 403, str(bad_group.status_code))

    record("staff-queue-requires-token", c.get("/api/staff/handoffs").status_code == 401)
    record("logs-require-token", c.get("/api/advisor/logs").status_code == 401)

    invalid = c.post("/api/advisor/turn", data={"payload": "{}"})
    record("invalid-payload-422", invalid.status_code == 422, str(invalid.status_code))

    oversized = c.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({"request_id": "ct-big", "message": "看图"}, ensure_ascii=False)},
        files={"image": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 10), "image/png")},
    )
    record("image-size-limit", oversized.status_code == 413, str(oversized.status_code))

    alice = httpx.Client(base_url=base, timeout=60.0)
    alice.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    turn = alice.post(
        "/api/advisor/turn",
        data={"payload": json.dumps({"request_id": "ct-alice", "message": "预算200元银色耳钉"}, ensure_ascii=False)},
    )
    session_id = turn.json()["session_id"]
    bob = httpx.Client(base_url=base, timeout=60.0)
    bob.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    record("session-visitor-isolation", bob.get(f"/api/advisor/session/{session_id}").status_code == 404)

    failures = [item for item in checks if not item["ok"]]
    for item in checks:
        print(f"[{'PASS' if item['ok'] else 'FAIL'}] {item['check']}: {item['detail']}")
    print(f"{len(checks) - len(failures)}/{len(checks)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

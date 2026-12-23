#!/usr/bin/env python3
"""TagSoul 联调预检（Python 版，没有 Node 时用）。

用法：
    python3 check_backend.py
    python3 check_backend.py http://127.0.0.1:8000
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

BASE = (
    sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TAGSOUL_BACKEND", "http://127.0.0.1:8000")
).rstrip("/")
EXPECTED_VERSION = os.environ.get("EXPECTED_APP_VERSION", "0.5.4")
TIMEOUT = 25
results: list[dict] = []


def log(line: str) -> None:
    print(line)


def record(ok: bool, name: str, detail: str = "") -> None:
    results.append({"ok": ok, "name": name, "detail": detail})
    log(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")


def request(path: str, method: str = "GET", body: bytes | None = None, headers: dict | None = None):
    req = urllib.request.Request(BASE + path, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def request_json(path: str, method: str = "GET", body: bytes | None = None, headers: dict | None = None):
    status, data, _ = request(path, method, body, headers)
    try:
        return status, json.loads(data.decode("utf-8")) if data else None
    except Exception:
        return status, None


def main() -> None:
    log(f"TagSoul 联调预检：{BASE}")
    log("")

    capabilities = None
    ready = None
    ready_status = None
    products = None
    turn = None

    try:
        status, capabilities = request_json("/api/advisor/capabilities")
        if status != 200:
            record(False, "能力接口", f"HTTP {status}")
        else:
            log(
                f"      app={capabilities.get('app_version', '?')}  "
                f"catalog={capabilities.get('catalog_version', '?')}  "
                f"model={capabilities.get('model', '?')}  "
                f"ranker={capabilities.get('ranker', '?')}"
            )
            _, _, capabilities_headers = request("/api/advisor/capabilities")
            capabilities_type = capabilities_headers.get("Content-Type", "") if capabilities_headers else ""
            record("application/json" in capabilities_type, "能力接口返回 JSON",
                   "" if "application/json" in capabilities_type else (capabilities_type or "缺少 Content-Type"))
            record(capabilities.get("app_version") == EXPECTED_VERSION, f"应用版本 {EXPECTED_VERSION}",
                   "" if capabilities.get("app_version") == EXPECTED_VERSION
                   else f"是 {capabilities.get('app_version', '未知')}，需要 {EXPECTED_VERSION}；不要接旧版本入口")
            record(capabilities.get("catalog_version") == "tagsoul-handoff-60-v5", "目录版本 tagsoul-handoff-60-v5",
                   "" if capabilities.get("catalog_version") == "tagsoul-handoff-60-v5"
                   else f"是 {capabilities.get('catalog_version', '未知')}")
    except Exception as error:  # noqa: BLE001
        record(False, "能力接口", f"连不上 {BASE}：{error}")

    try:
        ready_status, ready = request_json("/readyz")
        _, _, ready_headers = request("/readyz")
        ready_type = ready_headers.get("Content-Type", "") if ready_headers else ""
        ollama = bool(ready and ready.get("checks", {}).get("ollama_model") is True)
        ready_state = bool(ready and ready.get("status") == "ready")
        if ready_status == 200 and "application/json" in ready_type and ollama and ready_state:
            record(True, "模型就绪", "/readyz 200 JSON，status=ready，ollama_model=true")
        else:
            record(
                False,
                "模型就绪",
                f"/readyz {ready_status}，content-type={ready_type or '?'}，status={ready.get('status') if ready else '?'}，"
                f"ollama_model={ready.get('checks', {}).get('ollama_model') if ready else '?'}；现在打开网页会是规则文案",
            )
    except Exception as error:  # noqa: BLE001
        record(False, "模型就绪", f"/readyz 请求失败：{error}")

    try:
        _, products = request_json("/api/products")
        count = len(products) if isinstance(products, list) else None
        record(count == 60, "目录商品数 60", "" if count == 60 else f"是 {count}，需要 60")
    except Exception as error:  # noqa: BLE001
        record(False, "目录商品数", f"请求失败：{error}")

    try:
        boundary = "----tagsoul" + uuid.uuid4().hex
        payload = json.dumps(
            {
                "session_id": None,
                "request_id": f"handoff-check-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
                "action": "message",
                "message": "想要自然风的银色耳钉，120元以内",
                "mode": "outfit",
            },
            ensure_ascii=False,
        )
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="payload"\r\n\r\n'
            f"{payload}\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        status, turn = request_json(
            "/api/advisor/turn",
            method="POST",
            body=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

        items = turn.get("items") if isinstance(turn, dict) else None
        record(
            isinstance(turn, dict) and turn.get("status") == "ok" and isinstance(items, list) and len(items) > 0,
            "顾问一轮",
            f"{len(items)} 件，status={turn.get('status')}" if isinstance(turn, dict) and isinstance(items, list)
            else f"status={turn.get('status') if isinstance(turn, dict) else '?'}",
        )

        reply = turn.get("reply") if isinstance(turn, dict) else None
        if isinstance(reply, str) and reply.strip():
            log(f"      reply: {reply}")
            template = bool(re.search(r"《[^》]+》符合你确认的", reply))
            record(not template, "回复来源", "是规则模板句（《…》符合你确认的…），不是模型" if template else "不是规则模板句")
        else:
            record(False, "回复来源", "没有 reply 文本")

        image = items[0].get("image_url") if isinstance(items, list) and items and isinstance(items[0], dict) else None
        if image:
            image_status, _, _ = request(image, method="HEAD")
            record(image_status == 200, "作品图", f"{image} → {image_status}")
        else:
            record(False, "作品图", "响应里没有 image_url")
    except Exception as error:  # noqa: BLE001
        record(False, "顾问一轮", f"请求失败：{error}")

    report = {
        "base": BASE,
        "checkedAt": datetime.now(timezone.utc).isoformat(),
        "capabilities": capabilities,
        "readyz": {"status": ready_status, "body": ready},
        "productCount": len(products) if isinstance(products, list) else None,
        "turn": {
            "status": turn.get("status"),
            "reply": turn.get("reply"),
            "itemCount": len(turn.get("items") or []),
        }
        if isinstance(turn, dict)
        else None,
        "results": results,
    }
    with open("handoff-check.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)

    failed = [result for result in results if not result["ok"]]
    log("")
    if failed:
        log(f"结论：FAIL（{len(failed)} 项未通过）——先别打开网页，按上面的提示修。")
        raise SystemExit(1)
    log("结论：PASS —— 后端是真模型，可以打开网页了。")
    log("详细结果已写入 handoff-check.json。")


if __name__ == "__main__":
    main()

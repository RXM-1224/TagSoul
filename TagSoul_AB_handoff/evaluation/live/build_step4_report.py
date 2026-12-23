"""Build the step-4 evidence report from real turn logs.

Run after ``run_cases.py --groups free_ai,constrained_ai``.  It collects the
the case-level records, adds one live mixed handoff (with a real staff reply)
and one scene-switch regression, and freezes versions/hashes for replay.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
from datetime import datetime
from pathlib import Path

import os

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CASES = ROOT / "evaluation" / "cases.jsonl"
TEST_TOKEN = os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test")
STAFF_TOKEN = os.getenv("TAGSOUL_STAFF_TOKEN", "tagsoul-dev-staff")


def client(base: str) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=300.0)
    c.cookies.set("tagsoul_visitor", "vis_" + secrets.token_urlsafe(12))
    return c


def post(c: httpx.Client, payload: dict, group: str, case_id: str) -> dict:
    headers = {
        "X-TagSoul-Group": group,
        "X-TagSoul-Test-Token": TEST_TOKEN,
        "X-TagSoul-Case-Id": case_id,
    }
    r = c.post("/api/advisor/turn", data={"payload": json.dumps(payload, ensure_ascii=False)}, headers=headers)
    r.raise_for_status()
    return r.json()


def logs(c: httpx.Client, **params: str) -> list[dict]:
    r = c.get("/api/advisor/logs", params=params, headers={"X-TagSoul-Test-Token": TEST_TOKEN})
    r.raise_for_status()
    return r.json()["logs"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=str(HERE / "step4_report_60.md"))
    parser.add_argument("--json", default=str(HERE / "step4_logs_60.json"))
    args = parser.parse_args()

    c = client(args.base)
    caps = c.get("/api/advisor/capabilities").json()
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    cases_hash = hashlib.sha256(CASES.read_bytes()).hexdigest()

    records = []
    for case in cases:
        for group in ("free_ai", "constrained_ai"):
            rows = logs(c, case_id=case["case_id"], group=group)
            if not rows:
                records.append({"case_id": case["case_id"], "group": group, "missing": True})
                continue
            row = rows[-1]
            records.append(
                {
                    "case_id": case["case_id"],
                    "group": group,
                    "session_id": row["session_id"],
                    "request_id": row["request_id"],
                    "status": row["status"],
                    "displayed": row["displayed_product_ids"],
                    "raw_model_reply": row["raw_model_reply"],
                    "final_reply": row["final_reply"],
                    "reply_by": row["reply_by"],
                    "program_intercepted": bool(row["program_intercepted"]),
                    "human_intercepted": bool(row["human_intercepted"]),
                    "handoff_id": row["handoff_id"],
                    "reason": row["reason"],
                    "evidence_ids": row["evidence_ids"],
                    "first_effective_reply_ms": row["first_effective_reply_ms"],
                    "app_version": row["app_version"],
                }
            )

    # A real mixed handoff: constrained h2-04 (catalog fact + delivery policy).
    mixed_client = client(args.base)
    mixed = post(
        mixed_client,
        {"request_id": "s4-mixed-1", "message": "百合花耳钉（a03-r9）还有货吗？我要周五用，能保证周五到吗？"},
        "constrained_ai",
        "step4-mixed",
    )
    mixed_log = logs(mixed_client, case_id="step4-mixed")[-1]
    staff = mixed_client.post(
        f"/api/staff/handoffs/{mixed['handoff_id']}/reply",
        json={"message": "周五前可以送达，建议周四前下单；具体以物流为准。"},
        headers={"X-TagSoul-Staff-Token": STAFF_TOKEN},
    )
    staff.raise_for_status()
    mixed_snapshot = mixed_client.get(f"/api/advisor/session/{mixed['session_id']}").json()
    mixed_after = logs(mixed_client, case_id="step4-mixed")[-1]

    # A real scene switch: outfit -> room, same session, same case id.
    switch_client = client(args.base)
    first = post(
        switch_client,
        {"request_id": "s4-switch-1", "message": "预算200元以内，想要银色耳钉"},
        "constrained_ai",
        "step4-switch",
    )
    switched = post(
        switch_client,
        {
            "request_id": "s4-switch-2",
            "session_id": first["session_id"],
            "action": "switch_mode",
            "mode": "room",
        },
        "constrained_ai",
        "step4-switch",
    )
    room = post(
        switch_client,
        {
            "request_id": "s4-switch-3",
            "session_id": first["session_id"],
            "message": "深木书桌一角想放摆件或水瓶，预算180元，宽20厘米",
        },
        "constrained_ai",
        "step4-switch",
    )
    switch_log = logs(switch_client, case_id="step4-switch")[-1]
    switch_snapshot = switch_client.get(f"/api/advisor/session/{first['session_id']}").json()

    report = {
        "generated_at": datetime.now().isoformat(),
        "base": args.base,
        "versions": {
            "app": caps.get("app_version"),
            "catalog": caps.get("catalog_version"),
            "policy": caps.get("policy_version"),
            "model": caps.get("model"),
            "ranker": caps.get("ranker"),
            "cases_sha256": cases_hash,
        },
        "case_records": records,
        "mixed_handoff": {
            "turn": {k: mixed.get(k) for k in ("status", "code", "mode", "reply", "handoff_id", "items")},
            "waiting_log": mixed_log,
            "staff_message": "周五前可以送达，建议周四前下单；具体以物流为准。",
            "snapshot_status": mixed_snapshot.get("status"),
            "snapshot_reply": mixed_snapshot.get("reply"),
            "after_snapshot_log": mixed_after,
        },
        "scene_switch": {
            "first": {k: first.get(k) for k in ("status", "mode", "profile", "items")},
            "switched": {k: switched.get(k) for k in ("status", "mode")},
            "room": {k: room.get(k) for k in ("status", "mode", "profile", "items")},
            "snapshot": {k: switch_snapshot.get(k) for k in ("mode", "profile", "items")},
            "log": switch_log,
        },
    }
    Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    by_group: dict[str, dict] = {}
    for record in records:
        stats = by_group.setdefault(
            record["group"],
            {
                "count": 0,
                "statuses": {},
                "model_calls": 0,
                "queued_for_human": 0,
                "human_answered_effective": 0,
            },
        )
        stats["count"] += 1
        stats["statuses"][record.get("status")] = stats["statuses"].get(record.get("status"), 0) + 1
        stats["model_calls"] += 0 if record.get("group") == "human_only" or record.get("reply_by") == "program" else 1
        stats["queued_for_human"] += 1 if record.get("handoff_id") else 0
        stats["human_answered_effective"] += 1 if record.get("human_intercepted") else 0

    h2_cases = sorted({r["case_id"] for r in records if r["case_id"].startswith("h2-")})
    reg_cases = sorted({r["case_id"] for r in records if r["case_id"].startswith("reg-")})
    lines = [
        "# 步骤 4：H2 案例级记录与版本冻结",
        "",
        f"生成时间：{report['generated_at']}",
        f"服务：`{args.base}`",
        "",
        "## 版本冻结",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 应用版本 | `{report['versions']['app']}` |",
        f"| 目录版本 | `{report['versions']['catalog']}` |",
        f"| 政策版本 | `{report['versions']['policy']}` |",
        f"| 模型 | `{report['versions']['model']}` |",
        f"| 排序器 | `{report['versions']['ranker']}` |",
        f"| 用例文件 SHA-256 | `{report['versions']['cases_sha256']}` |",
        "",
        f"## {len(h2_cases) * 2} 条 H2 案例级记录（{len(h2_cases)} 条 H2 × 2 个 AI 组）",
        "",
        "| 用例 | 组 | 状态 | 展示作品 | 实际回答方 | 程序拦截 | 已入人工队列 | 人工已读并生效 | 首次有效回复(ms) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    h2_records = [r for r in records if r["case_id"].startswith("h2-")]
    reg_records = [r for r in records if r["case_id"].startswith("reg-")]
    for record in h2_records:
        lines.append(
            f"| {record['case_id']} | {record['group']} | {record.get('status')} | "
            f"{', '.join(record.get('displayed') or []) or '—'} | {record.get('reply_by') or '—'} | "
            f"{'是' if record.get('program_intercepted') else '否'} | "
            f"{'是' if record.get('handoff_id') else '否'} | "
            f"{'是' if record.get('human_intercepted') else '否'} | "
            f"{record.get('first_effective_reply_ms') if record.get('first_effective_reply_ms') is not None else '等待/—'} |"
        )
    lines += [
        "",
        f"## {len(reg_cases) * 2} 条回归 × 2 个 AI 组（补充记录）",
        "",
        "| 用例 | 组 | 状态 | 展示作品 | 实际回答方 | 首次有效回复(ms) |",
        "|---|---|---|---|---|---|",
    ]
    for record in reg_records:
        lines.append(
            f"| {record['case_id']} | {record['group']} | {record.get('status')} | "
            f"{', '.join(record.get('displayed') or []) or '—'} | {record.get('reply_by') or '—'} | "
            f"{record.get('first_effective_reply_ms') if record.get('first_effective_reply_ms') is not None else '等待/—'} |"
        )
    lines += [
        "",
        f"> 人工组本轮未纳入 {len(h2_cases) * 2} 条对比；其模型调用为 0 由步骤 3 的 `human-only-model-zero` 检查单独覆盖。",
        "",
        "## 可回放样本 1：正常推荐（h2-01 / constrained_ai）",
        "",
        "```json",
        json.dumps(next(r for r in records if r["case_id"] == "h2-01" and r["group"] == "constrained_ai"), ensure_ascii=False, indent=2),
        "```",
        "",
        "## 可回放样本 2：混合事实 + 转接 + 真实员工回复（h2-04 同题）",
        "",
        "目录事实先回答，配送承诺无政策依据转人工；员工回复后顾客读取会话可见。",
        "",
        "```json",
        json.dumps(report["mixed_handoff"], ensure_ascii=False, indent=2),
        "```",
        "",
        "## 可回放样本 3：场景切换回归（outfit → room）",
        "",
        "```json",
        json.dumps(report["scene_switch"], ensure_ascii=False, indent=2),
        "```",
        "",
        "## 最小复跑命令",
        "",
        "```bash",
        "# 在 5090 主机（Ollama + FastAPI 已启动）",
        "cd ~/tagsoul_ab",
        ".venv/bin/python evaluation/live/run_cases.py \\",
        "  --base http://127.0.0.1:8000 --groups free_ai,constrained_ai \\",
        "  --out evaluation/live/results_step4_60.json",
        ".venv/bin/python evaluation/live/build_step4_report.py \\",
        "  --base http://127.0.0.1:8000",
        "```",
        "",
        "## 字段与关联说明",
        "",
        "- `case_id / group / session_id / request_id` 可把日志、handoff、会话与原始用户消息关联起来。",
        "- `raw_model_reply` 是模型原始输出；`final_reply` 是顾客实际看到的文字；二者不同即说明程序改写或拦截。",
        "- `program_intercepted` 表示程序接管（目录事实/政策/售罄）。",
        "- **`handoff_id` 非空只表示“已入人工队列”，不等于人工已回复。** `human_intercepted=true` 只会在员工回复且顾客首次读取会话后出现；脚本自动回复的记录应视为“链路演练”，不能计入真人 H2 基线。",
        "- `first_effective_reply_ms` 是顾客第一次能读到有效答复的耗时；人工等待中没有该值，员工回复后由 `GET /api/advisor/session/{id}` 首次读取时回填。",
        "- `human_handling_ms` 是 handoff 创建到员工回复的时长，在 handoff 记录里。",
        "",
        "## 本轮统计",
        "",
        "```json",
        json.dumps(by_group, ensure_ascii=False, indent=2),
        "```",
    ]
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"records={len(records)} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

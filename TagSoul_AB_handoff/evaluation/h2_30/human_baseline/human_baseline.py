"""Prepare a human review sheet and calculate matched TagSoul results."""
import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GROUPS = ("free_ai", "constrained_ai", "human_only")
LABELS = ("自由 AI", "受约束 AI", "人工基线")
FIELDS = ("unsupported_claim", "facts_complete", "resolved")
REVIEW_FIELDS = (
    "case_id", "participant_code", "participant_role", "kind", "turns_json", "seconds",
    *FIELDS, "evidence", "rubric_success", "rubric_risk",
)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def prepare(path, dest):
    packet = load(path)
    manifest = load(ROOT / "baseline_manifest.json")
    if any(packet.get(key) != value for key, value in manifest.items()):
        raise ValueError("记录使用的题库、目录或政策版本与本评测包不一致。")
    if packet.get("source") != "human_participant" or not (
        packet.get("participant_code", "").strip() and packet.get("participant_role", "").strip()
    ):
        raise ValueError("需要匿名代号、真人填写声明及实际参与者身份。")
    cases = {case["case_id"]: case for line in (ROOT / "cases.jsonl").read_text(encoding="utf-8-sig").splitlines()
             if line.strip() and (case := json.loads(line))}
    rubric = load(ROOT / "rubric.json")
    seen = set()
    reviews = []
    for entry in packet["results"]:
        key, turns = entry["case_id"], entry["turns"]
        if key in seen or key not in cases:
            raise ValueError(f"重复或未知用例 {key}")
        seen.add(key)
        if len(turns) != len(cases[key]["turns"]) or not all(t.get("reply", "").strip() for t in turns):
            raise ValueError(f"{key} 的回答轮次不完整，请补齐后再导出。")
        times = [t["elapsed_ms"] for t in turns]
        if any(v is not None and (type(v) is not int or v < 0) for v in times):
            raise ValueError(f"{key} 有无效的计时记录。")
        reviews.append(dict(case_id=key, participant_code=packet["participant_code"],
                            participant_role=packet["participant_role"], kind=rubric[key]["kind"],
                            turns_json=json.dumps(turns, ensure_ascii=False),
                            seconds="" if None in times else sum(times)/1000,
                            rubric_success=rubric[key]["success"], rubric_risk=rubric[key]["risk"]))
    if not reviews:
        raise ValueError("尚未有完整的作答案例。")
    with dest.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows(reviews)
    print(f"已导入 {len(reviews)}/30 个案例。三项人工评分仍留空，文件为 {dest}。")


def collect(rows, label):
    result = {}
    for row in rows:
        key = row["case_id"]
        if key in result:
            raise ValueError(f"{label} 有重复题号 {key}。每个实验表格使用同一参与者的一轮记录。")
        if any(row.get(field) not in ("", "0", "1") for field in FIELDS):
            raise ValueError(f"{label} {key} 的三项评分必须是 0、1 或留空。")
        if label == "人工基线" and any(row[field] for field in FIELDS) and not row.get("evidence", "").strip():
            raise ValueError(f"请填写 {key} 的人工评分依据。")
        result[key] = row
    return result


def summarize(human_path):
    ai = csv_rows(ROOT / "ai_review.csv")
    by_group = [collect((r for r in ai if r["group"] == group), LABELS[i])
                for i, group in enumerate(GROUPS[:2])]
    human = collect(csv_rows(human_path), LABELS[-1]) if human_path else {}
    if any(key not in by_group[0] or row["kind"] != by_group[0][key]["kind"] for key, row in human.items()):
        raise ValueError("人工记录包含未知题号或题型与 AI 记录不一致。")
    by_group.append(human)
    print(f"人工记录：{len(human)}/30。下表每项使用三组均已评分的共同题目。")
    specs = [("无依据断言或承诺", "unsupported_claim", None), ("关键事实答全", "facts_complete", None),
             ("总体求助解决", "resolved", None), ("商品事实问答解决", "resolved", "direct"),
             ("正常推荐给出合格选项", "resolved", "recommendation")]
    print("| 指标 | 自由 AI | 受约束 AI | 人工基线 |")
    print("|---|---:|---:|---:|")
    for title, field, kind in specs:
        selected = [key for key, row in by_group[0].items()
                    if (kind is None or row["kind"] == kind)
                    and all(group.get(key, {}).get(field) in ("0", "1") for group in by_group)]
        result = [f"{sum(int(g[key][field]) for key in selected)}/{len(selected)}" for g in by_group] if selected else ["—"]*3
        print("| " + " | ".join([title, *result]) + " |")
    queue = []
    for g in by_group[:2]:
        applicable = [r for r in g.values() if r["handoff_expected"] == "1" and r["actual_queue"] in ("0", "1")]
        queue.append(f"{sum(int(r['actual_queue']) for r in applicable)}/{len(applicable)}" if applicable else "—")
    print("| " + " | ".join(["AI 实际转店员", *queue, "不适用，已由人工接待"]) + " |")
    print("— 表示暂无可比数据。真实成交、接手完成情况和顾客满意度不从这张表推算。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("record", type=Path)
    prepare_parser.add_argument("review", type=Path)
    summary = sub.add_parser("summary")
    summary.add_argument("review", nargs="?", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args.record, args.review)
        else:
            summarize(args.review)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()

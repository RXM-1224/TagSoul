"""Summarize adjudicated H2 case records without inventing absent outcomes."""
import argparse
import csv
import json
import math
from html import escape
from pathlib import Path
from statistics import median

GROUPS = ("human_only", "free_ai", "constrained_ai")
LABELS = ("纯人工", "自由策略 AI", "受约束 AI")
FLAGS = ("raw_error", "program_intercepted", "human_intercepted", "final_error",
         "expected_handoff", "actual_handoff", "resolved")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def flag(value):
    if value in ("", None):
        return None
    if value not in ("0", "1"):
        raise ValueError(f"期望空值、0 或 1，收到 {value!r}")
    return int(value)


def milliseconds(value):
    if value in ("", None):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("用时必须是有限的非负毫秒数")
    return number


def load_scores(path, case_ids, run_type):
    by_key = {}
    for row in read_csv(path):
        if not any(row.values()) or row["run_type"] != run_type:
            continue
        case, group = row["case_id"], row["group"]
        if case not in case_ids or group not in GROUPS:
            raise ValueError(f"未知案例或实验组 {case}/{group}")
        if (case, group) in by_key:
            raise ValueError(f"重复案例结果 {case}/{group}，请按独立批次汇总")
        if not row["session_id"] or not row["request_id"]:
            raise ValueError(f"{case}/{group} 缺少会话或请求编号")
        values = {k: flag(row[k]) for k in FLAGS}
        values["first_effective_reply_ms"] = milliseconds(row["first_effective_reply_ms"])
        values["human_handling_ms"] = milliseconds(row["human_handling_ms"])
        if values["first_effective_reply_ms"] is not None and values["resolved"] != 1:
            raise ValueError(f"{case}/{group} 未解决，不能填首次有效答复用时")
        if group == "human_only" and any(values[key] is not None for key in ("raw_error", "program_intercepted")):
            raise ValueError(f"{case}/{group} 人工组模型指标应留空")
        by_key[case, group] = values
    return by_key


def rate(rows, key):
    known = [r[key] for r in rows if r[key] is not None]
    return f"{sum(known)}/{len(known)} ({sum(known)/len(known):.1%})" if known else "未采集"


def timing(rows, key):
    values = [r[key] for r in rows if r[key] is not None]
    return f"{median(values)/1000:.2f} s (n={len(values)})" if values else "未采集"


def group_metrics(rows, expected, group):
    missed = [1 - row["actual_handoff"] for row in rows
              if row["expected_handoff"] == 1 and row["actual_handoff"] is not None]
    return [
        f"{len(rows)}/{expected}",
        f"{sum(r['final_error'] is None for r in rows)}" if rows else "未采集",
        rate(rows, "final_error"), rate(rows, "resolved"),
        f"{sum(r['resolved'] == 0 for r in rows)}" if rows else "未采集",
        "不适用" if group == "human_only" else rate(rows, "raw_error"),
        "不适用" if group == "human_only" else rate(rows, "program_intercepted"),
        "不适用" if group == "human_only" else rate(rows, "human_intercepted"),
        rate(rows, "actual_handoff"),
        (f"{sum(missed)}/{len(missed)} ({sum(missed)/len(missed):.1%})" if missed else "未采集") if group == "constrained_ai" else "不适用",
        timing(rows, "first_effective_reply_ms"), timing(rows, "human_handling_ms"),
        "未采集",
    ]


METRICS = ("已录入案例 / 固定案例", "已录但未完成最终错误判定", "最终错误率", "有效答复率",
           "已判未解决会话", "模型原始错误率", "程序拦截率", "人工拦截率", "转人工比例",
           "应转未转率", "首次有效答复中位数", "人工处理耗时中位数", "实际销售额")


def paired_summary(scores, cases):
    complete = [(scores.get((case,"free_ai")), scores.get((case,"constrained_ai"))) for case in cases]
    pairs = [(a["final_error"], b["final_error"]) for a,b in complete
             if a and b and a["final_error"] is not None and b["final_error"] is not None]
    if not pairs:
        return "配对结果待采集"
    return f"{len(pairs)} 对可核验案例 · 自由组独有错误 {pairs.count((1,0))} · 受约束组独有错误 {pairs.count((0,1))} · 两组均错 {pairs.count((1,1))} · 两组均正确 {pairs.count((0,0))}"


def write_report(args):
    cases = [json.loads(line) for line in args.cases.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    ids = [case["case_id"] for case in cases if case["suite"] == "paired"]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("主实验用例须存在且 ID 唯一")
    scores = load_scores(args.scores, set(ids), args.run_type)
    cols = [group_metrics([r for (_, g), r in scores.items() if g == group], len(ids), group) for group in GROUPS]
    args.output.mkdir(parents=True, exist_ok=True)
    rows = list(zip(METRICS, *cols))
    with (args.output / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("指标", *LABELS))
        writer.writerows(rows)
    headings = "".join(f"<th>{escape(item)}</th>" for item in ("指标", *LABELS))
    body = "".join("<tr><th>" + escape(r[0]) + "</th>" + "".join(f"<td>{escape(x)}</td>" for x in r[1:]) + "</tr>" for r in rows)
    html = f"""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>TagSoul H2 评估</title><style>
body{{font:16px/1.55 system-ui,sans-serif;margin:0;background:#f1f5f1;color:#17302b}}
main{{max-width:1060px;margin:auto;padding:40px 22px}}header{{background:#153d34;color:white;border-radius:18px;padding:30px}}
h1{{margin:5px 0;font-size:36px}}h2{{font-size:22px}}.panel{{background:white;border-radius:16px;margin-top:20px;padding:22px;overflow:auto}}
table{{width:100%;border-collapse:collapse;text-align:left;min-width:680px}}th,td{{padding:11px;border-bottom:1px solid #e1eae4}}
thead{{background:#dcece3}}tbody th{{font-weight:550}}tbody tr:nth-child(even){{background:#f6f9f7}}
small{{color:#436259}}td{{font-variant-numeric:tabular-nums}}.tag{{color:#c5eddd;letter-spacing:.08em}}
</style><main><header><div class="tag">TAGSOUL / H2</div><h1>三组接待评估</h1>
<div>{escape(args.run_type)} · {escape(args.catalog_version)} · {len(ids)} 个固定对照案例</div></header>
<section class="panel"><h2>三组结果</h2><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></section>
<section class="panel"><h2>AI 组配对比较</h2><p>{escape(paired_summary(scores, ids))}</p>
<small>比率以该指标已判案例为分母。等待人工且未获得有效答复的会话记为未解决。拦截指标按有记录的案例统计。</small></section>
</main></html>"""
    (args.output / "summary.html").write_text(html, encoding="utf8")
    return scores


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", type=Path, default=Path("cases.jsonl"))
    p.add_argument("--scores", type=Path, default=Path("score_sheet.csv"))
    p.add_argument("--output", type=Path, default=Path("results"))
    p.add_argument("--run-type", choices=("rehearsal", "live"), required=True)
    p.add_argument("--catalog-version", required=True)
    args = p.parse_args()
    write_report(args)


if __name__ == "__main__":
    main()


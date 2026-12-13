"""Reproducible consistency report from the workbook, without a guessed answer key."""

from backend.notes import analyze_local
from backend.schema import DECISIONS
from backend.storage import ROOT, SAMPLE
from backend.transcripts import read_excel
from backend.validate import validated


def main():
    if not SAMPLE.is_file():
        print("未安装可选的合成示例工作簿，跳过示例报告。")
        return
    rows = read_excel(SAMPLE.read_bytes())
    doc = [
        "# 合成示例核验",
        "",
        "统计示例中待办的来源、负责人和日期。此表不衡量真实会议中的提取准确率。",
        "",
        "| 场次 | 发言 | 议题 | 已决定 | 待办候选 | 待确认 | 缺明确负责人 | 缺明确日期 | 关联有效原话的待办 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    details = []
    totals = [0] * 8
    for meeting in rows:
        turns = meeting["rows"]
        ref = {x["id"]: x for x in turns}
        d = validated(analyze_local(turns), turns, meeting["date"])
        tasks = d["actions"]
        bound = sum(
            bool(t["evidence"])
            and all(
                ref[i]["text"] and ref[i]["speaker"] and ref[i]["timestamp_ms"] is not None
                for i in t["evidence"]
            )
            for t in tasks
        )
        counts = [
            len(turns),
            len(d["topics"]),
            sum(k["status"] == "decided" for k in d["decisions"]),
            len(tasks),
            sum(t["status"] == "review" for t in tasks),
            sum(not t["owner"] for t in tasks),
            sum(not t["due"] for t in tasks),
            bound,
        ]
        totals = [a + b for a, b in zip(totals, counts)]
        doc.append("| " + meeting["source_id"] + " | " + " | ".join(map(str, counts)) + " |")
        details.extend(
            [
                "",
                "## " + meeting["title"],
                "",
                meeting["date"] + "　" + d["summary"],
                "",
                "| 待办 | 负责人 | 原话中的时间 | 日期 | 承诺人 | 证据 | 需核对 |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for t in tasks:
            evidence = "、".join(f"{x} {ref[x]['timestamp']}" for x in t["evidence"])
            details.append(
                "| "
                + " | ".join(
                    x or "—"
                    for x in (
                        t["title"],
                        t["owner"],
                        t["raw"],
                        t["due"],
                        t["commitment"],
                        evidence,
                        "、".join(t["risks"]),
                    )
                )
                + " |"
            )
        details.extend(["", "### 决策与待议内容", ""])
        for k in d["decisions"]:
            details.append(f"- {DECISIONS[k['status']]}　{k['title']}（{'、'.join(k['evidence'])}）")
    doc.append("| 合计 | " + " | ".join(map(str, totals)) + " |")
    doc.extend(
        [
            "",
            "待确认包括明确指派后尚未确认接单、只有预计完成日期的情况。负责人或日期不清楚时，候选任务留在待确认列。"
            "同一事项可以同时缺两项，不能把各列相加。",
            "",
            "时间按周一至周日计算。裸写的周几采用包含当天的下一个对应日期。比如周五会议中的“周三之前”标记到下周三，保留原话。"
            "“提前”“本周内”“尽快”不转换成某一天。",
            "",
        ]
    )
    output = ROOT / ".runtime" / "demo-report.md"
    output.parent.mkdir(exist_ok=True)
    output.write_text("\n".join(doc + details) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()

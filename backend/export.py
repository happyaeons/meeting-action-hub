import csv
import html
import io

from .schema import DECISIONS, STATUSES


def safe(value):
    text = html.escape(str(value), quote=False).replace("\n", " ")
    for char in ("\\", "|", "[", "]", "*", "_", "`"):
        text = text.replace(char, "\\" + char)
    return text


def spoken_time(task):
    before = task.get("corrected_from")
    return f"{before} → {task['raw']}" if before else task["raw"]


def decision_followup(decision, actions):
    if decision["status"] != "decided":
        return ""
    link = decision.get("action_id")
    if link == "none":
        return "无需后续行动"
    task = next((t for t in actions if t["id"] == link), None)
    if task is None:
        return "待确认行动安排"
    return " · ".join(
        [task["title"], task["owner"] or "待认领", task["due"] or "期限待定", STATUSES[task["status"]]]
    )


def actions_csv(meeting):
    """Current action items only. Leave meeting transcripts and API metadata out."""

    def cell(value):
        text = str(value or "")
        if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(
            ("=", "+", "-", "@", "＝", "＋", "－", "＠")
        ):
            return "'" + text
        return text

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        ["事项", "负责人", "候选人", "截止日期", "原文时间", "状态", "人工核对", "说明", "待确认", "证据编号"]
    )
    for item in meeting["actions"]:
        writer.writerow(
            map(
                cell,
                [
                    item["title"],
                    item["owner"],
                    item["candidate"],
                    item["due"],
                    spoken_time(item),
                    STATUSES[item["status"]],
                    "是" if item["reviewed"] else "否",
                    item["note"],
                    "、".join(item["risks"]),
                    "、".join(item["evidence"]),
                ],
            )
        )
    return output.getvalue().encode("utf-8-sig")


def markdown(m):
    by_id = {r["id"]: r for r in m["rows"]}

    def sources(x):
        return "、".join(f"{k} {safe(by_id[k]['timestamp'] or '无时间戳')}" for k in x["evidence"])

    actions, decisions = m["actions"], m["decisions"]
    clock = " ".join(
        filter(
            None,
            [m["date"] or "日期未指定", "–".join(filter(None, [m.get("start_time"), m.get("end_time")]))],
        )
    )
    doc = [
        "# " + safe(m["title"]) + " · 会议纪要",
        "",
        f"{clock} · {safe(m['kind'])} · {len(m['rows'])} 条发言",
        "",
        *(["所属项目　" + safe(m["project"]), ""] if m.get("project") else []),
        "当前版本" if m.get("active", True) else "历史版本 · 不计入当前工作量",
        "",
        "## 会议摘要",
        "",
        safe(m["summary"]),
        "",
        "## 议题",
        "",
    ]
    if not m["topics"]:
        doc.extend(["暂无议题", ""])
    for topic in m["topics"]:
        doc.extend(
            ["### " + safe(topic["title"]), "", safe(topic["summary"]), "", "依据　" + sources(topic), ""]
        )
    for heading, selected in [
        ("已达成决策", [x for x in decisions if x["status"] == "decided"]),
        ("待议与历史记录", [x for x in decisions if x["status"] != "decided"]),
    ]:
        doc.extend(["## " + heading, ""])
        for d in selected:
            followup = decision_followup(d, actions)
            doc.append(
                f"- **{DECISIONS[d['status']]}** {safe(d['title'])} · {sources(d)}"
                + (" · 人工已确认" if d["reviewed"] else "")
                + (" · " + safe(followup) if followup else "")
                + (" · " + safe(d["note"]) if d.get("note") else "")
            )
        if not selected:
            doc.append("暂无记录")
        doc.append("")
    doc.extend(
        [
            "## 待办清单",
            "",
            "| 事项 | 负责人 | 截止日期 | 原文时间 | 时间性质 | 口头承诺 | 状态 | 说明及前提 | 依据 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for t in actions:
        values = [
            t["title"],
            t["owner"] or ("候选 · " + t["candidate"] if t["candidate"] else "待认领"),
            t["due"] or "未确定",
            spoken_time(t) or "—",
            t.get("time_kind") or ("人工指定" if t.get("due_manual") else "—"),
            t["commitment"] or "—",
            STATUSES[t["status"]] + (" · 人工已核对" if t["reviewed"] else ""),
            t["note"] or "—",
        ]
        doc.append("| " + " | ".join(map(safe, values)) + " | " + sources(t) + " |")
    if not actions:
        doc.extend(["", "暂无待办"])
    doc.extend(["", "## 待确认事项", ""])
    pending = [t for t in actions if t["risks"] or t["status"] == "review"]
    for t in pending:
        doc.append("- " + safe(t["title"]) + " · " + ("、".join(t["risks"]) or "待确认"))
    if not pending:
        doc.append("暂无待确认任务")
    removed = m.get("excluded", []) + m.get("excluded_decisions", [])
    if removed:
        doc.extend(["", "## 已移出记录（不计入当前清单）", ""])
        for a in removed:
            doc.append(f"- {safe(a['title'])} · {safe(a.get('exclusion_reason', '人工移出'))} · {sources(a)}")
    doc.extend(["", "## 发言原文", ""])
    if not m["rows"]:
        doc.append("暂无转写")
    for r in m["rows"]:
        doc.append(
            f"- {r['id']} · {safe(r['timestamp'] or '无时间戳')} · **{safe(r['speaker'] or '未标明说话人')}**　{safe(r['text'])}"
            + (f"　（{safe(r['source_sheet'])} 第 {r['source_row']} 行）" if r.get("source_sheet") else "")
        )
    return "\n".join(doc) + "\n"

"""Only literal transcript rows can be used as evidence. Model text is never a quote."""

import re

from .dates import corrected_from, expressions, normalize
from .schema import Extraction

ASSENT = re.compile(
    r"我(?!们).{0,18}(?:来|会|负责|可以|给|提交|更新|跟进|做|交|修|改|发|整理|完成|写|处理|补)|^(?:没问题|可以|好[的吧]?|收到|行)[，。！! ]?"
)
HESITATE = re.compile(r"不保证|试着|尽量|不一定|看情况|可能|要不|建议让|可以让|我可以不|不确定")
CORRECT = re.compile(r"不对|改(?:为|成|到)|说错|更正|纠正|改期|口误")
REFUSAL = re.compile(
    r"来不了|做不了|交不了|没(?:有)?答应|没(?:有)?同意|不能|不行|没法|无法|不方便|不接受|不承诺|不负责|别指望|拒绝|(?<!接)不接|不想|做不到|办不到|没空|没时间|别算我"
)
QUESTION = re.compile(r"[?？]\s*$|(?:吗|嘛|呢|是不是|行不行)[。！]?$|^(?:是否|能否|能不能|可不可以|要不要)")
INVALID_OWNER = {
    "我",
    "我们",
    "大家",
    "你",
    "他们",
    "有人",
    "待定",
    "未知",
    "未指定",
    "团队",
    "未明确",
    "好的",
    "收到",
    "可以",
    "没问题",
    "明白",
    "待认领",
    "待确认",
    "未定",
    "不详",
    "无",
    "暂无",
}


def placeholder(name):
    return (
        not name
        or name.strip() in INVALID_OWNER
        or bool(re.fullmatch(r"说话人\s*\d+|[-—?？]+", name.strip()))
    )


def accepted(text):
    return ASSENT.search(text) and not (
        REFUSAL.search(text)
        or HESITATE.search(text)
        or QUESTION.search(text)
        or re.search("已(?:经)?完成|已提交|预计|收到通知", text)
    )


def owner_supported(name, refs):
    if placeholder(name):
        return False
    if any(r["speaker"] == name for r in refs) and any(re.search("你提前|你尽快", r["text"]) for r in refs):
        return True
    n = re.escape(name)
    for row in refs:
        t = row["text"]
        if HESITATE.search(t) or REFUSAL.search(t):
            continue
        if name == row["speaker"] and (
            ASSENT.search(t) or re.search(r"预计.{0,14}做完|我这边|我下|我周|我明|我今", t)
        ):
            return True
        if re.search(
            rf"(?:由|交给|安排|请|通知){n}|{n}[，,： ]?(?:你|来|负责|跟进|记得|把|在|周|本|下|明|今|后|\d|完成|提交|处理|回归|更新|整理|准备|检查|对接|确认|出|改|给|做|写|补|再做|再来|再进行)",
            t,
        ) or (name in t and re.search(r"定下来|指派", t)):
            return True
    return False


def risks(item):
    out = []
    if placeholder(item.get("owner")):
        out.append("负责人待确认" if item.get("candidate") else "待认领")
    if not item["due"]:
        out.append("期限模糊" if item["raw"] else "缺少截止时间")
    out.extend(x for x in item.get("warnings", []) if x.startswith("来源") or not item.get("reviewed"))
    return list(dict.fromkeys(out))


def source_warnings(refs):
    warnings = []
    if any(not r["timestamp"] for r in refs):
        warnings.append("来源缺少时间戳")
    if any(r["timestamp"] and r["timestamp_ms"] is None for r in refs):
        warnings.append("来源时间戳无效")
    if any(not r["speaker"] for r in refs):
        warnings.append("来源缺少说话人")
    return warnings


def supported(title, text):
    # Conservative model guard: require concrete object terms and numbers in actual evidence.
    if any(n not in re.findall(r"\d+(?:\.\d+)?", text) for n in re.findall(r"\d+(?:\.\d+)?", title)):
        return False
    term = re.sub(
        r"我们|决定|同意|通过|采用|执行|计划|选择|负责|完成|提交|实施|安排|确定|已经|[^\w]", "", title
    )
    pairs = {term[i : i + 2] for i in range(len(term) - 1)}
    return bool(term) and (term in text or bool(pairs) and sum(p in text for p in pairs) / len(pairs) >= 0.55)


def validated(extraction, rows, base, *, model=False):
    gone = []
    if isinstance(extraction, dict) and "withdrawn" in extraction:
        extraction = dict(extraction)
        gone = extraction.pop("withdrawn")
        extraction["actions"] = [*extraction["actions"], *gone]
    data = Extraction.model_validate(extraction).model_dump()
    table = {r["id"]: r for r in rows}
    seen = {}
    for group in ("topics", "decisions", "actions"):
        for item in data[group]:
            ids = list(dict.fromkeys(item["evidence"]))
            if any(i not in table for i in ids):
                raise ValueError("分析结果引用了不存在的发言，未保存，请改用本地分析或重试")
            item["evidence"] = ids
            refs = [table[i] for i in ids]
            joined = " ".join(r["text"] for r in refs)
            if group == "decisions":
                if model and (
                    not supported(item["title"], joined)
                    or QUESTION.search(joined)
                    or (
                        item["status"] == "decided"
                        and (
                            not re.search("同意|决定|确认|采用|通过|定了|批准|先按|就按|拍板", joined)
                            or re.search("否决|不同意|不能|撤回|不通过", joined)
                        )
                    )
                ):
                    item.update(
                        status="under_discussion",
                        title="待核对 · " + refs[0]["text"][:150],
                        note="原话未充分支持模型给出的结论",
                    )
                if (
                    item["status"] == "decided"
                    and re.search(r"不定|再讨论|再评估|未定|还没决定|我建议|要不", refs[0]["text"])
                    and not re.search(
                        r"已决定|定了|决定采用|最终|确定为|那就|通过|达成一致|先按|同意|拍板|总结", joined
                    )
                ):
                    item["status"] = "under_discussion"
                continue
            if group != "actions":
                continue
            warnings = source_warnings(refs)
            if model and (
                not supported(item["title"], joined) or REFUSAL.search(joined) or QUESTION.search(joined)
            ):
                warnings.append("模型推断缺少依据")
                item.update(
                    title="待核对 · " + refs[0]["text"][:150], owner="", commitment="", candidate="", raw=""
                )
            owner = item["owner"]
            if owner and (re.fullmatch(r"说话人\s*\d+", owner) or not owner_supported(owner, refs)):
                item["owner"] = ""
                if owner in joined or owner in [r["speaker"] for r in refs]:
                    item["candidate"] = owner
            if item["candidate"] and not any(item["candidate"] in (r["speaker"] + r["text"]) for r in refs):
                item["candidate"] = ""
            if not any(
                r["speaker"] == item["commitment"]
                and accepted(r["text"])
                and item["commitment"] in (item["owner"], item["candidate"])
                for r in refs
            ):
                item["commitment"] = ""
            if item["raw"] and not any(item["raw"] in r["text"] for r in refs):
                item["raw"] = ""
            if model and item["raw"] and not any(item["raw"] in x for x in expressions(joined)):
                item["raw"] = ""
            ordered = "。".join(r["text"] for r in sorted(refs, key=lambda r: r["sequence"]))
            if before := corrected_from(ordered, item["raw"]):
                item["corrected_from"] = before
            item["due"] = normalize(item["raw"], base, joined)
            item["due_manual"] = False
            item["time_kind"] = (
                "预计"
                if "预计" in item["note"] or "预计" in refs[0]["text"]
                else "依赖前置"
                if re.search("前置|前提|执行前", item["note"])
                else "明确期限"
                if item["due"]
                else "时间待定"
            )
            if item["time_kind"] == "预计":
                warnings.append("预计日期待确认")
            if "前置条件待确认" in item["note"]:
                warnings.append("前置条件待确认")
            if (
                item["owner"]
                and not item["commitment"]
                and not any(r["speaker"] == item["owner"] and "预计" in r["text"] for r in refs)
            ):
                warnings.append("待确认接单")
            if re.fullmatch(
                r"(?:这个|这件事|事情|做一下|跟进|处理|负责|完成|交付|待确认事项|待补充事项)(?:一下)?",
                item["title"],
            ):
                warnings.append("事项待明确")
            key = tuple(item[k] for k in ("title", "owner", "raw"))
            if key in seen:
                warnings.append("疑似重复")
                first = seen[key]
                first["warnings"].append("疑似重复")
                first["risks"] = risks(first)
                first["status"] = "review"
            seen[key] = item
            item["warnings"] = warnings
            item["risks"] = risks(item)
            item["status"] = "review" if item["risks"] else "todo"
    if gone:
        data["withdrawn"] = data["actions"][-len(gone) :]
        del data["actions"][-len(gone) :]
        for task in data["withdrawn"]:
            task.update(excluded=True, exclusion_reason="会中明确取消", cancelled=True)
    return data

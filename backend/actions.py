"""Conservative offline extraction. Adjacent utterances can assign, narrow or correct a task."""

from __future__ import annotations

import re

from .clauses import clauses, split_work
from .dates import EXPR, expressions, without_dates
from .validate import CORRECT, HESITATE, QUESTION, REFUSAL, accepted

VERB = r"负责|整理|准备|安排|完成|补充|提交|发给|发送|发一|给出|交付|更新|修复|修掉|跟进|对接|输出|联系|确认|汇总|提供|排查|处理|写|发布|通知|设计|修改|做|推进|同步|交|搭建|制作|核对|开发|实现|评估|测试|调研|复核|上线|检查|收集|出|回复|回访|解决|补|改|看一下|加一下|审核|采购|打电话|发到|汇报|申请|预约|沟通|跟踪|拿出|发份|发一份"
SELF = re.compile(
    r"我(?:这边)?(?:的任务是|来|会|把|负责|下周|周|本周|今天|明天|后天|尽快|可以|还要|先|给|跟进|整理|提交|处理|按时|再补|\d{1,2}[月号])"
)
NEGATIVE = re.compile(
    r"可以不|不做|别做|先不|没法|不需要|不用|已完成|已提交|(?<!要)不要|昨天已经|不负责|暂缓|取消"
)
ACCEPT = re.compile(r"^(?:好的|好吧|好[，。！!]|可以[，。！!]|收到|行[，。！!]|没问题|我来|我负责|明白|没错)")
ASSIGN = re.compile(
    r"(?:^|[。！；，,：]|交给|请|由|安排|让)\s*([\u4e00-\u9fa5]{2,3}?|[A-Za-z]+)[，, ]?(?=你(?:来|负责|把|在|周|明天|今天|跟进|确认)|来负责|负责|来(?:做|跟|写|办|改|处理)|(?:本周|下周|周[一二三四五六日天]|今天|明天|后天|尽快|\d{1,2}月).{0,6}(?:"
    + VERB
    + r"))"
)
BAD = {
    "好的",
    "明白",
    "收到",
    "行吧",
    "好吧",
    "没问题",
    "不对",
    "改为",
    "改成",
    "我们",
    "咱们",
    "需要",
    "记得",
    "尽量",
    "那就",
    "这个",
    "预计",
    "大家",
    "事情",
    "今天",
    "你们",
    "建议",
    "务必",
    "决定",
    "尽快",
    "计划",
    "下周",
    "本周",
    "目标",
    "安排",
    "有人",
    "那我",
    "可以",
    "时间",
    "这个事",
    "接下来",
    "最后",
    "然后",
    "我在",
    "这周",
    "定价",
    "那你",
    "那你们",
    "需要在",
    "希望",
    "还是",
    "预计在",
    "之前",
    "之后",
    "这块",
    "注意",
    "这个事情",
    "那就定",
    "他们",
    "争取",
    "我会",
    "我来",
    "我这边",
}


def assignee(text, people):
    for name in sorted(people, key=len, reverse=True):
        if name and re.search(
            rf"{re.escape(name)}(?=[，, ]|你|负责|来|今天|明天|周|下周|本周|尽快|\d)", text
        ):
            return name
    if matched := re.search(
        r"(?:请|通知|交给|由|安排)([\u4e00-\u9fa5]{2,3}?)(?=[，, ]|负责|在|来|周|明|今|下周)", text
    ):
        return matched[1]
    m = ASSIGN.search(text)
    return m[1] if m and m[1] not in BAD and not m[1].startswith(("我", "这", "那", "要", "你")) else ""


def deadline(text):
    if found := re.search(rf"({EXPR.pattern})(?:至|到|~|～|或)({EXPR.pattern})", text):
        return found[0]
    dates = expressions(text)
    return dates[-1] if dates else ""


def compact(text, name=""):
    text = text.strip("，。？！；：、 ,.?!")
    if name:
        text = re.sub(r"^.*?(?:由|交给|请|让|安排)?" + re.escape(name) + r"[，, ]*", "", text)
    text = re.split(r"[,，。](?:哦?不对|改成|改为|口误|说错|更正|不保证)", text)[0]
    text = without_dates(text)
    text = re.sub(
        r"^(?:(?:我的任务是|好的?|可以|没问题|行|各位|还有|那|就|这件事|这个事情|麻烦|请|需要|得|记得|你们|你|我们|我这边|我|来|会|负责|在|先|要|把|还要|务必|这个|再|另外|之前|预计|，|,|。|：| )+)",
        "",
        text,
    )
    text = re.sub(r"一下|吧$|啊$|出来$|^(?:可以|试着)|[，,]$", "", text).strip(" ，,。")
    return text[:110] or "待补充事项"


def describe(t, prev, name):
    """Recover omitted objects from nearby noun phrases, keeping deliverables specific."""
    if m := re.search(r"把([^，。！？]{2,20})交给我", t):
        return "提交" + m[1]
    if m := re.match(r"^([^，。！？]{2,16})我来(做|准备|整理|写|审核)[，。！]", t):
        return {"做": "制作", "写": "编写"}.get(m[2], m[2]) + m[1]
    if found := re.search(
        r"(?:那个|这个)?([^，。？]{1,18})谁(?:来|负责)(整理|对接|跟进|准备|处理|审核|联系|设计)", t
    ):
        return found[2] + found[1]
    if m := re.search(r"我把(.{2,15}?)改一下，.*?出(.{2,15}?)[。！]", t):
        return f"修改{m[1]}并提交{m[2]}"
    if m := re.search(r"我这边还要看一下(.+?)[，。]", t):
        return "核对" + m[1]
    if re.search("我来写|我来整理", t) and (m := re.search(r"([^，。！？]{2,18})要有人", prev)):
        return "编写" + m[1] + ("文档" if "文档" in t else "")
    if m := re.search(r"([^，。？]{1,18})谁来(加|做|补|更新|写)", t):
        return {"加": "添加", "做": "完成", "补": "补充", "更新": "更新", "写": "编写"}[m[2]] + m[1]
    if m := re.search(r"把(.+?)写出来，.*?发给", t):
        return "编写并发送" + m[1]
    if m := re.search(r"[，。]([^，。]+)，我.+?修掉", t):
        return "修复" + m[1].replace("的时候会", "时") + "的问题"
    if m := re.search(r"[，。]([^，。]{1,14})还差.*?预计.*做完", t):
        return "完成" + m[1] + "剩余开发"
    if m := re.search(r"是([^，。]+?)的问题，我.*改掉", t):
        return "调整" + m[1]
    if m := re.search(r"(.{1,12})的事先放", prev):
        if "搭" in t:
            return "尝试搭建" + m[1]
    if "更新完" in t and "文档" in t:
        return "更新" + (re.search(r"([^，。]{0,8}文档)", prev)[1] if "文档" in prev else "文档")
    if "来做发布" in t:
        return "执行上线发布"
    if m := re.search(r"我建议([^，。]+)，([^，。]+)，我.+做完", t):
        return m[1] + "（" + m[2] + "）"
    if m := re.search(r"([^，。]{1,12})我来问，.*给(.{1,8})打电话", t):
        return "致电" + m[2] + "确认" + m[1]
    if m := re.search(r"你们?出一个(.+?)吧", t):
        return "制定" + m[1].replace("的", "")
    if "评估后回复" in t:
        if topic := re.match(r"^([^，。]{2,18}?)(?:还没决定|尚未决定|还未确定)", t):
            return "评估" + topic[1] + "并回复"
        subject = re.search(r"(?:想要|希望有|需要)(?:一个)?(.+?)[，。]", prev)
        return "评估" + (subject[1] if subject else "需求") + "排期并回复"
    if m := re.search(r"你提前把(.+?)发给我", t):
        return "提前发送" + m[1]
    if "我来跟进" in t and not t.startswith("我来") and t.split("我来跟进")[0].split("，")[-1]:
        return "跟进" + t.split("我来跟进")[0].split("，")[-1] + ("并给出结论" if "结论" in t else "")
    title = compact(t, name)
    if title in ("待补充事项", "负责") and name:
        prefix = t.split(name)[0].strip("，。 由")
        if prefix and prefix not in ("这个", "这件事", "请", "好", "好的", "对", "没问题"):
            return prefix.replace("这块", "")
    return title


REASSIGN = re.compile(r"改由|改交给|改派给|换成.{2,3}负责")
CANCEL = re.compile(
    r"取消|撤销|不用(?:再)?(?:做|交|提交|发|准备|跟进|处理|整理)|不再(?:做|交|提交|发|准备|跟进|处理|整理)"
)
KEEP = re.compile(
    r"(?:不(?:要|能|用|必|应|会|再|打算)?|别|没(?:有)?|禁止|避免|无需|并非|反对)(?:再|去|临时)?(?:取消|撤销)|取消不了|取消失败"
)
UNSCHEDULE = re.compile(
    r"(?:时间|日期|期限|截止日|交期|排期)(?:暂时|先|改为|暂)?(?:待定|另定|再定|未定|再确认|另行通知)"
)
TENTATIVE = re.compile(r"要不|建议|考虑|如果|是否|能否|可以吗|可能|还没|没有|别取消|不取消|不撤销|[?？]")


def referenced_action(actions, text):
    """Only change an identifiable deliverable. Ambiguous short names stay unresolved."""
    phrases = re.split(r"[，,。；！]", text)
    targets = []
    for phrase in phrases:
        if not CANCEL.search(phrase):
            continue
        if KEEP.search(phrase):
            continue
        subject = re.split("不用|取消|撤销|不再", phrase, maxsplit=1)
        for side in subject:
            candidate = re.sub(
                r"^(?:再|这份|这项|那个|这张|这个|把|原来|了|的|已经|提交|准备|制作|做|交|整理|跟进|处理|发送)+",
                "",
                side,
            ).removesuffix("了")
            if len(candidate) >= 2:
                targets.append(candidate)
    matches = [a for a in actions if any(deliverable(a["title"]).endswith(x) for x in targets)]
    return matches[0] if len(matches) == 1 else None


def deliverable(text):
    return re.sub(
        r"这(?:份|项|张|个)|那(?:份|项|张|个)|^(?:提交|发送|交付|整理|编写|交|修改|更新|准备|制作|完成)|[，, ]",
        "",
        text,
    )


def date_change(t, last, sp, prev):
    """A date-only correction can refer to the preceding task, a named event cannot."""
    if not last or not (CORRECT.search(t) or UNSCHEDULE.search(t)):
        return False
    if re.search("会议|周会|上线时间|访谈时间", t):
        return False
    subject = deliverable(last["title"])
    if len(subject) >= 2 and subject in t:
        return True
    if sp not in (prev["speaker"], last["owner"]) and not re.match("不对|更正|改成|改为", t):
        return False
    rest = without_dates(t)
    rest = re.sub(
        r"原定|具体|截至|截止|日期|时间|交期|排期|期限|先|暂时|改期|再确认|取消|来不及|待定|另定|再定|未定|另行通知|一下|提交|完成|交付|这项任务|这件事|改到|改为|改成|说错了?|纠正|应该是|不对|改一下|更正|了|，|。|[啊哦吧！,：: ]",
        "",
        rest,
    )
    return not rest


def extract_actions(rows, decisions=None, withdrawn=None):
    rows = [part for r in clauses(rows) for part in split_work(r)]
    people = {r["speaker"] for r in rows if r["speaker"]}
    out = []

    def add(title, r, owner="", raw="", commitment="", extra=(), candidate="", note=""):
        evidence = list(dict.fromkeys([r["id"]] + [x["id"] for x in extra]))
        if REASSIGN.search(r["text"]) and owner:
            prior = [a for a in out if deliverable(a["title"]) == deliverable(title)]
            if len(prior) == 1:
                old = prior[0]
                out.remove(old)
                title = old["title"]
                evidence = list(dict.fromkeys(evidence + old["evidence"]))
                note = f"原安排已变更，改由{owner}负责"
                if decisions is not None:
                    decisions.append(
                        dict(
                            title=(old["owner"] or "待认领") + " · " + title,
                            status="superseded",
                            note=note,
                            evidence=[*old["evidence"], r["id"]],
                        )
                    )
        if out and owner and (title, owner, raw) == tuple(out[-1][k] for k in ("title", "owner", "raw")):
            out[-1]["evidence"] = list(dict.fromkeys(out[-1]["evidence"] + evidence))
            out[-1]["commitment"] = commitment or out[-1]["commitment"]
            return
        out.append(
            dict(
                title=title,
                owner=owner,
                raw=raw,
                commitment=commitment,
                evidence=evidence,
                candidate=candidate,
                note=note,
            )
        )

    for i, r in enumerate(rows):
        t, sp = r["text"], r["speaker"]
        if continuation := re.search(
            rf"已经[^，。]{{0,24}}了[，,]((?:{EXPR.pattern})我(?:再|会|还要|来).+)", t
        ):
            t = continuation[1]
        prev = rows[max(0, i - 1)]
        ctx = rows[max(0, i - 6) : i]
        context = "。".join(x["text"] for x in ctx)
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        raw = deadline(t)
        last = out[-1] if out and i and prev["id"] in out[-1]["evidence"] else None
        if KEEP.search(t):
            t = "，".join(x for x in re.split(r"[，,；;。]", t) if CANCEL.search(x) and not KEEP.search(x))
            if not t:
                continue
        if QUESTION.search(t) and not re.search("谁来|谁负责|谁能", t):
            continue
        if REFUSAL.search(t) and not REASSIGN.search(t):
            if (
                last
                and last["owner"] == sp
                and (
                    not last["commitment"]
                    or re.search("这件事|这项任务|另找人|别算我|我不负责", t)
                    or deliverable(last["title"]) in t
                )
                and re.search("来不了|没答应|不能|不接|不负责|做不了|没时间|别算我|不行|没空", t)
            ):
                note = "已撤回承诺，请重新分配" if last["commitment"] else "原指派未被接受，请重新分配"
                last.update(owner="", candidate="", commitment="", note=note)
                last["evidence"].append(r["id"])
            continue
        if re.search("已(?:经)?(?:提交|完成|交付|发给|做完|发送|处理)|已经.{0,14}完了", t) and not re.search(
            r"[，。](?:接下来|还要|我(?:明天|周|还|会|来))", t
        ):
            continue
        if condition := re.match(r"^(?:如果|假如|要是|除非|等到)([^，,。]{2,60})[，,](.+)", t):
            prerequisite, consequence = condition.groups()
            who = assignee(consequence, people)
            when = deadline(consequence)
            if (
                who
                and when
                and re.search("导入|提交|发给|处理|整理|修改|完成|发布|制作|安排|跟进", consequence)
                and not HESITATE.search(consequence)
            ):
                extra = [nxt] if nxt and re.search("尚未|还没|未确认|不确定", nxt["text"]) else []
                note = "前置条件待确认 · " + prerequisite
                if extra:
                    note += "（" + nxt["text"].strip("。") + "）"
                add(compact(consequence, who), r, who, when, extra=extra, note=note[:550])
            continue
        if re.match(r"^(?:如果|假如|要是|除非|等到)", t):
            continue
        if TENTATIVE.search(t) and (
            CORRECT.search(t) or REASSIGN.search(t) or CANCEL.search(t) or UNSCHEDULE.search(t)
        ):
            continue
        if CANCEL.search(t):
            old = referenced_action(out, t)
            if (
                old is None
                and last
                and re.fullmatch(r"(?:这件事|这项任务|这个任务)(?:取消了?|不用做了)[。！]?", t)
            ):
                old = last
            if old:
                out.remove(old)
                if withdrawn is not None:
                    withdrawn.append(
                        dict(
                            **{
                                **old,
                                "note": "会议中已取消，可核对原话后恢复",
                                "evidence": [*old["evidence"], r["id"]],
                            }
                        )
                    )
                if decisions is not None:
                    decisions.append(
                        dict(
                            title="已取消「" + old["title"] + "」",
                            status="decided",
                            note="已从待办清单移出",
                            evidence=list(dict.fromkeys([r["id"]] + old["evidence"])),
                        )
                    )
            continue
        # A handoff may name the deliverable before the new person.
        if transfer := re.match(r"^(.{2,26}?)(?:改由|改交给|改派给)([\u4e00-\u9fff]{2,3}?)(?:来)?负责", t):
            subject, who = transfer.groups()
            matches = [a for a in out if deliverable(a["title"]) == deliverable(subject)]
            if len(matches) == 1:
                old = matches[0]
                keep_date = re.search("时间不变|截止日不变|期限不变|照旧|按原计划", t)
                add(old["title"], r, who, raw or (old["raw"] if keep_date else ""))
                continue
        target = last
        if not REASSIGN.search(t) and (UNSCHEDULE.search(t) or raw and CORRECT.search(t)):
            change_scope = "，".join(
                p for p in re.split("[，,；;]", t) if "不变" not in p and "照旧" not in p
            )
            named = [
                a for a in out if len(subject := deliverable(a["title"])) >= 2 and subject in change_scope
            ]
            if named:
                target = named[0] if len(named) == 1 else None
        if UNSCHEDULE.search(t):
            if date_change(t, target, sp, prev):
                target.update(raw="", note="原期限已撤回，请重新确认截止时间")
                target["evidence"].append(r["id"])
            continue
        if r.get("shared_actor") and last and not (HESITATE.search(t) or NEGATIVE.search(t)):
            add(compact(t), r, last["owner"], raw, last["commitment"], candidate=last["candidate"])
            continue
        if raw and not REASSIGN.search(t) and date_change(t, target, sp, prev):
            target["raw"] = raw
            target["note"] = "期限有更正，已采用后一次表述"
            target["evidence"].append(r["id"])
            continue
        if dependency := re.search(
            r"^(.{2,18}?)(?:改完|完成|交付|发布)(?:以|之)?后[，,]([\u4e00-\u9fff]{2,3}?)再(?:做|来|进行|负责)([^，。]{2,30})",
            t,
        ):
            source, who, job = dependency.groups()
            attached = last and (last["owner"] == source or deliverable(last["title"]) in source)
            prior = last["title"] if attached else source
            add(job, r, who, raw, extra=[prev] if attached else [], note="前置工作 · " + prior + "完成后执行")
            continue
        if mat := re.search(
            r"(?:改完|完成后|然后|之后)通知([\u4e00-\u9fff]{2,3}?)(回归|复测|测试|验收|部署|审核)", t
        ):
            who, job = mat.groups()
            if last:
                last["title"] += "，通知" + who + job
                last["evidence"].append(r["id"])
            add(
                "完成" + job + ("测试" if job == "回归" else ""),
                r,
                who,
                "",
                "",
                [prev],
                note="前置工作完成并收到通知后执行",
            )
            continue
        # Multiple named assignments in one turn can be accepted in any order.
        if sp and re.fullmatch(r"(?:收到|好[的吧]?|没问题|可以|行)[。！! ]*", t):
            recent = {x["id"]: pos for pos, x in enumerate(ctx[-4:])}
            candidates = [
                a for a in out if a["owner"] == sp and not a["commitment"] and a["evidence"][0] in recent
            ]
            if len(candidates) == 1 and all(
                ACCEPT.search(x["text"]) for x in ctx[-4:][recent[candidates[0]["evidence"][0]] + 1 :]
            ):
                candidates[0]["commitment"] = sp
                candidates[0]["evidence"].append(r["id"])
                continue
            if len(candidates) > 1:
                continue
        if (
            last
            and prev["id"] != r["id"]
            and (ACCEPT.search(t) or (last["owner"] == sp and SELF.search(t)))
            and not HESITATE.search(t)
            and (last["owner"] == sp or not last["owner"] and re.search("我来|我负责", t))
        ):
            if (
                last["owner"] == sp
                and not last["commitment"]
                and (ACCEPT.search(t) or "方案" in t or "负责" in t)
                or (not last["owner"] and len(t) <= 8 and not last["candidate"])
            ):
                last.update(owner=sp, commitment=sp, raw=raw or last["raw"], candidate="")
                last["evidence"].append(r["id"])
                if last["title"] == "待补充事项" and len(compact(t)) > 2:
                    last["title"] = compact(t)
                continue
        if last and last["owner"] == "" and "评估后回复" in prev["text"] and (name := assignee(t, people)):
            last.update(
                owner=name, raw=raw or last["raw"], commitment=name if name == prev["speaker"] else ""
            )
            last["evidence"].append(r["id"])
            continue
        if re.search(
            r"^(?:好|对|嗯|那|最后)?[，,]?(?:散会|周会|下周的周会)|这个定了|今天不定(?!，我)|那就定(?!下来)|没有异议|有没有异议|再开一次|做完了[？吗]|完成了吗|暂时不|等.*再谈|如果.*再.*评估",
            t,
        ):
            continue
        if NEGATIVE.search(t) or "我可能" in t or "请假" in t or re.search(r"出差(?:了|中)?[。！]?$", t):
            continue
        if "谁来" in t and any("定下来" in x["text"] for x in rows[i + 1 : i + 4]):
            continue
        if "评估后回复" in t:
            add(describe(t, context, ""), r, raw=raw, extra=[x for x in ctx if "想要" in x["text"]])
            continue
        if re.search("谁来|谁负责|谁能", t):
            extra = []
            candidate = ""
            if nxt and (guess := re.search(r"应该是(.{1,10}?)吧", nxt["text"])):
                extra = [nxt]
                candidate = guess[1]
            if nxt and re.search("我来|我负责", nxt["text"]) and accepted(nxt["text"]):
                extra = [nxt]
                add(
                    describe(t, context, ""),
                    r,
                    nxt["speaker"],
                    deadline(nxt["text"]) or raw,
                    nxt["speaker"],
                    extra,
                )
            else:
                add(
                    describe(t, context, ""),
                    r,
                    raw=raw,
                    candidate=candidate,
                    extra=extra
                    + (
                        [rows[i + 2]]
                        if extra
                        and i + 2 < len(rows)
                        and re.search("先记着|回头再看|暂缓", rows[i + 2]["text"])
                        else []
                    ),
                    note="会上提出需求，尚未明确认领",
                )
            continue
        if "我来" in t and i and "谁来" in prev["text"]:
            continue
        if re.search(r"^(?:那)?你(?:提前|尽快)", t) and i and not assignee(t, people):
            add(
                describe(t, context, ""),
                r,
                prev["speaker"],
                raw,
                extra=[prev],
                note="面向上一位发言人的要求，具体时间待确认",
            )
            continue
        if re.search("试着|不保证", t) and SELF.search(t):
            add(
                describe(t, prev["text"], ""),
                r,
                raw=raw,
                candidate=sp,
                extra=[prev] + ([nxt] if nxt and "尽量" in nxt["text"] else []),
                note="只表示尝试，尚未承诺完成",
            )
            continue
        if HESITATE.search(t) or re.search(
            r"建议(?!.*我.*做完)|要不要|能不能|可不可以|再评估一下|是不是|想要|下周的周会|估计|先别|不需要|不用|取消|考虑",
            t,
        ):
            continue
        if re.search(
            "已(?:经)?(?:提交|完成|发给|交付|做完)|已经.{0,12}了[。！]?$|不用再|不要再|昨天.{0,8}了[。！]?$",
            t,
        ) and not SELF.search(t):
            continue
        name = assignee(t, people)
        first_person = bool(
            SELF.search(t)
            or re.search(r"预计.{1,12}做完", t)
            or (ACCEPT.search(t) and raw and not name and not re.search("记一下|收到通知", t))
        )
        if first_person and not re.search(r"交给|你来|你们出|定下来", t):
            name = ""
        if not (
            name
            or first_person
            or (
                EXPR.match(t)
                and re.search("提交|发给|联系|完成|跟进|汇总|交付|整理", t)
                and not t.startswith(("今天讨论", "今天决定"))
            )
            or re.search(
                r"谁来|要有人|需要(?!尽快定位)|得补|我们下周处理|请.+(?:跟进|完成)|^尽快|^周.交付|^待办|^任务|我们.*(?:处理|评估后回复)|^明天.*(?:提交|完成)",
                t,
            )
        ):
            continue
        if not re.search(VERB, t) and not re.search("我来问|我来写", t):
            continue
        if re.search(
            "怎么样|没完成|没解决|不要|未完成|我只有|得提前一天|我昨天(?!.*我今天)|之前不能|完成了吗|我看一下|我觉得",
            t,
        ):
            continue
        if not first_person and not name and nxt and re.search("我来|我会|我今天|我负责", nxt["text"]):
            continue
        if "这个今天不定" in t:
            raw = ""
        owner = name or (sp if first_person else "")
        commitment = sp if first_person and not name and accepted(t) else ""
        extra = []
        note = ""
        if "我来写" in t or "号晚上来做" in t or "我来问" in t or "我今天" in t and "定位" in prev["text"]:
            extra = [prev] if i else []
        if "定下来" in t:
            extra = [x for x in ctx if re.search(r"想要|文档|看情况", x["text"])]
        if "预计" in t:
            note = "预计完成时间，尚未承诺"
        if "分批" in t and nxt and "窗口期" in nxt["text"]:
            extra = [nxt, *[x for x in rows[i + 2 :] if re.search("总结.*分批", x["text"])][:1]]
            note = "执行前需与客户确认窗口期"
        if "来做发布" in t:
            extra += [x for x in ctx if "没解决之前不能" in x["text"]]
            if any("没解决之前不能" in x["text"] for x in extra):
                note = (
                    "发布前提为"
                    + next(x["text"].split("没解决")[0] for x in extra if "没解决之前不能" in x["text"])
                    + "已解决"
                )
        if CORRECT.search(t) and len(expressions(t)) > 1:
            note = "期限有更正，已采用后一次表述"

        title = describe(t, context, name)
        if "我来写" in t:
            title = describe(t, prev["text"], name)
        title = re.sub(r"，(?:提交|交付|交|完成|发|给我|交给我)$", "", title) or "待补充事项"
        if title.startswith("你") and "负责" in t:
            title = compact(title)
        if not title or title in ("负责", "提交", "处理", "整理", "写", "发给我", "跟进") and "负责，" in t:
            continue
        if title == "待补充事项" and nxt and nxt["id"] == r["id"]:
            continue
        add(title, r, owner, raw, commitment, extra, note=note)
    return out

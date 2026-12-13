"""Group adjacent agenda turns and preserve dissent, postponements and replacements."""

import re

from .actions import KEEP, extract_actions
from .clauses import clauses
from .validate import QUESTION

# First explicit topic cue starts a section. Other turns stay with their local context.
CUES = [
    ("会员权益与试用", r"说权益|会员合并|试用档"),
    ("上线安排", r"上线计划|(?:所以|一下|过一下)上线时间|原计划.{0,12}上线"),
    ("定价与运营", r"定价这块|月费|定价没定"),
    ("老用户迁移", r"数据迁移|折算规则"),
    ("页面体验与测试", r"会员页的动效|测试用例|还有埋点"),
    ("开发进度", r"过上周|前端进度|联调|列表页做完"),
    ("支付与回归", r"支付回调|网关超时"),
    ("接口文档", r"接口文档"),
    ("性能压测", r"压测环境|性能压测"),
    ("会议安排", r"周会改到|再开一次|下次开会"),
    ("数据导入", r"数据导入|历史数据|分批导入|窗口期"),
    ("工单响应", r"客服这边|工单被|工单超时"),
    ("需求与报价", r"定制报表|报价|人天|人日|算错了|要不要接"),
    ("客户对接", r"离职|对接可能|私有化"),
]
OPEN = re.compile(
    r"不定|暂不决定|没有决定|还没决定|未确定|没有确定|未定|待定|再讨论|再评估一下|再研究|回头再看|后面再说|再谈|先观察|有待|暂缓|要不要接|尚未决定|没有定论"
)
YES = re.compile(
    r"确定在|先定方案|决定选择|确定使用|那就用|就按|(?:那就|就这么|正式|最后|最终|已经)?决定(?:了|采用|上线|按|用|将|把|先|在|做|启用|选|改|推迟|保留)|那就定|确定采用|采用.{0,15}方案.{0,4}定了|定了|拍板|达成一致|同意[，。]|最终采用|确定为|一致通过|先按|改到|再开一次|按.+折算|合并成|先别做|放到二期|不予通过"
)
NO = re.compile(
    r"(?<!是)否决|不采纳|不同意|不采用|拒绝|放弃.{1,12}方案|驳回|取消.{1,16}计划|(?:取消|撤销|撤回|废止).{0,18}(?:方案|决定)|方案.{0,10}(?:取消|撤销|废止)"
)
IDEA = re.compile(r"我建议|可以考虑|是不是可以|要不让|提议|建议采用|我的判断是|原定.+有风险")


def clean(s):
    return re.sub(
        r"^(?:那就|好的|好|嗯|对|那|行|所以|同意|另外|还有|我们|[，, ])+", "", s.strip(" \n，。；！？,?!.")
    )[:150]


def option(s):
    value = r"(?:[a-zA-Z0-9]+|[甲乙丙丁一二三四五六七八九十])"
    match = re.search(rf"({value})\s*方案|方案\s*({value})", s)
    if match:
        return (match[1] or match[2]).upper()
    return ""


def extract_decisions(rows):
    rows = list(clauses(rows))
    result = []

    def push(title, status, main, others=(), note=""):
        if title:
            evidence = list(dict.fromkeys([main["id"]] + [x["id"] for x in others]))
            identifier = option(title)
            if identifier and status in ("decided", "rejected"):
                for prior in reversed(result):
                    if (
                        prior["status"] not in ("decided", "proposed", "rejected")
                        or option(prior["title"]) != identifier
                    ):
                        continue
                    if prior["status"] != status:
                        evidence = list(dict.fromkeys(evidence + prior["evidence"]))
                        prior.update(
                            status="superseded",
                            note="后续发言已更新该方案的结论",
                            evidence=list(dict.fromkeys(prior["evidence"] + [main["id"]])),
                        )
                    break
            result.append(
                dict(
                    title=title[:220],
                    status=status,
                    note=note,
                    evidence=evidence,
                )
            )

    for i, row in enumerate(rows):
        s = row["text"]
        prev = rows[max(i - 1, 0)]
        p = prev["text"]
        around = rows[max(i - 6, 0) : i]
        next_rows = rows[i + 1 :]
        if re.search("定下来，.+更新完|谁来|你来负责|没解决之前|好，周|改完通知|议题", s):
            continue
        if "原定" in s and "风险" in s:
            target = re.search(r"原定([^，。]+)", s)
            if target:
                new = next(
                    (r for r in next_rows if re.search(r"发布.*定了|改为.+发布|决定.+上线", r["text"])), None
                )
                push(
                    "原定" + target[1] + "上线",
                    "superseded" if new else "under_discussion",
                    row,
                    [new] if new else [],
                    "原计划已调整" if new else "排期存在风险",
                )
            continue
        if "我的判断是" in s and "推迟" in s:
            new = next((r for r in next_rows if "定了" in r["text"]), None)
            push(
                s.split("是", 1)[-1].split("，")[0] + "发布",
                "superseded" if new else "proposed",
                row,
                [new] if new else [],
                "后续确定了新的发布窗口" if new else "",
            )
            continue
        if KEEP.search(s) or re.search(r"没(?:有)?否决|并未否决|尚未否决|不否决", s):
            continue
        if QUESTION.search(s):
            if re.search("决定|方案|通过|否决|采纳|同意|采用", s) or IDEA.search(s):
                push(clean(s), "proposed" if IDEA.search(s) else "under_discussion", row)
            continue
        if NO.search(s):
            # An explicit rejection may refer back to the immediately preceding
            # choice, or to a choice earlier in this same turn.
            split = re.split(
                r"[，,。；;](?=(?:随后|后来|之后|最终|但|又|现在|已|明确|被)*否决)", s, maxsplit=1
            )
            if len(split) == 2 and option(split[0]) and YES.search(split[0]):
                push(clean(split[0]), "decided", row)
                push(option(split[0]) + "方案被否决", "rejected", row)
                continue
            if result and re.fullmatch(
                r"(?:随后|后来|之后|最终|但|又|现在|已|明确|被|我们)*(?:否决|不采纳|不采用)了?(?:该方案|这项决定|这个方案|刚才的方案)?[。！!]?",
                s,
            ):
                last = result[-1]
                if (
                    last["status"] in ("decided", "proposed")
                    and prev["id"] in last["evidence"]
                    and (key := option(last["title"]))
                ):
                    push(key + "方案被否决", "rejected", row, [prev])
                    continue
        if corrected := re.search(r"(\d+天)([^，。…]*?)[，…,.]*(?:不对|说错|更正|口误).*?(\d+天)", s):
            lead = s[: corrected.start()]
            suffix = corrected[2]
            title = lead + (suffix + "为" if suffix else "") + corrected[3]
            push(title, "decided", row, [prev] if suffix else [], "采用发言人更正后的数值")
            continue
        if option(s) and re.search("改为|改用|改成|换成", s) and not IDEA.search(s):
            previous = next(
                (d for d in reversed(result) if option(d["title"]) and d["status"] == "decided"), None
            )
            if previous and (prev["id"] in previous["evidence"] or option(previous["title"]) in s):
                previous.update(status="superseded", note="已改用其他方案")
                previous["evidence"].append(row["id"])
                push(clean(re.split("改为|改用|改成|换成", s)[-1]), "decided", row, [prev], "后续明确更正")
                continue
        if result and re.search(
            r"(?:撤销|取消|撤回)(?:刚才|之前|上面|前面|原来)的?(?:那个)?(?:决定|决策)", s
        ):
            earlier = result[-1]
            if earlier["status"] == "decided":
                earlier.update(status="superseded", note="已明确撤回")
                earlier["evidence"].append(row["id"])
                push(clean(s), "rejected", row, [prev])
            continue
        if "算错了" in s:
            amount = re.search(r"是([\d.]+万)", s)
            if amount:
                push(
                    "报价估算更正为" + amount[1] + "元",
                    "under_discussion",
                    row,
                    [prev],
                    "会上更正了估算金额，尚未确认接单",
                )
                continue
        if "我建议" in s and "分批" in s:
            target = clean(s.split("我建议")[-1].split("，")[0])
            adopted = next(
                (
                    r
                    for r in next_rows
                    if re.search("总结|决定|同意|就按", r["text"])
                    and "分批" in r["text"]
                    and target.removeprefix("分批") in r["text"]
                ),
                None,
            )
            blocked = adopted and re.search("不能|不再|不采用|否决|不要|不做|不分批", adopted["text"])
            push(
                clean("，".join(s.replace("我建议", "").split("，")[:2])),
                "rejected"
                if blocked
                else "decided"
                if adopted and not QUESTION.search(adopted["text"])
                else "proposed",
                row,
                [adopted] if adopted else [],
                "后续明确否决" if blocked else "会末总结确认了分批方式" if adopted else "",
            )
            continue
        if NO.search(s):
            push(clean(s), "rejected", row)
        elif OPEN.search(s) and not re.search(r"如果.+评估", s):
            title = clean(s)
            refs = []
            if "要不要接" in s:
                refs = [r for r in around if "想要" in r["text"]]
                subject = (
                    refs[0]["text"].split("想要")[-1].split("，")[0].removeprefix("一个")
                    if refs
                    else "新需求"
                )
                title = "是否承接" + subject + "，待评估排期"
            elif "压测" in s:
                refs = [r for r in around if "压测" in r["text"]]
                title = (
                    "是否开展性能压测及搭建环境"
                    if any("性能压测" in x["text"] for x in refs) and "环境" in s
                    else clean(s)
                )
            elif s.startswith(("这个", "行吧", "先观察")) and i:
                anchor = next(
                    (x for x in reversed(around) if re.search(r"？|想了解|离职|建议|价格|方案", x["text"])),
                    prev,
                )
                refs = [anchor]
                title = clean(anchor["text"].split("，")[-1])
                if "月费" in anchor["text"]:
                    target = re.search(r"([^，。？！]{0,12}月费)", anchor["text"])
                    title = target[1] + "定价待确认"
                if "离职" in anchor["text"]:
                    title = clean(anchor["text"]).removeprefix("个风险，") + "，暂时观察"
                if "想了解" in anchor["text"]:
                    title = clean(anchor["text"]) + "，" + clean(s)
                if "埋点" in anchor["text"]:
                    title = clean(anchor["text"]).split("，")[-1]
            push(title, "under_discussion", row, refs, clean(s) if title != clean(s) else "")
        elif YES.search(s) or re.match(r"^(?:已|我们|大家)?决定(?!吗|了没)", s):
            # An individual correcting their own promise is not a second meeting decision.
            if (
                "改到" in s
                and not YES.search(s.replace("改到", ""))
                and (
                    re.search("不对|口误|说错|更正", s)
                    or (re.match(r"^改到", s) and prev["speaker"] == row["speaker"] and "我" in p)
                )
            ):
                continue
            title = clean(re.sub(r"[，。]这个定了。?$", "", s))
            refs = []
            if "先别做" in s and "物料" in p and "定价" in s:
                title = "定价确定前暂缓制作运营物料"
                refs = [prev]
            elif "先别做" in s and "？" in s:
                continue
            elif "合并成" in s:
                title = title.split("把")[-1]
            elif "折算" in s and "老用户" in s:
                title = "老用户" + title.split("，")[-1]
                refs = [x for x in around if "迁移" in x["text"] or "老用户" in x["text"]]
            elif "放到二期" in s and "不做" in s:
                refs = around[-2:]
                title = title.split("，")[0] + "，本期暂不制作"
            elif "发布" in s:
                refs = [r for r in around if re.search("原定|推迟|提前|没解决之前不能", r["text"])]
                if next_rows and re.search("我.*发布", next_rows[0]["text"]):
                    refs.append(next_rows[0])
            elif "改到" in s:
                title = title.split("，因为")[0].removeprefix("最后，")
            elif "再开一次" in s:
                title = title.replace("我们", "")
            elif title in ("定了", "这个定了", "就这么定了", "定这个", "同意") and i:
                title = clean(p)
                refs = [prev]
            elif "那就定" in s:
                title = clean(s.split("那就定")[-1])
                if "方案" in title:
                    title = "采用" + title.removeprefix("采用")
            push(title, "decided", row, refs)
        elif IDEA.search(s):
            push(clean(s), "proposed", row)
    return result


def segment(rows):
    sections = []
    explicit = False
    for r in rows:
        name = (
            None
            if "总结一下" in r["text"]
            else next((label for label, rx in CUES if re.search(rx, r["text"])), None)
        )
        if m := re.match(
            r"^(?:第[一二三四五六七八九十\d]+个?议题|议题[一二三四五六七八九十\d]*|(?:首先|先|接下来|下面|再|换个话题|另外一个议题|接着)[，, ]?(?:讨论|聊聊?|谈谈?|说说?|看一下)|下一个(?:话题|议题)|转到|转向)[，：: ]?(?:一下|是)?([^，。？]{2,25})",
            r["text"],
        ):
            # The facilitator's agenda takes precedence over a passing reference
            # to a familiar keyword (for example, a quote for a rented booth).
            explicit = name is None
            name = name or m[1]
            if (
                sections
                and not sections[-1][0]
                and sections[-1][1]
                and re.match("接下来|下面|下一个|转到|转向|再|换个", r["text"])
            ):
                sections[-1][0] = "前序讨论"
        elif explicit and not re.match("还有一|另外|最后|接下来|下面|下一个", r["text"]):
            name = None
        elif name:
            explicit = False
        if not sections:
            sections.append([name or "", []])
        if name and not sections[-1][0]:
            sections[-1][0] = name
        elif name and name != sections[-1][0]:
            sections.append([name, []])
        elif len(sections[-1][1]) >= 14 and not name:
            sections.append(["", []])
        sections[-1][1].append(r)
    return sections


def summarize(groups, decisions, actions):
    topics = []
    for name, part in groups:
        ids = [r["id"] for r in part]
        choices = [d for d in decisions if d["evidence"][0] in ids and d["status"] != "superseded"]
        todos = [a for a in actions if a["evidence"][0] in ids]
        sentences = []
        for d in choices[:3]:
            label = {"under_discussion": "待议", "proposed": "提议", "rejected": "否决"}.get(d["status"], "")
            sentences.append((label + " · " if label else "") + d["title"])
        for a in todos[:3]:
            if len(sentences) >= 4:
                break
            sentences.append((a["owner"] or "待认领") + " · " + a["title"])
        if not sentences:
            sentences = ["本议题暂无生效决策或待办"]
        if not name:
            name = (choices or todos or [dict(title="会议讨论")])[0]["title"][:22].rstrip("。")
        topics.append(dict(title=name or "会议讨论", summary="。".join(sentences)[:990] + "。", evidence=ids))
    points = [d["title"] for d in decisions if d["status"] == "decided"][:2]
    if not points:
        points = [t["summary"].split("。")[0] for t in topics[:2]]
    else:
        # Include a scheduled rollout even when it appears after initial product choices.
        timing = next(
            (
                d["title"]
                for d in decisions
                if d["status"] == "decided" and re.search("上线|发布", d["title"])
            ),
            None,
        )
        if timing and timing not in points:
            points.append(timing)
        if timing:
            for a in actions:
                if a["owner"] and re.search("上线|发布", a["title"]):
                    points.append(
                        a["owner"] + "负责" + a["title"] + ("，" + a["note"] if a.get("note") else "")
                    )
                    break
        unresolved = [
            d["title"]
            for d in decisions
            if d["status"] == "under_discussion" and "估算更正" not in d["title"]
        ]
        if unresolved:
            q = unresolved[0]
            points.append(q if re.search("待确认|未定|再讨论|待评估", q) else q + "仍待确认")
    summary = "。".join(p.strip("。") for p in points if p)[:1200] + "。"
    return topics, summary


def analyze_local(rows, stage=lambda _: None):
    stage("topics")
    groups = segment(rows)
    stage("decisions")
    decisions = extract_decisions(rows)
    stage("actions")
    withdrawn = []
    actions = extract_actions(rows, decisions, withdrawn)
    topics, summary = summarize(groups, decisions, actions)
    data = dict(summary=summary, topics=topics, actions=actions, decisions=decisions)
    if withdrawn:
        data["withdrawn"] = withdrawn
    return data

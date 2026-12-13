"""Chinese deadline expressions. Preserve the source even for an uncertain deadline."""

import re
from datetime import date, timedelta

NUMBER = r"[一二三四五六七八九十两〇零]{1,4}"
CHINESE_DATE = rf"(?:{NUMBER}年)?{NUMBER}月{NUMBER}[号日]"
DAY = (
    CHINESE_DATE
    + r"|(?:\d{4}[-/.年])?\d{1,2}(?:[-/.月]\d{1,2}[日号]?|[日号])|(?:下下|下个|本|这|下)?(?:周|星期|礼拜)[一二三四五六日天]|大后天|今天|明天|后天|明早|今晚|明晚|今日|明日"
)
RANGE = r"(?:这|本|下)?周末|(?:本|这|下)(?:周|个月|月)(?:内|底|初)?|月底|年底|尽快|有空时?|稍后|提前|择日|近期|回头|过两天|下次(?:评审会|会议)?"
EXPR = re.compile(
    rf"(?:(?:{DAY})(?:上午|早上|下午|中午|晚上|晚|下班)?(?:\d{{1,2}}(?:[:：]\d{{2}}|点(?:半)?))?(?:之?前|以内)?|{RANGE})"
)
WD = "一二三四五六日"
OFFSET = {"今天": 0, "今晚": 0, "今日": 0, "明天": 1, "明日": 1, "明早": 1, "明晚": 1, "后天": 2, "大后天": 3}


def date_spans(text):
    """Keep execution times distinct from prices, identifiers and dates describing an object."""
    for match in EXPR.finditer(text):
        before, after = text[: match.start()], text[match.end() :]
        value = match[0]
        if re.match(r"\d", value) and (
            re.search(r"[a-zA-Z0-9_.￥¥$]$|(?:版本号?|金额|报价|预算|单价|售价|价值)(?:为|是)?\s*$", before)
            or re.match(r"[\d.]|\s*(?:(?:万|亿|千|美|欧)?元|万|块|%|％|个|人天|版)", after)
        ):
            continue
        if not value.endswith("前") and (
            re.match(r"的(?:订单|数据|销售|账单|材料|报表|统计|会议|合同|报告|日志|记录|名单|发票)", after)
            or re.search(r"(?:提交|核对|整理|汇总|发给|发送|更新|完成|分析|提供)(?:了|一下)?$", before)
            and re.match(r"的?[\u4e00-\u9fff]{2}", after)
        ):
            continue
        yield match


def expressions(text):
    return [m[0] for m in date_spans(text)]


def corrected_from(text, final):
    """Require a spoken correction connecting the two dates, not two different deliverables."""
    dates = list(date_spans(text))
    for a, b in reversed(list(zip(dates, dates[1:]))):
        middle = text[a.end() : b.start()]
        if (
            b[0] == final
            and a[0] != final
            and re.search(
                r"(?:不对|改到|改成|改为|说错了?|更正|口误|推迟到|提前到)(?:[，,。\s]|改到|改为|改成|应该是|是|到|为)*$",
                middle,
            )
        ):
            return a[0]
    return ""


def without_dates(text):
    for m in reversed(list(date_spans(text))):
        text = text[: m.start()] + text[m.end() :]
    return text


def cn_number(m):
    digits = "零一二三四五六七八九"
    text = m[0].replace("〇", "零").replace("两", "二")
    if "十" in text:
        a, _, b = text.partition("十")
        if len(a) > 1 or len(b) > 1 or "十" in b:
            return text
        return str(digits.index(a or "一") * 10 + digits.index(b or "零"))
    return "".join(str(digits.index(d)) for d in text)


def normalize(raw: str, base: str, previous="") -> str:
    """A bare weekday means the next occurrence including today, explicit 本周 uses Monday."""
    raw = raw.replace(" ", "")
    if not raw or re.search(r"至|到|~|～|或|以内", raw):
        return ""
    if re.match(CHINESE_DATE, raw):
        raw = re.sub(NUMBER, cn_number, raw)
    start = date.fromisoformat(base) if base else None
    try:
        if m := re.match(r"(?:(\d{4})[年./-])?(\d{1,2})[月./-](\d{1,2})", raw):
            if not m[1] and not start:
                return ""
            target = date(int(m[1]) if m[1] else start.year, int(m[2]), int(m[3]))
            if not m[1] and abs((start - target).days) > 180:
                return ""
            return target.isoformat()
        if not start:
            return ""
        if m := re.match(r"(\d{1,2})[号日]", raw):
            day = int(m[1])
            # Only inherit a month from an explicit matching day in the local evidence.
            matches = re.findall(rf"(\d{{1,2}})月0?{day}[日号]", previous)
            if len(set(matches)) == 1:
                return normalize(f"{matches[-1]}月{day}日", base)
            return ""
        if m := re.match(r"(下下|下个|本|这|下)?(?:周|星期|礼拜)([一二三四五六日天])", raw):
            delta = WD.index(m[2].replace("天", "日")) - start.weekday()
            if not m[1]:
                delta %= 7
            elif m[1].startswith("下"):
                delta += 14 if m[1] == "下下" else 7
            return (start + timedelta(days=delta)).isoformat()
        for prefix, delta in OFFSET.items():
            if raw.startswith(prefix):
                return (start + timedelta(days=delta)).isoformat()
    except ValueError, OverflowError:
        pass
    return ""

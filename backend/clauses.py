"""Split compound turns for extraction only. Public evidence still references the original row."""

import re

from .dates import EXPR

# A new explicit actor or a full sentence may start another promise. Keep continuations,
# hedges and corrections together. A name before a verb can also be the sentence subject.
WORK = r"(?:整理|准备|提交|联系|打电话|致电|提供|交付|跟进|发送|处理|发布|汇总|审核|完成|更新|回访|核对|确认|修改|检查|撰写|采购|修订|签署|改|交|发)"
ACTOR = rf"(?:我(?:负责|会|来|明天|周|下周)|(?:请|由)?[\u4e00-\u9fff]{{2,3}}(?:你(?:负责|来|跟进)|负责|(?:在)?(?:[本下]?周[一二三四五六日]|明天|后天).{{0,5}}{WORK}))"
SPLIT = re.compile(
    r"(?<=[。！；!?;？])(?!(?:不对|说错|改为|更正|这个定了|不保证|那我把|[，。]))|(?<=[，,])(?="
    + ACTOR
    + r")"
)

# A second deadline with its own verb and object can share the original actor.
# Repeated times, ranges and corrections alone never make another action.
NEXT_WORK = re.compile(rf"(?<=[，,、])\s*(?=(?:{EXPR.pattern})(?:再|还要|负责)?{WORK}[^，。；、]{{2}})")


def split_work(row):
    parts = NEXT_WORK.split(row["text"])
    if len(parts) == 1 or not (EXPR.search(parts[0]) and re.search(WORK + r"[^，。；、]{2}", parts[0])):
        yield row
        return
    for i, text in enumerate(parts):
        yield {**row, "text": text, "shared_actor": i > 0}


def clauses(rows):
    for r in rows:
        t = r["text"]
        # A phrase such as “改到周五交” is a correction, not a new actor named “改到”.
        points = [
            0,
            *(
                m.start()
                for m in SPLIT.finditer(t)
                if not re.match(r"(?:改到|改为|改成|推迟到|提前到|更正为)" + EXPR.pattern, t[m.start() :])
            ),
            len(t),
        ]
        pieces = [t[a:b].strip() for a, b in zip(points, points[1:]) if t[a:b].strip()]
        if len(pieces) < 2:
            yield r
            continue
        # Do not detach attribution, the complaint before a remedy or spoken acceptance.
        chunks = []
        for x in pieces:
            if chunks and (
                chunks[-1][-1] in "，,"
                and x.startswith("我")
                and not re.search("我来|我负责|决定|负责|改由|那就定", chunks[-1])
                or len(chunks[-1]) <= 5
                and not re.search("负责|我来|决定|同意", chunks[-1])
                or re.match(r"(?:我们|我这边|预计|应该|可能|还没|我今天|这个|改成|哦不对)", x)
                and not re.search(r"决定|方案|提交|完成", chunks[-1])
            ):
                chunks[-1] += x
            else:
                chunks.append(x)
        for text in chunks:
            yield {**r, "text": text}

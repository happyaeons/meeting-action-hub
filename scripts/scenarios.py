"""在项目根目录运行。仅调用本地提取函数，不启动服务，不写会议库。"""

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.notes import analyze_local  # noqa: E402
from backend.transcripts import parse_text  # noqa: E402
from backend.validate import validated  # noqa: E402

DATE = "2026-11-30"
# 自拟案例。预期由人写定，供检查语义，不和字符串逐字比对。
CASES = [
    {
        "id": "C01",
        "name": "只延一个任务",
        "body": "[00:10] 顾琳：我周三提交报价单。\n[00:18] 顾琳：我周五提交合同。\n[00:24] 顾琳：报价单改到周四，合同不变。",
        "expect": "顾琳的报价单改为 12 月 3 日，合同仍为 12 月 4 日。修改依据绑定到报价单。"
    },
    {
        "id": "C02",
        "name": "明确拒绝",
        "body": "[00:01] 赵朗：高远，周三把报价单交给我。\n[00:06] 高远：不行，我这周没时间，别算我。",
        "expect": "任务可保留。高远已拒绝，应撤下生效负责人，保留拒绝原话并提示重新分配。"
    },
    {
        "id": "C03",
        "name": "条件未满足",
        "body": "[00:03] 赵朗：如果客户今天确认窗口，顾琳明天就导入数据。\n[00:12] 顾琳：客户还没确认。",
        "expect": "标出“客户确认窗口后”才可导入。12 月 1 日是附带条件的安排，客户尚未确认。"
    },
    {
        "id": "C04",
        "name": "同名交付物",
        "body": "[00:02] 高远：我周三提交展馆项目的接口文档。\n[00:08] 高远：我周五提交导览项目的接口文档。\n[00:15] 高远：展馆项目的接口文档取消。",
        "expect": "只保留高远 12 月 4 日交的导览项目文档，展馆项目取消记录可查。"
    },
    {
        "id": "C05",
        "name": "两人两件事",
        "body": "[00:02] 赵朗：高远周二提交接口文档，徐川周四提交测试报告。\n[00:11] 高远：没问题。\n[00:17] 徐川：收到。",
        "expect": "高远 12 月 1 日交接口文档，徐川 12 月 3 日交测试报告。两人的答复各归本人。"
    },
    {
        "id": "C06",
        "name": "改口只变责任人",
        "body": "[00:01] 赵朗：高远，周五交报价单。\n[00:08] 高远：我周五出差。\n[00:18] 赵朗：报价单改由徐川负责，截止时间不变。\n[00:25] 徐川：收到。",
        "expect": "只留一条报价单。徐川负责，继承 12 月 4 日期限，保留改派依据。"
    },
    {
        "id": "C07",
        "name": "区分完成和计划",
        "body": "[00:01] 赵朗：上周的合同发出去了吗？\n[00:08] 高远：合同我已经发给客户了，明天我再补一份报价单。",
        "expect": "合同已发，不再待办。高远 12 月 1 日补报价单，应保留一条。"
    },
    {
        "id": "C08",
        "name": "撤回承诺",
        "body": "[00:01] 高远：我周五提交接口文档。\n[00:08] 高远：抱歉，这件事我做不了，得另找人。",
        "expect": "高远明确撤回承诺，应将任务转入待重新分配并保留原日期供核对。"
    },
    {
        "id": "C09",
        "name": "前置任务",
        "body": "[00:01] 许方：我今天下班前改好网关配置。\n[00:08] 赵朗：许方改完以后，徐川再做回归测试。\n[00:15] 徐川：收到。",
        "expect": "许方 11 月 30 日改网关配置。徐川等配置完成再回归，期限没有给出。"
    },
    {
        "id": "C10",
        "name": "团队承诺",
        "body": "[00:01] 赵朗：展板印刷还没决定接不接，我们下周一上午评估后回复。\n[00:09] 夏楠：好，赵朗下周一给结论。",
        "expect": "赵朗 12 月 7 日给出评估结论。是否接单仍待定，不能创建印刷交付任务。"
    }
]


def run(case):
    rows = parse_text(case["body"])
    output = validated(analyze_local(rows), rows, DATE)
    stamps = {r["id"]: r["timestamp"] for r in rows}
    keep = ("title", "owner", "due", "commitment", "status", "risks", "note", "raw")
    actions = [
        {**{k: a.get(k, "") for k in keep}, "source": [stamps[i] for i in a["evidence"]]}
        for a in output["actions"]
    ]
    decisions = [{"title": d["title"], "state": d["status"]} for d in output["decisions"]]
    return {**case, "actions": actions, "decisions": decisions}


def try_case(case):
    try:
        return run(case)
    except Exception as error:
        # 一个样例处理失败时，保留具体异常，让其余样例继续运行。
        return {**case, "error": type(error).__name__ + "  " + str(error)[:350],
                "actions": [], "decisions": []}


if __name__ == "__main__":
    cases = [try_case(c) for c in CASES]
    if "--json" in sys.argv:
        print(json.dumps({"date": DATE, "cases": cases}, ensure_ascii=False))
    else:
        print(f"本地规则复测  |  会议日期 {DATE}  |  自拟对话，逐项人工核对")
        for c in cases:
            print(f"\n{c['id']}  {c['name']}\n{c['body']}\n预期  {c['expect']}")
            if c.get("error"):
                print("运行失败 ", c["error"])
                continue
            if not c["actions"]:
                print("实测  0 条待办")
            for a in c["actions"]:
                print("实测 ", "  ·  ".join([
                    a["title"], a["owner"] or "未定人", a["due"] or "未定日",
                    "承诺人 " + (a["commitment"] or "未确认"),
                    "、".join(a["risks"]) or "无风险标记",
                    "、".join(a["source"]),
                ]), a["note"])
            for d in c["decisions"]:
                print("决策 ", d["title"], d["state"])
        if any(c.get("error") for c in cases):
            sys.exit(1)

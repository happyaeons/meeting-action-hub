"""Reported counterexamples and original rehearsal cases, not a labeled accuracy benchmark."""

import io
import json
from pathlib import Path

import pytest
from openpyxl import Workbook

from backend.notes import analyze_local
from backend.transcripts import parse_text, read_excel
from backend.validate import validated

BASE = "/api/v1/"
MEET = BASE + "meetings"
DAY = "2026-12-07"


def text(lines):
    return "\n".join(f"[00:{i:02}] {row}" for i, row in enumerate(lines.split("/"), 1))


def extract(lines):
    rows = parse_text(text(lines))
    return validated(analyze_local(rows), rows, DAY)


def create(client, lines, **kwargs):
    source = {"title": "复测", "date": DAY, "text": text(lines), **kwargs}
    r = client.post(MEET, json=source)
    assert r.is_success, r.text
    event = json.loads(r.text.splitlines()[-1])
    assert event["stage"] == "complete", event
    return client.get(MEET + "/" + event["result"]["id"]).json()


def test_separate_people_and_deadline_corrections():
    for lines in (
        "林浩：我周二提交预算表。/许青：我周五改一下合同。",
        "主持人：林浩周二提交预算表，许青周五修改合同。",
    ):
        a, b = extract(lines)["actions"]
        assert (a["owner"], a["due"], b["owner"], b["due"]) == ("林浩", "2026-12-08", "许青", "2026-12-11")
        assert "预算表" in a["title"] and "合同" in b["title"]
    a, b = extract("唐佳：我周二提交预算表，周三发给客户，不对，改为周四。")["actions"]
    assert (a["raw"], b["raw"]) == ("周二", "周四")
    a, b = extract("唐佳：我周二提交报价单，周四打电话给客户。")["actions"]
    assert (a["raw"], b["raw"]) == ("周二", "周四")


@pytest.mark.parametrize(
    "reply", ["我来不了，明天出差。", "收到通知了，我没答应。", "好的，但是我明天不能提交报价。"]
)
def test_refusals(reply):
    r = extract("林浩：报价谁来提交？/许青：" + reply)["actions"]
    assert all(not a["commitment"] and not a["owner"] and not a["due"] for a in r)
    assert extract("林浩：预算表谁来整理？/许青：我来不了，明天出差。")["actions"][0]["status"] == "review"


@pytest.mark.parametrize("line", ["我今天已经完成了报告。", "我明天提交报告吗？", "我来不了，明天出差。"])
def test_no_false_assignment(line):
    assert not extract("许青：" + line)["actions"]


def test_acceptance_and_repeat():
    (a,) = extract("徐晴：好的，明天提交报告。")["actions"]
    assert a["owner"] == a["commitment"] == "徐晴"
    (a,) = extract("徐晴：我明天提交报告。/徐晴：我明天提交报告。")["actions"]
    assert set(a["evidence"]) == {"U001", "U002"}


@pytest.mark.parametrize(
    "stop", ["请不要取消预算表。", "预算表不撤销。", "是否取消预算表？", "取消预算表吗？"]
)
def test_do_not_cancel(stop):
    r = extract("林浩：我周三提交预算表。/李明：" + stop)
    assert len(r["actions"]) == 1 and not r.get("withdrawn")
    assert not any(d["status"] == "decided" for d in r["decisions"])


def test_cancellation_restore(client):
    m = create(client, "林浩：我周三提交活动海报。/许青：我周五提交合同。/负责人：不用再提交活动海报了。")
    assert len(m["actions"]) == 1 and "合同" in m["actions"][0]["title"]
    (a,) = m["excluded"]
    assert a["cancelled"] and "海报" in a["title"]
    r = client.patch(BASE + "action-items/" + a["id"], json={"version": 1, "excluded": False})
    assert r.json()["status"] == "review"
    updated = client.get(MEET + "/" + m["id"]).json()
    assert len(updated["actions"]) == 2 and not updated["excluded"] and "已取消" not in updated["summary"]
    assert updated["decisions"][0]["status"] == "superseded"


def test_reassignment_and_different_objects():
    (a,) = extract("主管：李明周三提交预算表。/主管：改由小孙周四提交这份预算表。/小孙：收到。")["actions"]
    assert a["owner"] == a["commitment"] == "小孙" and a["raw"] == "周四"
    (a,) = extract("唐佳：我周五提交合同。/唐佳：客户访谈时间待定。")["actions"]
    assert a["raw"] == "周五"


def test_material_date_money_versions():
    (a,) = extract("唐佳：我本周五前提交12月1日的订单统计。")["actions"]
    assert a["due"] == "2026-12-11" and "12月1日" in a["title"]
    (b,) = extract("唐佳：我负责签约，合同金额12.5万元。")["actions"]
    assert not b["due"] and "12.5万元" in b["title"]
    (c,) = extract("唐佳：我周三提交设计稿v12.11。")["actions"]
    assert c["raw"] == "周三" and "v12.11" in c["title"]


def test_decision_history():
    r = extract("主持：决定采用A方案。/许青：A方案被否决。")
    assert [d["status"] for d in r["decisions"]] == ["superseded", "rejected"]
    assert "决定采用A方案" not in r["summary"]
    for s in ["是否决定采用甲方案？", "我们决定采用甲方案了吗？"]:
        assert all(d["status"] == "under_discussion" for d in extract("林浩：" + s)["decisions"])
    r = extract("林浩：最终采用方案B。/林浩：不对，改为方案C。")
    assert "方案C" in r["summary"] and "方案B" not in r["summary"]


def test_corrected_period_and_negation():
    r = extract("林浩：审查周期是7天，不对，说错了，应该是10天。")
    assert "审查周期是10天" in r["summary"] and "7天" not in r["summary"] and "体验" not in r["summary"]
    r = extract("林浩：我建议分批发布。/林浩：最后总结一下，不能分批发布。")
    assert not any(d["status"] == "decided" for d in r["decisions"])


def test_evidence_edit_and_bad_timestamp(client):
    m = create(client, "", text="[00:78] 林芳：我周五提交清单。\n[00:01] 林芳：我周三提交预算表。")
    url = MEET + "/" + m["id"]
    edit = BASE + "action-items/" + m["actions"][0]["id"]
    assert client.patch(edit, json={"version": 1, "owner": "待定"}).status_code == 400
    for i, confirm in enumerate([False, True], 1):
        a = client.patch(edit, json={"version": i, "title": "核对清单" + str(i), "confirm": confirm}).json()
        assert a["status"] == "review" and "来源时间戳无效" in a["risks"] and not a["reviewed"]
    assert "来源时间戳无效" in client.get(url + "/export.md").text
    assert client.patch(edit, json={"version": 3, "evidence": ["U999"]}).status_code == 400
    a = client.patch(edit, json={"version": 3, "evidence": ["U002"], "clear_commitment": True}).json()
    assert not a["due"] and not a["commitment"] and "来源时间戳无效" not in a["risks"]
    manual = dict(title="人工补充", owner="许青", due=DAY, evidence=["U001"])
    assert client.post(url + "/action-items", json=manual).is_success
    assert client.post(url + "/action-items", json=manual).status_code == 409
    assert client.get(url).json()["actions"][-1]["status"] == "review"


def test_history_summary_and_export(client):
    m = create(client, "主持人：决定采用A方案。/林浩：我明天提交报告。")
    url = MEET + "/" + m["id"]
    assert client.patch(
        BASE + "decisions/" + m["decisions"][0]["id"], json={"status": "superseded", "version": 1}
    ).is_success
    assert client.patch(
        BASE + "action-items/" + m["actions"][0]["id"],
        json={"excluded": True, "exclusion_reason": "已移交", "version": 1},
    ).is_success
    updated = client.get(url).json()
    for title in ["决定采用A方案", "提交报告"]:
        assert title not in updated["summary"] and title not in str(updated["topics"])
    md = client.get(url + "/export.md").text
    assert "暂无待办" in md and "已移交" in md
    assert "决定采用A方案" not in md.split("## 待议与历史记录")[0]
    form = dict(title="需复核", status="under_discussion", evidence=["U002"])
    key = client.post(url + "/decisions", json=form).json()["id"]
    patch = BASE + "decisions/" + key
    assert client.patch(
        patch, json={"version": 1, "evidence": ["U001"], "excluded": True, "exclusion_reason": "待复查"}
    ).is_success
    assert client.get(url).json()["excluded_decisions"][0]["evidence"] == ["U001"]
    assert client.patch(patch, json={"version": 2, "excluded": False}).is_success
    assert not client.get(url).json()["excluded_decisions"]


def sheets(order):
    wb = Workbook()
    for i, title in enumerate(["预算会", "招聘会"]):
        ws = wb.create_sheet(title) if i else wb.active
        ws.title = title
        ws.append(["会议名称", "日期", "时间戳", "序号", "发言人", "内容"])
        for n, ts in zip(order, ["00:09", "00:02"]):
            ws.append([title, f"2026-12-0{i + 1}", ts, n, "林浩", "我明天10:30前提交预算表。"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_group_order_provenance(client):
    one, two = read_excel(sheets([2, 1]))
    assert one["title"] == "预算会" and two["date"] == "2026-12-02"
    for sheet in (one, two):
        assert [r["timestamp"] for r in sheet["rows"]] == ["00:02", "00:09"]
        assert [r["source_row"] for r in sheet["rows"]] == [3, 2]
    for order in [[2, 2], [1, 3], [1, None]]:
        with pytest.raises(ValueError):
            read_excel(sheets(order))
    row = one["rows"][0]
    row["speaker"] = ""
    m = create(client, "", rows=[row], text=row["text"])
    assert m["rows"][0]["text"] == row["text"] and not m["rows"][0]["speaker"]
    assert "预算会 第 3 行" in client.get(MEET + "/" + m["id"] + "/export.md").text
    t = parse_text("[00:05] 我明天10:30前提交预算表。")[0]
    assert t["text"] == row["text"] and not t["speaker"]


def test_relative_vs_pinned_dates(client):
    m = create(client, "许青：我明天提交预算表。/林浩：我明天提交报价单。/小孙：我明天提交清单。")
    a, b, c = m["actions"]
    for t, patch in [(a, {"title": "核实预算表", "confirm": True}), (c, {"due": "2026-12-20"})]:
        assert client.patch(BASE + "action-items/" + t["id"], json={"version": 1, **patch}).is_success
    url = MEET + "/" + m["id"]
    assert (
        client.patch(url, json={"version": 1, "title": m["title"], "date": "2026-12-10"}).json()["adjusted"]
        == 2
    )
    assert [x["due"] for x in client.get(url).json()["actions"]] == ["2026-12-11", "2026-12-11", "2026-12-20"]


def test_versions_and_followup(client):
    lines = "许青：我明天提交合同。/李华：预算表谁来整理？/李华：定价再讨论。"
    m = create(client, lines, project="项目甲")
    mid = m["id"]
    url = MEET + "/" + mid
    task = m["actions"][0]
    assert client.patch(BASE + "action-items/" + task["id"], json={"version": 1, "status": "done"}).is_success
    prep = client.get(url + "/prepare").json()
    assert len(prep["unfinished"]) == len(prep["owners"]) == len(prep["open_decisions"]) == 1
    sid = client.post(
        BASE + "schedules",
        json={
            "title": "下次",
            "previous": mid,
            "project": "项目甲",
            "date": "2026-12-15",
            "start_time": "10:30",
        },
    ).json()["id"]
    follow = MEET + "/" + sid
    assert client.get(follow).json()["previous"] == mid
    assert client.patch(url + "/previous", json={"previous": sid, "version": 1}).status_code == 400
    assert client.patch(url + "/pin", json={"pinned": True, "version": 1}).is_success
    rev = create(client, lines, project="项目甲", revision_of=mid, revision_version=2)
    new = MEET + "/" + rev["id"]
    assert rev["family"] == mid and rev["pinned"] and len(rev["versions"]) == 2
    assert client.get(follow).json()["previous"] == rev["family"]
    assert len(client.get(MEET).json()) == len(client.get(BASE + "tasks").json()) == 2
    assert create(client, lines, project="项目甲")["id"] == rev["id"]
    assert "历史版本" in client.get(url + "/export.md").text
    assert (
        client.patch(BASE + "action-items/" + task["id"], json={"version": 2, "status": "todo"}).status_code
        == 404
    )
    assert client.post(new + "/versions/" + sid + "/activate?version=1").status_code == 404
    assert client.post(new + "/versions/" + mid + "/activate?version=1").is_success
    assert client.get(url).json()["actions"][0]["status"] == "done"
    assert client.delete(url + "?version=4").is_success
    assert client.get(new).status_code == 404 and not client.get(BASE + "tasks").json()
    assert client.post(BASE + "trash/" + mid + "/restore?version=5").is_success
    assert client.get(new).is_success and len(client.get(BASE + "tasks").json()) == 2
    assert client.delete(url + "?version=6").is_success
    assert client.delete(BASE + "trash/" + mid + "?version=7").is_success
    assert not client.get(follow).json()["previous"] and client.get(new).status_code == 404


def test_unlink_and_cycles(client):
    a, b = [create(client, "林浩：我周二提交预算表。", attendees=p) for p in ["林浩", "林浩、小吴"]]
    assert a["id"] != b["id"] and a["title"] == b["title"] and not b["previous"]

    def link(current, prior, version=1):
        return client.patch(
            MEET + "/" + current["id"] + "/previous", json={"version": version, "previous": prior}
        )

    assert link(b, a["id"]).is_success
    assert link(a, b["id"]).status_code == 400
    assert link(a, a["id"]).status_code == 400
    assert link(b, "").status_code == 409 and link(b, "", 2).is_success


def test_bad_model_payload():
    rows = parse_text(text("林浩：我周二提交周报。/徐晴：我安排生日会。"))
    draft = analyze_local(rows)
    draft["actions"] = [dict(title="买厂房", evidence=["U001"], owner="林浩", commitment="徐晴", raw="周二")]
    draft["decisions"] = [dict(title="决定开设海外分部", evidence=["U002"], status="decided")]
    result = validated(draft, rows, DAY, model=True)
    job = result["actions"][0]
    assert "模型推断缺少依据" in job["risks"] and not job["owner"] and not job["commitment"]
    assert result["decisions"][0]["status"] == "under_discussion"


def test_seed_failure_can_retry(tmp_path, monkeypatch):
    from backend import storage

    db = storage.Database(tmp_path / "test.db")
    source = tmp_path / "sample.xlsx"
    monkeypatch.setattr(storage, "SAMPLE", source)
    source.write_bytes(b"corrupt")
    db.seed()
    assert not db.meetings()
    source.write_bytes(sheets([2, 1]))
    db.seed()
    db.seed()
    assert len(db.meetings()) == 2 and all(m["sample"] for m in db.meetings())


def test_topic_boundary():
    v = extract(
        "主持人：首先讨论展位租赁。/许青：我周二提交报价单。/主持人：接下来讨论统一订餐。/林浩：我周四整理名单。"
    )
    assert [t["title"] for t in v["topics"]] == ["展位租赁", "统一订餐"]


# These refer to the original rehearsal page, not to the examples above.
def rehearsal_cases():
    page = (Path(__file__).parents[1] / "docs/rehearsal.html").read_text()
    return json.JSONDecoder().raw_decode(page.split("const data=")[1])[0]


@pytest.mark.parametrize("case", rehearsal_cases(), ids=lambda d: d["id"])
def test_rehearsal(case):
    rows = parse_text(case["text"])
    r = validated(analyze_local(rows), rows, case["date"])
    expected = {
        "T01": [("小林", "2026-11-26")],
        "T02": [("小孙", "2026-11-26")],
        "T03": [],
        "T04": [],
        "T05": [("刘明", "2026-11-27")],
        "T06": [("唐佳", "2026-11-24"), ("周鹏", "2026-11-26")],
        "T07": [("唐佳", "2026-11-24"), ("唐佳", "2026-11-26")],
        "T08": [("王芳", "")],
        "T09": [],
        "T10": [("林芳", "2026-11-27")],
        "T11": [("许文", "2026-11-27")],
        "T12": [],
        "T13": [("李欣", "")],
        "T14": [("林芳", "2026-11-27")],
        "T15": [("许明", "")],
        "T16": [("许方", "2026-11-24")],
    }
    key = case["id"]
    assert [(a["owner"], a["due"]) for a in r["actions"]] == expected[key]
    if key in {"T08", "T10", "T13", "T14", "T15"}:
        assert r["actions"][0]["status"] == "review"
    if key in {"T03", "T12"}:
        assert r["withdrawn"] and any("取消" in d["title"] for d in r["decisions"])
    if key in {"T01", "T02", "T05", "T11", "T16"}:
        assert r["actions"][0]["commitment"] == expected[key][0][0]


@pytest.mark.parametrize("middle", ["，", "。/主持："])
def test_rejected_reference(middle):
    r = extract("主持：已决定采用A方案" + middle + "随后明确否决。")
    assert "采用A方案" not in r["summary"]
    assert [d["status"] for d in r["decisions"]] == ["superseded", "rejected"]


def test_correction_and_partial_cancellation():
    lines = "许青：我周二提交合同。/小孙：我周三提交预算表。"
    a, b = extract(lines + "/许青：合同改到周四。")["actions"]
    assert a["raw"] == "周四" and b["raw"] == "周三"
    (t,) = extract(lines + "/主管：请不要取消预算表，取消合同。")["actions"]
    assert "预算表" in t["title"]
    (a,) = extract("林浩：我周二提交合同1.5版。")["actions"]
    assert a["raw"] == "周二" and "1.5版" in a["title"]


def test_missing_samples_keep_workspace_usable(client, monkeypatch, tmp_path):
    from backend import main, storage

    missing = tmp_path / "absent.xlsx"
    monkeypatch.setattr(storage, "SAMPLE", missing)
    monkeypatch.setattr(main, "SAMPLE", missing)
    monkeypatch.setattr(main, "DEMO_AUDIO", tmp_path / "absent.mp3")
    main.db.seed()
    health = client.get(BASE + "health").json()
    assert not health["sample_workbook"] and not health["sample_audio"]
    assert client.get(BASE + "sample.xlsx").status_code == 404
    assert client.get(BASE + "sample.mp3").status_code == 404
    assert client.get(MEET).json() == []
    assert create(client, "小李：我明天提交报告。")["actions"][0]["owner"] == "小李"


def test_sample_roundtrip(client, sample_workbook):
    from openpyxl import load_workbook

    from backend.storage import SAMPLE

    book = load_workbook(SAMPLE, read_only=True, data_only=True)
    try:
        original = {i: r for i, r in enumerate(book["转写文本"].values, 1) if i > 1 and r[4]}
    finally:
        book.close()
    assert client.get(BASE + "health").json()["sample_workbook"]
    sample = client.get(BASE + "sample.xlsx")
    assert sample.status_code == 200 and sample.content == SAMPLE.read_bytes()
    ms = client.post(BASE + "import", files={"file": (SAMPLE.name, sample.content)}).json()
    used = set()
    for payload in ms:
        m = create(
            client, "", **{k: payload[k] for k in ("title", "date", "kind", "attendees", "text", "rows")}
        )
        for r in m["rows"]:
            i = r["source_row"]
            assert i not in used
            used.add(i)
            assert (
                payload["source_id"],
                r["source_order"],
                r["timestamp"],
                r["speaker"],
                r["text"],
            ) == original[i]
        assert all(set(a["evidence"]) <= {r["id"] for r in m["rows"]} for a in m["actions"] + m["decisions"])
        if payload["source_id"] == "EX02":
            assert "签售" in m["summary"]
            r = client.get(MEET + "/" + m["id"] + "/export.md")
            assert all(v in r.text for v in ["沈安", "展位图", "2026-12-10", "转写文本 第 7 行"])
            assert m["date"] in r.headers["content-disposition"]
    assert used == set(original) and len(used) == 14


def test_unattached_recording_expiry(client):
    import os

    from backend import audio

    key = "b" * 32
    draft = audio.playback_path(key)
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_bytes(b"draft")
    audio.expire_drafts()
    assert draft.is_file()
    os.utime(draft, (1, 1))
    other = audio.audio_path("1" * 32)
    other.write_bytes(b"saved")
    os.utime(other, (1, 1))
    audio.expire_drafts()
    assert other.is_file() and not draft.exists()


def test_unchanged_legacy_sample_not_duplicated(tmp_path, sample_workbook):
    from sqlalchemy import update

    from backend.storage import Database, fingerprint, meeting, sample_sources

    db = Database(tmp_path / "legacy.db")
    s = next(sample_sources())
    key = db.create(s)["id"]
    prior = fingerprint(s.model_copy(update={"attendees": ""}), parse_text(s.text))
    with db.engine.begin() as c:
        c.execute(update(meeting).where(meeting.c.id == key).values(rules="", digest=prior))
    assert db.meetings()[0]["legacy"] and db.create(s) == {"id": key, "existing": True}
    assert not db.create(s.model_copy(update={"attendees": "换人"}))["existing"]


def rewritten():
    import ast

    path = Path(__file__).parents[1] / "scripts/scenarios.py"
    records = ast.parse(path.read_text())
    return next(
        ast.literal_eval(node.value)
        for node in records.body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "CASES"
    )


@pytest.mark.parametrize("case", rewritten(), ids=lambda d: d["id"])
def test_rewritten(case):
    rows = parse_text(case["body"])
    data = validated(analyze_local(rows), rows, "2026-11-30")
    key = case["id"]
    tasks = data["actions"]
    expected = {
        "C01": [("报价单", "顾琳", "2026-12-03"), ("合同", "顾琳", "2026-12-04")],
        "C02": [("报价单", "", "2026-12-02")],
        "C03": [("导入数据", "顾琳", "2026-12-01")],
        "C04": [("导览项目", "高远", "2026-12-04")],
        "C05": [("接口文档", "高远", "2026-12-01"), ("测试报告", "徐川", "2026-12-03")],
        "C06": [("报价单", "徐川", "2026-12-04")],
        "C07": [("报价单", "高远", "2026-12-01")],
        "C08": [("接口文档", "", "2026-12-04")],
        "C09": [("网关", "许方", "2026-11-30"), ("回归", "徐川", "")],
        "C10": [("评估", "赵朗", "2026-12-07")],
    }
    for task, (term, owner, due) in zip(tasks, expected[key], strict=True):
        assert term in task["title"] and task["owner"] == owner and task["due"] == due
    a = tasks[0]
    if key == "C01":
        assert "U003" in a["evidence"] and "U003" not in tasks[1]["evidence"]
    elif key in ("C02", "C08"):
        assert a["status"] == "review" and not a["commitment"] and "U002" in a["evidence"]
    elif key == "C03":
        assert "前置条件待确认" in a["risks"] and "客户还没确认" in a["note"]
    elif key == "C04":
        assert "展馆项目" in data["withdrawn"][0]["title"]
    elif key == "C05":
        assert [(t["commitment"], t["evidence"][-1]) for t in tasks] == [("高远", "U002"), ("徐川", "U003")]
    elif key == "C06":
        assert a["commitment"] == "徐川" and "U003" in a["evidence"]
    elif key == "C09":
        assert tasks[1]["time_kind"] == "依赖前置" and tasks[1]["commitment"] == "徐川"
    elif key == "C10":
        assert "回复" in a["title"] and data["decisions"][0]["status"] == "under_discussion"


def test_edited_model_summary_no_longer_presents_superseded_choice(client, monkeypatch):
    from backend import storage
    from backend.schema import Extraction

    def offline(source, rows, stage):
        draft = analyze_local(rows)
        draft.update(summary="已决定采用A方案。")
        return Extraction.model_validate(draft)

    monkeypatch.setattr(storage, "analyze_model", offline)
    m = create(client, "林浩：决定采用A方案。", engine="deepagents")
    assert m["decisions"][0]["status"] == "decided"
    assert client.patch(
        BASE + "decisions/" + m["decisions"][0]["id"], json={"version": 1, "status": "superseded"}
    ).is_success
    url = MEET + "/" + m["id"]
    assert "采用A方案" not in client.get(url).json()["summary"]
    assert "采用A方案" not in client.get(url + "/export.md").text.split("## 待议与历史记录")[0]


def test_tone_not_accepted_as_meeting(client):
    import wave

    import numpy as np

    from backend import audio

    if not audio.ready():
        pytest.skip("Local audio models unavailable")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as track:
        track.setnchannels(1)
        track.setsampwidth(2)
        track.setframerate(16000)
        samples = np.sin(np.arange(16000 * 12) * 2 * np.pi * 440 / 16000)
        track.writeframes((samples * 6000).astype("<i2").tobytes())
    r = client.post(BASE + "transcribe", files={"file": ("tone.wav", buf.getvalue())})
    event = json.loads(r.text.splitlines()[-1])
    assert event["stage"] == "error" and ("人声" in event["message"] or "讲话" in event["message"])
    assert not list(audio.AUDIO.rglob("*.mp3"))

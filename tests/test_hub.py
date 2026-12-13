"""Regression checks for the local meeting workflow."""

import io
import json
import os
from pathlib import Path

import pytest
from openpyxl import Workbook

from backend import audio
from backend.dates import normalize
from backend.notes import analyze_local
from backend.storage import Database
from backend.transcripts import parse_text, read_file, stamp_ms
from backend.validate import validated


def analyze(text, base="2026-12-10"):
    rows = parse_text(text)
    return validated(analyze_local(rows), rows, base)


@pytest.mark.parametrize(
    ("raw", "base", "target"),
    [
        ("本周五", "2026-11-30", "2026-12-04"),
        ("下周一", "2026-11-23", "2026-11-30"),
        ("明天下午", "2026-12-31", "2027-01-01"),
        ("周三之前", "2026-12-04", "2026-12-09"),
        ("上周三", "2026-12-10", ""),
        ("十二月十八号", "2026-12-10", "2026-12-18"),
        ("二〇二六年十二月二十日", "", "2026-12-20"),
        ("12月8日", "", ""),
        ("明天", "", ""),
        ("月底", "2026-12-10", ""),
        ("有空时", "2026-12-10", ""),
        ("2026/12/15", "", "2026-12-15"),
        ("2026-02-30", "", ""),
        ("下周", "2026-12-10", ""),
        ("周二到周四", "2026-12-10", ""),
        ("1月2号", "2026-12-31", ""),
        ("明天", "2026-12-30", "2026-12-31"),
        ("后天", "2026-12-30", "2027-01-01"),
    ],
)
def test_dates(raw, base, target):
    assert normalize(raw, base) == target


def test_turns_and_files():
    text = "[00:12:18] 张三：我在 14:35 前交。 \n李四 [01:23] 好的\n张三：收到\n没有标记"
    turns = parse_text(text)
    assert [x["speaker"] for x in turns] == ["张三", "李四", "张三", ""]
    assert [x["timestamp"] for x in turns] == ["00:12:18", "01:23", "", ""]
    assert stamp_ms("1:26") == 86000 and stamp_ms("00:60") is None
    assert read_file("a.md", text.encode("gb18030"))[0]["rows"] == turns
    assert read_file("a.txt", text.encode("utf-8-sig"))[0]["rows"] == turns
    with pytest.raises(ValueError):
        read_file("a.xlsx", b"broken")
    with pytest.raises(ValueError):
        read_file("a.exe", b"not supported")
    with pytest.raises(ValueError):
        parse_text(" ")
    w = Workbook()
    w.active.append(["时间戳", "发言人", "内容"])
    w.active.append(["00:02", "张三", "我来汇总记录。"])
    buffer = io.BytesIO()
    w.save(buffer)
    assert read_file("会议.xlsx", buffer.getvalue())[0]["rows"][0]["text"] == "我来汇总记录。"


def test_promises_and_corrections():
    a = analyze("王宁：小王，你负责整理数据，周五交，不对，周四交。\n小王：好的。")["actions"]
    assert len(a) == 1
    assert (a[0]["owner"], a[0]["commitment"], a[0]["due"]) == ("小王", "小王", "2026-12-10")
    assert a[0]["evidence"] == ["U001", "U002"]
    b = analyze("王宁：我来跟进客户反馈。\n张勇：我明天提交报价方案。")["actions"]
    assert [x["owner"] for x in b] == ["王宁", "张勇"]
    assert not b[0]["due"] and b[0]["status"] == "review"
    c = analyze("张三：小王周五前提交原型。")["actions"][0]
    assert c["owner"] == "小王" and c["commitment"] == "" and c["status"] == "review"
    t = analyze("张三：我周五提交合同。\n张三：不对，改成周四。")["actions"][0]
    assert t["raw"] == "周四" and len(t["evidence"]) == 2


def test_no_guessing():
    assert not analyze("王宁：要不让小李做一下？")["actions"]
    t = analyze("说话人 1：我明天提交文档。")["actions"][0]
    assert t["candidate"] == "说话人 1" and not t["owner"]
    t = analyze("王宁：这个事情我们下周处理。")["actions"][0]
    assert t["raw"] == "下周" and not t["due"] and not t["owner"]
    t = analyze("高远：我来整理清单，尽快提交。")["actions"][0]
    assert not t["due"] and t["status"] == "review"
    assert analyze("王宁：那就定 B 方案。")["decisions"][0]["status"] == "decided"
    assert analyze("王宁：A 方案和 B 方案都再评估一下。")["decisions"][0]["status"] == "under_discussion"
    assert analyze("王宁：我建议采用 A 方案。")["decisions"][0]["status"] == "proposed"
    assert analyze("王宁：否决方案 A。")["decisions"][0]["status"] == "rejected"
    assert not analyze("王宁：我们昨天已经完成验收了。")["actions"]


def test_two_assignments_in_one_turn():
    a = analyze("主持人：请小张周三完成合同审核，小李周五联系供应商。")["actions"]
    assert [(x["owner"], x["raw"]) for x in a] == [("小张", "周三"), ("小李", "周五")]
    assert a[0]["evidence"] == a[1]["evidence"] == ["U001"]


def test_reassignment_with_absence_and_acceptance():
    data = analyze(
        "[00:01] 王琳：小陈，你周三提交预算表。\n[00:05] 小陈：我周三出差。\n"
        "[00:08] 王琳：改由小孙周四提交预算表。\n[00:12] 小孙：收到。",
        "2026-11-23",
    )
    (a,) = data["actions"]
    assert (a["title"], a["owner"], a["due"], a["commitment"]) == ("提交预算表", "小孙", "2026-11-26", "小孙")
    assert a["evidence"][0] == "U003" and "U004" in a["evidence"]
    assert any("小陈" in d["title"] and d["status"] == "superseded" for d in data["decisions"])


@pytest.mark.parametrize(
    "text",
    [
        "[00:10] 郑凯：我周五提交活动海报。\n[00:20] 张敏：活动取消了，海报不用做了。",
        "[00:22] 许文：我周三提交投标书。\n[00:25] 许文：不对，改成周五。\n[00:40] 许文：投标取消了，这份投标书不用交了。",
    ],
)
def test_cancelled_promise(text):
    data = analyze(text)
    assert not data["actions"]
    assert "已取消" in data["summary"]
    assert set(data["decisions"][0]["evidence"]) == {r["id"] for r in parse_text(text)}


def test_unrelated_cancellation_and_tentative_change():
    data = analyze(
        "[00:01] 李明：我明天提交合同。\n[00:05] 韩玲：要不改成下周再交？\n[00:20] 李明：活动取消了，海报不用做了。"
    )
    (task,) = data["actions"]
    assert task["raw"] == "明天" and task["evidence"] == ["U001"]


def test_two_distinct_deadlines_with_one_actor():
    data = analyze("[00:04] 唐佳：我周二提交报价单，周四联系客户。", "2026-11-23")
    a, b = data["actions"]
    assert a["owner"] == b["owner"] == a["commitment"] == b["commitment"] == "唐佳"
    assert a["evidence"] == b["evidence"] == ["U001"]
    assert (a["title"], a["due"], b["title"], b["due"]) == (
        "提交报价单",
        "2026-11-24",
        "联系客户",
        "2026-11-26",
    )


def test_retracted_date():
    (task,) = analyze("[00:05] 许明：我周五交合同。\n[00:10] 许明：周五来不及，具体时间待定。")["actions"]
    assert not task["raw"] and not task["due"] and task["owner"] == "许明"
    assert task["evidence"] == ["U001", "U002"] and "缺少截止时间" in task["risks"]


@pytest.mark.parametrize(("prefix", "warning"), [("", "来源缺少时间戳"), ("[00:78] ", "来源时间戳无效")])
def test_bad_source_time(prefix, warning):
    (task,) = analyze(prefix + "林芳：我周五提交清单。")["actions"]
    assert warning in task["risks"] and task["status"] == "review"


def test_invalid_model_evidence():
    rows = parse_text("张三：我来整理记录。")
    data = analyze_local(rows)
    data["actions"][0].update(owner="不存在", raw="明天", commitment="李四")
    t = validated(data, rows, "2026-12-10")["actions"][0]
    assert not any(t[k] for k in ("owner", "raw", "commitment", "due"))
    data["actions"][0]["evidence"] = ["U500"]
    with pytest.raises(ValueError):
        validated(data, rows, "2026-12-10")


def test_workbook(sample_workbook):
    data = read_file(sample_workbook.name, sample_workbook.read_bytes())
    assert [len(m["rows"]) for m in data] == [4, 6, 4]
    first, second, third = [analyze(m["text"], m["date"]) for m in data]
    assert [d["status"] for d in first["decisions"]] == ["decided", "under_discussion"]
    assert [(a["owner"], a["due"]) for a in first["actions"]] == [
        ("小罗", "2026-12-11"), ("小陈", "2026-12-10")
    ]
    corrected = second["actions"][0]
    assert (corrected["owner"], corrected["due"]) == ("沈安", "2026-12-10")
    assert corrected["evidence"] == ["U002", "U003", "U004"]
    assert all("海报" not in x["title"] for x in third["actions"])
    assert any("海报" in x["title"] for x in third["withdrawn"])
    assert any(x["owner"] == "许宁" and not x["due"] for x in third["actions"])
    for m, res in zip(data, [first, second, third]):
        turns = {r["id"]: r for r in m["rows"]}
        for x in res["decisions"] + res["actions"]:
            assert x["evidence"] and all(
                turns[k]["timestamp"] and turns[k]["text"] and turns[k]["speaker"] for k in x["evidence"]
            )


def result(r):
    assert r.status_code == 200, r.text
    events = list(map(json.loads, r.text.splitlines()))
    assert events[-1]["stage"] == "complete", events
    return events[-1]["result"]


def test_database_flow(client):
    base = "/api/v1/"
    payload = {
        "title": "测试",
        "date": "2026-12-10",
        "text": "[10:30] 李华：我来提交报告。\n[10:40] 王杰：那就定 B 方案。",
    }
    mid = result(client.post(base + "meetings", json=payload))["id"]
    assert result(client.post(base + "meetings", json=payload)) == {"existing": True, "id": mid}
    assert result(client.post(base + "meetings", json={**payload, "fresh": True}))["id"] != mid
    url = base + "meetings/" + mid
    m = client.get(url).json()
    task = m["actions"][0]
    edit = base + "action-items/" + task["id"]
    assert client.patch(edit, json={"status": "done", "version": 1}).status_code == 400
    assert (
        client.patch(edit, json={"due": "2026-12-18", "confirm": True, "version": 1}).json()["status"]
        == "todo"
    )
    assert client.patch(edit, json={"version": 1, "status": "done"}).status_code == 409
    assert client.patch(edit, json={"version": 2, "status": "done"}).json()["status"] == "done"
    assert len(client.get(base + "items/" + task["id"] + "/history").json()) == 2
    d = m["decisions"][0]
    assert client.patch(
        base + "decisions/" + d["id"],
        json={"title": "待评估方案 C", "version": 1, "status": "under_discussion"},
    ).is_success
    doc = client.get(url + "/export.md").text
    assert all(v in doc for v in ["2026-12-18", "提交报告", "已完成", "待评估方案 C", "10:30"])
    assert (
        client.post(url + "/action-items", json={"title": "额外工作", "evidence": ["BAD"]}).status_code == 400
    )
    assert client.post(url + "/action-items", json={"title": "额外工作", "evidence": ["U002"]}).is_success
    assert client.patch(edit, json={"version": 3, "excluded": True}).is_success
    m = client.get(url).json()
    assert m["actions"][0]["title"] == "额外工作" and m["excluded"][0]["status"] == "done"
    assert client.patch(edit, json={"version": 4, "excluded": False}).is_success
    assert len(client.get(url).json()["actions"]) == 2
    assert client.get(base + "meetings/nope").status_code == 404


def test_bad_audio(client):
    if not audio.ready():
        pytest.skip("Audio models not installed")
    r = client.post("/api/v1/transcribe", files={"file": ("empty.mp3", b"not an mp3")})
    assert json.loads(r.text.splitlines()[-1])["stage"] == "error"


def test_recording(client):
    path = Path(os.environ.get("TEST_AUDIO", "data/双人会议_合成示例.mp3"))
    if not path.exists() or not audio.ready():
        pytest.skip("Synthetic audio fixture unavailable")
    data = result(client.post("/api/v1/transcribe", files={"file": ("sample.mp3", path.read_bytes())}))
    assert len(data["rows"]) >= 3 and data["seconds"] > 10
    assert len({r["speaker"] for r in data["rows"]}) == 2
    assert "方案" in data["rows"][0]["text"]
    r = client.get("/api/v1/audio/" + data["audio"], headers={"Range": "bytes=0-1023"})
    assert r.status_code == 206 and len(r.content) == 1024
    text = "\n".join(f"[{t['timestamp']}] {t['speaker']}：{t['text']}" for t in data["rows"])
    mid = result(
        client.post("/api/v1/meetings", json={"title": "音频测试", "audio": data["audio"], "text": text})
    )["id"]
    m = client.get("/api/v1/meetings/" + mid).json()
    assert m["audio"] == data["audio"] and any("客户" in a["title"] for a in m["actions"])
    assert all(not a["owner"] for a in m["actions"])


API = "/api/v1/"
PLAN = dict(title="周会", date="2026-12-17", start_time="09:00", end_time="10:30", attendees="李华、张晓")
REPORT = dict(**PLAN, text="[00:05] 李华：我明天提交报告。\n[00:10] 张晓：我明天联系客户。")


def test_plan_pin_and_complete(client):
    mid = client.post(API + "schedules", json=PLAN).json()["id"]
    url = API + "meetings/" + mid
    m = client.get(url).json()
    assert m["planned"] and not m["rows"] and m["start_time"] == "09:00"
    client.post(API + "schedules", json={**PLAN, "title": "早会"})
    assert client.patch(url + "/pin", json={"pinned": True, "version": 1}).is_success
    assert client.get(API + "meetings").json()[0]["id"] == mid
    assert client.patch(url, json={**PLAN, "version": 1}).status_code == 409
    assert client.patch(url, json={**PLAN, "start_time": "09:30", "version": 2}).is_success
    data = {**REPORT, "schedule_id": mid, "schedule_version": 3, "start_time": "09:30"}
    assert result(client.post(API + "meetings", json=data))["id"] == mid
    m = client.get(url).json()
    assert m["pinned"] and not m["planned"] and len(m["actions"]) == 2
    assert len(client.get(API + "meetings").json()) == 2
    assert "09:30–10:30" in client.get(url + "/export.md").text
    assert "error" in client.post(API + "meetings", json=data).text
    assert client.patch(url + "/pin", json={"pinned": False, "version": 4}).is_success
    assert not client.get(url).json()["pinned"]


@pytest.mark.parametrize(
    "patch",
    [
        {"start_time": ""},
        {"date": ""},
        {"date": "2026-02-30"},
        {"end_time": "08:55"},
        {"end_time": "09:00"},
        {"start_time": "25:20"},
    ],
)
def test_bad_slots(client, patch):
    assert client.post(API + "schedules", json={**PLAN, **patch}).status_code == 422


def test_rebase_deadlines(client):
    mid = result(client.post(API + "meetings", json=REPORT))["id"]
    url = API + "meetings/" + mid
    task = client.get(url).json()["actions"][0]
    assert client.patch(
        API + "action-items/" + task["id"], json={"version": 1, "confirm": True, "due": "2026-12-24"}
    ).is_success
    data = client.patch(url, json={**PLAN, "version": 1, "date": "2026-12-18"}).json()
    assert data["adjusted"] == 1
    assert [a["due"] for a in client.get(url).json()["actions"]] == ["2026-12-24", "2026-12-19"]


def test_delete_restore_reimport(client):
    mid = result(client.post(API + "meetings", json=REPORT))["id"]
    url = API + "meetings/" + mid
    bin_url = API + "trash/" + mid
    task = client.get(url).json()["actions"][0]
    assert client.delete(bin_url + "?version=1").status_code == 404
    assert client.delete(url + "?version=1").is_success
    assert client.get(url).status_code == 404 and client.get(url + "/export.md").status_code == 404
    assert not client.get(API + "tasks").json()
    assert (
        client.patch(API + "action-items/" + task["id"], json={"status": "done", "version": 1}).status_code
        == 404
    )
    assert client.get(API + "trash").json()[0]["id"] == mid
    second = result(client.post(API + "meetings", json=REPORT))["id"]
    assert second != mid
    assert client.post(bin_url + "/restore?version=2").is_success
    assert client.get(url).json()["actions"][0]["id"] == task["id"]
    assert client.delete(url + "?version=1").status_code == 409
    assert client.delete(url + "?version=3").is_success
    assert client.delete(bin_url + "?version=4").is_success
    assert not client.get(API + "trash").json()
    assert client.get(API + "meetings/" + second).is_success


def test_shared_audio_survives_purge(client):
    key = "3" * 32
    audio.AUDIO.mkdir()
    file = audio.audio_path(key)
    file.write_bytes(b"fixture")
    ids = [
        result(client.post(API + "meetings", json={**REPORT, "audio": key, "fresh": True}))["id"]
        for _ in range(2)
    ]
    for i, mid in enumerate(ids):
        m = client.get(API + "meetings/" + mid).json()
        a = m["actions"][0]
        assert client.patch(
            API + "action-items/" + a["id"], json={"version": 1, "title": "已核对"}
        ).is_success
        assert client.delete(API + "meetings/" + mid + "?version=1").is_success
        assert client.delete(API + "trash/" + mid + "?version=2").is_success
        assert file.exists() == (i == 0)


def test_upgrade_and_empty_restart(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as c:
        c.execute(
            "CREATE TABLE meetings (id TEXT PRIMARY KEY, digest TEXT UNIQUE, created TEXT, title TEXT, date TEXT, attendees TEXT, kind TEXT, text TEXT, audio TEXT, engine TEXT, topics JSON, summary TEXT)"
        )
        c.execute("INSERT INTO meetings (id, title, text, topics) VALUES ('old','已有会议','测试','[]')")
    db = Database(path)
    db.seed()
    m = db.meetings()[0]
    assert m["title"] == "已有会议" and not m["pinned"] and m["version"] == 1 and m["start_time"] == ""
    db.remove("old", 1)
    db.remove("old", 2, permanent=True)
    db = Database(path)
    db.seed()
    assert not db.meetings()


def test_meeting_chat_scopes_context_and_validates_citations(client, monkeypatch, sample_workbook):
    from types import SimpleNamespace

    import langchain_openai

    from backend import main

    main.db.seed()
    meetings = client.get("/api/v1/meetings").json()
    first, second = meetings[:2]
    url = f"/api/v1/meetings/{first['id']}/chat"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert client.post(url, json={"question": "有什么结论？"}).status_code == 503
    assert client.post("/api/v1/meetings/missing/chat", json={"question": "问题"}).status_code == 404
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    source = first["rows"][0]["id"]

    class Model:
        def __init__(self, **kwargs):
            pass

        def bind(self, **kwargs):
            return self

        def invoke(self, messages):
            payload = json.loads(messages[-1][1])
            assert payload["meeting"]["title"] == first["title"]
            assert second["title"] not in messages[-1][1]
            assert payload["history"][0]["text"] == "上一个问题"
            return SimpleNamespace(content=json.dumps({"answer": "可核对的回答", "sources": [source, "invalid", source]}))

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", Model)
    result = client.post(url, json={"question": "继续说明", "history": [{"role": "user", "text": "上一个问题"}]})
    assert result.status_code == 200
    assert result.json() == {"answer": "可核对的回答", "sources": [source]}


def test_hosted_access_protects_api_and_blocks_cross_origin_writes():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.access import HostedAccess

    app = FastAPI()

    @app.api_route("/api/data", methods=["GET", "POST"])
    def data():
        return {"ok": True}

    with TestClient(HostedAccess(app, "tester", "example", "https://hub.example")) as client:
        denied = client.get("/api/data")
        assert denied.status_code == 401
        assert denied.headers["WWW-Authenticate"].startswith("Basic ")
        auth = ("tester", "example")
        allowed = client.get("/api/data", auth=auth)
        assert allowed.status_code == 200
        assert allowed.headers["Cache-Control"] == "private, no-store"
        assert client.post("/api/data", auth=auth, headers={"Origin": "https://other.example"}).status_code == 403
        assert client.post("/api/data", auth=auth, headers={"Origin": "https://hub.example"}).status_code == 200


def test_text_only_mode_keeps_text_import_and_disables_transcription(client, monkeypatch):
    from backend import main

    monkeypatch.setattr(main, "TEXT_ONLY", True)
    health = client.get("/api/v1/health").json()
    assert health["text_only"] is True
    assert health["audio"] is False
    uploaded = client.post("/api/v1/import", files={"file": ("meeting.txt", "项目结论已确认。".encode())})
    assert uploaded.status_code == 200
    assert uploaded.json()[0]["rows"][0]["text"] == "项目结论已确认。"
    assert client.post("/api/v1/transcribe", files={"file": ("sample.wav", b"test")}).status_code == 404

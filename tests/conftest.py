import pytest
from fastapi.testclient import TestClient

from backend import audio
from backend.storage import Database


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HUB_DB", str(tmp_path / "default.db"))
    monkeypatch.setenv("HUB_SEED", "0")
    from backend import main

    monkeypatch.setattr(main, "db", Database(tmp_path / "test.db"))
    monkeypatch.setattr(audio, "AUDIO", tmp_path / "audio")
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def sample_workbook(tmp_path, monkeypatch):
    """Keep workbook tests runnable without installing any data in the app."""
    from openpyxl import Workbook

    from backend import main, storage

    if storage.SAMPLE.is_file():
        return storage.SAMPLE

    cases = [
        (
            "发布讨论",
            [
                ("组长", "决定采用第二套方案。"),
                ("小罗", "我周五提交测试报告。"),
                ("小陈", "我周四提交核对清单。"),
                ("组长", "报价再讨论。"),
            ],
        ),
        (
            "图书市集",
            [
                ("会务", "决定周末举办签售。"),
                ("会务", "沈安，你周三提交展位图。"),
                ("沈安", "好的。"),
                ("沈安", "不对，改到周四。"),
                ("会务", "场地已经确定。"),
                ("沈安", "明白。"),
            ],
        ),
        (
            "物料协调",
            [
                ("小唐", "我周三提交活动海报。"),
                ("会务", "活动取消了，海报不用做了。"),
                ("许宁", "我来整理采购清单，尽快提交。"),
                ("会务", "今天先到这里。"),
            ],
        ),
    ]
    workbook = Workbook()
    meta = workbook.active
    meta.title = "会议列表"
    meta.append(["会议编号", "会议名称", "会议日期", "参会人"])
    rows = workbook.create_sheet("转写文本")
    rows.append(["会议编号", "序号", "时间戳", "发言人", "内容"])
    for n, (title, turns) in enumerate(cases, 1):
        mid = f"EX{n:02}"
        people = "、".join(dict.fromkeys(speaker for speaker, _ in turns))
        meta.append([mid, title, "2026-12-07", people])
        for i, (speaker, text) in enumerate(turns, 1):
            rows.append([mid, i, f"00:{i * 4:02}", speaker, text])
    path = tmp_path / "test-meetings.xlsx"
    workbook.save(path)
    workbook.close()
    monkeypatch.setattr(storage, "SAMPLE", path)
    monkeypatch.setattr(main, "SAMPLE", path)
    return path

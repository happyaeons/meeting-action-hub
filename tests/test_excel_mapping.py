"""Exercise the optional column picker without real meetings."""

import json
from io import BytesIO

from openpyxl import Workbook

API = "/api/v1/import"
COLUMNS = dict(sheet="讨论", header=2, body=3, time=2, speaker=1, group=4)


def workbook():
    book = Workbook()
    book.active.title = "说明"
    book.active.append(["说明页"])
    data = book.create_sheet("讨论")
    data.append(["演示数据"])
    data.append(["昵称", "时刻", "记录", "分场", "空列"])
    data.append(["小晴", "00:01", "今天讨论展台。", "展台准备"])
    data.append(["小青", "00:10", "我来整理清单。", "物料核对"])
    data.append(["小晴", "00:15", "我周五交图纸。", "展台准备"])
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def test_read_custom_columns_and_keep_sheet_row_numbers(client):
    file = {"file": ("book.xlsx", workbook())}
    assert client.post(API, files=file).status_code == 400
    first = client.post(API + "/columns", files=file).json()
    assert first["sheets"] == ["说明", "讨论"]
    response = client.post(API + "/columns", files=file, data={"sheet": "讨论", "header": "2"})
    assert response.json()["columns"][:4] == ["A · 昵称", "B · 时刻", "C · 记录", "D · 分场"]
    response = client.post(API, files=file, data={"mapping": json.dumps(COLUMNS)})
    assert response.is_success
    one, two = response.json()
    assert (one["title"], two["title"]) == ("展台准备", "物料核对")
    assert [r["source_row"] for r in one["rows"]] == [3, 5]
    assert [r["source_sheet"] for r in one["rows"]] == ["讨论", "讨论"]
    assert (two["rows"][0]["speaker"], two["rows"][0]["timestamp_ms"]) == ("小青", 10000)
    assert client.get("/api/v1/meetings").json() == []


def test_mapping_checks_bad_columns_headers_and_empty_groups(client):
    file = {"file": ("book.xlsx", workbook())}
    for field, value, status in (
        ("body", 1, 422),
        ("time", 65, 422),
        ("header", 501, 422),
        ("sheet", "missing", 400),
        ("group", 5, 400),
        ("speaker", 45, 400),
    ):
        mapping = {**COLUMNS, field: value}
        assert client.post(API, files=file, data={"mapping": json.dumps(mapping)}).status_code == status
    assert client.post(API + "/columns", files=file, data={"header": "0"}).status_code == 422
    assert client.post(API + "/columns", files={"file": ("bad.xlsx", b"not a zip")}).status_code == 400
    result = client.post(API, files=file, data={"mapping": json.dumps(dict(sheet="讨论", header=2, body=3))})
    assert len(result.json()) == 1 and len(result.json()[0]["rows"]) == 3

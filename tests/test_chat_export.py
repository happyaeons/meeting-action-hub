"""Check the merged chat and task export using synthetic data only."""

import csv
import io
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx

from backend import main
from backend.export import actions_csv

MEET = "/api/v1/meetings"


def test_task_csv_and_formula_escaping(client, sample_workbook):
    main.db.seed()
    m = next(m for m in client.get(MEET).json() if m["actions"])
    response = client.get(f"{MEET}/{m['id']}/export.csv")
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith(".csv")
    assert response.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [r["事项"] for r in rows] == [a["title"] for a in m["actions"]]
    assert "请求 ID" not in rows[0]
    assert client.get(MEET + "/missing/export.csv").status_code == 404
    m["actions"] = [{**m["actions"][0], "title": " =1+2", "owner": "@bad", "note": 'a,"b"\nc'}]
    m["excluded"] = [m["actions"][0]]
    (row,) = list(csv.DictReader(io.StringIO(actions_csv(m).decode("utf-8-sig"))))
    assert (row["事项"], row["负责人"], row["说明"]) == ("' =1+2", "'@bad", 'a,"b"\nc')


def test_chat_uses_selected_model_separately_from_saved_meeting(client, monkeypatch, sample_workbook):
    import langchain_openai

    main.db.seed()
    m = client.get(MEET).json()[0]
    url = f"{MEET}/{m['id']}/chat"
    key = uuid4().hex
    monkeypatch.setenv("OPENAI_API_KEY", key)
    monkeypatch.setenv("LLM_MODEL", "model-one")
    monkeypatch.setenv("LLM_MODELS", "model-two")
    monkeypatch.delenv("OPENAI_PROXY", raising=False)
    reply = {"answer": "参见原文", "sources": [m["rows"][0]["id"]]}

    class Model:
        def __init__(self, **kwargs):
            assert kwargs["model"] == "model-two"
            self.record = kwargs["http_client"].event_hooks["response"][0]

        def bind(self, **kwargs):
            return self

        def invoke(self, messages):
            self.record(
                httpx.Response(
                    200,
                    headers={"x-request-id": "req_chat", "x-private": key},
                    json={"model": "actual-two", "usage": {"prompt_tokens": 8, "completion_tokens": 4}},
                )
            )
            return SimpleNamespace(content=json.dumps(reply))

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", Model)
    payload = {"model_id": "model-two", "question": "有哪些结论？"}
    assert client.post(url, json={**payload, "model_id": "other"}).status_code == 400
    answer = client.post(url, json=payload)
    assert answer.is_success and key not in answer.text
    usage = answer.json()["model_usage"]
    (call,) = usage["calls"]
    assert usage["requested_model"] == "model-two"
    assert (call["model"], call["total_tokens"], call["request_id"]) == ("actual-two", 12, "req_chat")
    assert client.get(f"{MEET}/{m['id']}").json() == m
    reply["answer"] = key
    blocked = client.post(url, json=payload)
    assert blocked.status_code == 502 and key not in blocked.text

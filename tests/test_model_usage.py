"""Offline checks of model selection, the real agent graph, and storage boundaries."""

import itertools
import json
import uuid

import httpx
import pytest

from backend import agents
from backend.schema import Extraction, Source
from backend.storage import Database, meeting
from backend.usage import CallRecorder

API = "/api/v1"
MEET = API + "/meetings"
SOURCE = {"title": "方案评审", "text": "小李：决定采用第二套方案。", "engine": "deepagents"}
DRAFT = {
    "summary": "采用第二套方案。",
    "topics": [{"title": "方案", "summary": "采用第二套方案。", "evidence": ["U001"]}],
    "decisions": [],
    "actions": [],
}


@pytest.fixture
def configured(monkeypatch):
    key = uuid.uuid4().hex
    monkeypatch.setenv("OPENAI_API_KEY", key)
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-5.4-mini")
    monkeypatch.setenv("LLM_MODELS", "gpt-5.4-nano, gpt-5.4-mini, " + key + ", sk-test, https://other")
    monkeypatch.delenv("OPENAI_PROXY", raising=False)
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    return key


def last_event(client, **kwargs):
    response = client.post(MEET, json={**SOURCE, **kwargs})
    assert response.is_success
    return json.loads(response.text.splitlines()[-1])


def test_allowlisted_models_and_client_cannot_supply_usage(client, configured, monkeypatch):
    health = client.get(API + "/health")
    assert health.json()["models"] == ["gpt-5.4-mini", "gpt-5.4-nano"]
    assert configured not in health.text and "127.0.0.1" not in health.text
    assert last_event(client, model_id="unknown")["stage"] == "error"
    assert client.post(MEET, json={**SOURCE, "model_usage": {"calls": []}}).status_code == 422
    assert client.post(MEET, json={**SOURCE, "engine": "local", "model_id": "unknown"}).status_code == 422
    monkeypatch.delenv("LLM_MODELS")
    assert client.get(API + "/health").json()["models"] == ["gpt-5.4-mini"]
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1/")
    assert "gpt-5.4" in client.get(API + "/health").json()["models"]
    monkeypatch.delenv("OPENAI_API_KEY")
    assert client.get(API + "/health").json()["models"] == []
    assert last_event(client)["stage"] == "error"


def test_record_only_approved_fields_and_distinguish_missing_from_zero(configured):
    recorder = CallRecorder()
    recorder.record(httpx.Response(307))
    recorder.record(httpx.Response(429, headers={"x-request-id": "req_retry"}, text=configured))
    recorder.record(
        httpx.Response(
            200,
            json={
                "id": "chatcmpl_not_a_request_id",
                "model": configured,
                "usage": {"input_tokens": 0, "output_tokens": 12},
            },
            headers={"x-request-id": "req_" + configured, "Authorization": configured},
        )
    )
    recorder.record(
        httpx.Response(
            200,
            json={"id": "resp_not_a_request_id", "usage": {"prompt_tokens": -3, "completion_tokens": True}},
        )
    )
    assert len(recorder.calls) == 3
    retry, zero, missing = recorder.calls
    assert retry["request_id"] == "req_retry" and retry["status"] == 429
    assert zero == dict(
        model=None, request_id=None, input_tokens=0, output_tokens=12, total_tokens=12, status=200
    )
    assert all(v is None for k, v in missing.items() if k != "status")
    assert configured not in json.dumps(recorder.calls)


def test_agent_workers_and_revisions_keep_distinct_request_ids(client, configured, monkeypatch):
    """Replace only the SDK network transport, including for parallel subagents."""
    import openai

    if issubclass(openai.DefaultHttpxClient, httpx.Client):
        transport = httpx
    else:
        import httpx2 as transport

    indices = itertools.count(1)
    sent = []

    def tool(name, suffix, args):
        return {
            "id": "call_" + suffix,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)},
        }

    def respond(request):
        n = next(indices)
        body = json.loads(request.read())
        sent.append(body["model"])
        assert n <= 10 and request.url.host == "127.0.0.1"
        tools = [t["function"]["name"] for t in body["tools"]]
        reply = {"role": "assistant", "content": None}
        if "task" in tools and not any(m["role"] == "tool" for m in body["messages"]):
            reply["tool_calls"] = [
                tool("task", role, {"subagent_type": role, "description": "分析会议"})
                for role in agents.ROLES
            ]
        elif "Extraction" in tools:
            reply["tool_calls"] = [tool("Extraction", "finish", DRAFT)]
        elif "response_format" in body:
            reply["content"] = json.dumps(DRAFT)
        else:
            reply["content"] = "采用第二套方案，证据 U001。"
        finish = "tool_calls" if "tool_calls" in reply else "stop"
        return transport.Response(
            200,
            headers={"x-request-id": f"req_{n}", "x-private": configured},
            json={
                "id": f"chatcmpl_{n}",
                "object": "chat.completion",
                "created": 1000,
                "model": body["model"] + "-snapshot",
                "choices": [dict(index=0, message=reply, finish_reason=finish)],
                "usage": dict(prompt_tokens=11, completion_tokens=5, total_tokens=16),
            },
        )

    class OfflineClient(openai.DefaultHttpxClient):
        def __init__(self, **kwargs):
            super().__init__(transport=transport.MockTransport(respond), **kwargs)

    monkeypatch.setattr(openai, "DefaultHttpxClient", OfflineClient)
    response = client.post(MEET, json=SOURCE)
    events = [json.loads(line) for line in response.text.splitlines()]
    workers = [event["workers"] for event in events if "workers" in event]
    assert workers and workers[-1] == {role: "done" for role in agents.ROLES}
    assert any("running" in step.values() for step in workers)
    assert all(set(step) <= set(agents.ROLES) for step in workers)
    first = events[-1]["result"]
    first_url = MEET + "/" + first["id"]
    original = client.get(first_url).json()
    info = original["model_usage"]
    assert info["requested_model"] == "gpt-5.4-mini"
    assert all(isinstance(call["elapsed_ms"], int) and call["elapsed_ms"] >= 0 for call in info["calls"])
    assert {c["request_id"] for c in info["calls"]} == {f"req_{i}" for i in range(1, 6)}
    assert all(c["model"] == "gpt-5.4-mini-snapshot" for c in info["calls"])
    assert sum(c["total_tokens"] for c in info["calls"]) == 80
    assert last_event(client, model_id="gpt-5.4-mini")["result"] == dict(id=first["id"], existing=True)
    second = last_event(
        client, revision_of=first["id"], revision_version=original["version"], model_id="gpt-5.4-nano"
    )["result"]
    assert sent == ["gpt-5.4-mini"] * 5 + ["gpt-5.4-nano"] * 5
    active = client.get(MEET)
    assert configured not in active.text and "chatcmpl_" not in active.text
    new = active.json()[0]
    assert new["id"] == second["id"] and len(new["versions"]) == 2
    assert {c["request_id"] for c in new["model_usage"]["calls"]} == {f"req_{i}" for i in range(6, 11)}
    assert client.get(first_url).json()["model_usage"] == info
    assert "req_1" not in client.get(first_url + "/export.md").text


def test_changed_model_does_not_reuse_results(client, configured, monkeypatch):
    from backend import storage

    monkeypatch.setattr(storage, "analyze_model", lambda *_: Extraction.model_validate(DRAFT))
    a = last_event(client)["result"]
    b = last_event(client, model_id="gpt-5.4-nano")["result"]
    assert a["id"] != b["id"]
    assert last_event(client, model_id="gpt-5.4-nano")["result"]["existing"]
    local = last_event(client, engine="local")["result"]
    assert client.get(MEET + "/" + local["id"]).json()["model_usage"] is None


def test_no_api_error_body_reaches_ui(client, configured, monkeypatch):
    def fail(*args):
        raise ValueError("Authorization: Bearer " + configured)

    monkeypatch.setattr(agents, "build_agent", fail)
    event = last_event(client)
    assert event["stage"] == "error" and configured not in event["message"]
    assert not client.get(MEET).json()


def test_migrate_without_inventing_historical_usage(tmp_path, configured):
    path = tmp_path / "old.sqlite"
    db = Database(path)
    mid = db.create(Source(**{**SOURCE, "engine": "local"}))["id"]
    with db.engine.begin() as conn:
        conn.execute(meeting.update().values(engine="deepagents"))
        conn.exec_driver_sql("ALTER TABLE meetings DROP COLUMN model_usage")
    db.engine.dispose()
    upgraded = Database(path)
    original = upgraded.meetings(mid)[0]
    assert original["model_usage"] is None and original["engine"] == "deepagents"
    assert original["rows"][0]["id"] == "U001"
    upgraded.engine.dispose()

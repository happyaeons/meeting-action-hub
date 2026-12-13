"""Synthetic checks. No external services, real credentials or project records."""

import json
import uuid
from types import SimpleNamespace

import httpx
import pytest

from backend import providers
from backend.notes import analyze_local
from backend.transcripts import parse_text
from backend.validate import validated

API = "/api/v1"
MEET = API + "/meetings"
TEXT = "[00:01] 小李：决定采用第二套方案。\n[00:05] 小李：我周三交报价单，不对，周五交。"


def create(client, title, project="测试展览"):
    response = client.post(
        MEET, json={"text": TEXT, "date": "2026-12-14", "project": project, "title": title}
    )
    mid = json.loads(response.text.splitlines()[-1])["result"]["id"]
    return client.get(f"{MEET}/{mid}").json()


def update(client, item, **fields):
    kind = "action-items" if "owner" in item else "decisions"
    return client.patch(f"{API}/{kind}/{item['id']}", json={"version": item["version"], **fields})


def test_followup_links_are_explicit_scoped_reversible_and_auditable(client):
    m1, m2, other = create(client, "启动会"), create(client, "进度会"), create(client, "复盘", "另一项目")
    for kind in ("decisions", "actions"):
        a, b, c = (m[kind][0] for m in (m1, m2, other))
        assert not b.get("related_id")
        assert update(client, b, related_id=c["id"]).status_code == 400
        assert update(client, b, related_id=b["id"]).status_code == 400
        linked = update(client, b, related_id=a["id"]).json()
        assert linked["related_id"] == a["id"]
        assert update(client, a, related_id=b["id"]).status_code == 400
        assert update(client, b, related_id="").status_code == 409
        log = client.get(f"{API}/items/{b['id']}/history").json()
        assert log[0]["changes"]["related_id"] == [None, a["id"]]
        assert update(client, linked, related_id="").json()["related_id"] == ""
    assert update(client, m1["actions"][0], related_id=m2["decisions"][0]["id"]).status_code == 400


def test_actionable_decisions_and_excluded_tasks(client):
    m, n = create(client, "日程一"), create(client, "日程二")
    d, t = m["decisions"][0], m["actions"][0]
    url = f"{MEET}/{m['id']}/export.md"
    assert "待确认行动安排" in client.get(url).text
    assert update(client, d, action_id=n["actions"][0]["id"]).status_code == 400
    d = update(client, d, action_id=t["id"]).json()
    assert d["action_id"] == t["id"]
    doc = client.get(url).text
    assert "待确认行动安排" not in doc and t["title"] in doc and "周三 → 周五" in doc
    assert update(client, t, excluded=True).is_success
    assert "待确认行动安排" in client.get(url).text
    assert update(client, d, action_id=t["id"]).status_code == 400
    d = update(client, d, action_id="none").json()
    assert "无需后续行动" in client.get(url).text
    assert update(client, d, status="proposed").json()["action_id"] == ""


def test_correction_does_not_create_a_second_task_or_decision():
    def analyze(text):
        rows = parse_text(text)
        return validated(analyze_local(rows), rows, "2026-12-14")

    for line in [
        "小李：我负责写展台方案，周三交，不对，改到周五交。",
        "小李：我负责整理报名表，周三前提交。\n小李：不对，改到周五。",
    ]:
        result = analyze(line)
        (task,) = result["actions"]
        assert task["corrected_from"].startswith("周三") and task["due"] == "2026-12-18"
        assert not result["decisions"]
    two = analyze("小李：我周三前提交报名表，周五前发送展位图。")["actions"]
    assert len(two) == 2 and not any(t.get("corrected_from") for t in two)


def test_provider_choices_and_no_secret_in_routes(client, monkeypatch):
    secret = uuid.uuid4().hex
    for k in providers.KEYS:
        monkeypatch.setenv(k, secret)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("LLM_MODEL", "example-model")
    monkeypatch.setenv("DEEPSEEK_MODELS", "mock-ds,example-model," + secret)
    monkeypatch.setenv("MINIMAX_MODELS", "mock-mm")
    monkeypatch.setenv("LOCAL_LLM_MODELS", "local-1")
    response = client.get(API + "/health")
    assert secret not in response.text and "127.0.0.1" not in response.text
    assert "https:" not in response.text
    assert secret not in repr(providers.profiles())
    labels = response.json()["profiles"]
    assert {p["provider"] for p in labels.values()} == {"OpenAI", "DeepSeek", "MiniMax", "本机模型"}
    assert labels["deepseek:example-model"]["model"] == "example-model"
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://example.invalid/v1")
    assert "local-1" not in providers.profiles()
    assert client.post(API + "/models/check", json={"model_id": "unlisted"}).status_code == 400
    seen = []

    def get(self, url, **kwargs):
        seen.append(url)
        assert kwargs["headers"]["Authorization"] == "Bearer " + secret
        return httpx.Response(200, json={"data": [{"id": "mock-ds"}]}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "get", get)
    check = client.post(API + "/models/check", json={"model_id": "mock-ds", "url": "https://example.invalid"})
    assert check.json()["listed"] and secret not in check.text and seen == [providers.DEEPSEEK + "/models"]


@pytest.mark.parametrize(
    ("code", "reason"), [(401, "认证失败"), (403, "权限"), (402, "余额"), (429, "限流"), (503, "暂时不可用")]
)
def test_diagnostic_never_returns_upstream_text(code, reason):
    exc = SimpleNamespace(status_code=code, message=uuid.uuid4().hex)
    message = providers.diagnostic(exc, "其他错误")
    assert reason in message and exc.message not in message

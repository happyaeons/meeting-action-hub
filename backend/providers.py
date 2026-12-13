"""Server-owned model routes. Only an allowlisted option name crosses the network."""

import os
import re
from dataclasses import dataclass, field
from time import monotonic
from urllib.parse import urlsplit

import httpx

OPENAI_MODELS = ("gpt-5.4-mini", "gpt-5.4", "gpt-5.4-nano")
OPENAI = "https://api.openai.com/v1"
DEEPSEEK = "https://api.deepseek.com"
MINIMAX = "https://api.minimax.cn/v1"
KEYS = ("OPENAI_API_KEY", "DEEPSEEK_API_KEY", "MINIMAX_API_KEY", "LOCAL_LLM_API_KEY")


def contains_key(text):
    return any(value in text for name in KEYS if (value := os.getenv(name)))


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127}", value):
        return None
    if contains_key(value) or "://" in value or re.search(r"(?i)(?:^|[./_:-])(sk-|bearer|gh[pousr]_)", value):
        return None
    return value


@dataclass(frozen=True)
class Profile:
    provider: str
    model: str
    url: str = field(repr=False)
    key: str = field(repr=False)
    local: bool = False


def valid_base(url):
    try:
        p = urlsplit(url)
        return (
            bool(p.hostname)
            and p.port != 0
            and not (p.username or p.password or p.query or p.fragment)
            and not re.search(r"[\s\\@]", url)
            and (p.scheme == "https" or (p.scheme == "http" and p.hostname == "127.0.0.1"))
        )
    except ValueError:
        return False


def profiles():
    result = {}

    def add(label, url, key, models, local=False):
        if not key or not valid_base(url) or not re.fullmatch(r"[!-~]+", key):
            return
        for raw in models:
            model = safe_id(raw.strip())
            if not model:
                continue
            option = model
            if model in result and result[model].provider != label:
                option = (
                    {"DeepSeek": "deepseek", "MiniMax": "minimax", "本机模型": "local"}.get(label, "alt")
                    + ":"
                    + model
                )
            if safe_id(option):
                result.setdefault(option, Profile(label, model, url, key, local))

    default = safe_id(os.getenv("LLM_MODEL"))
    url = (os.getenv("OPENAI_BASE_URL") or OPENAI).rstrip("/")
    if default and valid_base(url):
        local = urlsplit(url).hostname == "127.0.0.1"
        label = {
            OPENAI: "OpenAI",
            DEEPSEEK: "DeepSeek",
            DEEPSEEK + "/v1": "DeepSeek",
            MINIMAX: "MiniMax",
        }.get(url, "本机模型" if local else "兼容服务")
        extra = os.getenv("LLM_MODELS", "").strip()
        names = extra.split(",") if extra else (OPENAI_MODELS if url == OPENAI else ())
        add(label, url, os.getenv("OPENAI_API_KEY"), [default, *names], local)
    add(
        "DeepSeek",
        DEEPSEEK,
        os.getenv("DEEPSEEK_API_KEY"),
        os.getenv("DEEPSEEK_MODELS", "deepseek-flash").split(","),
    )
    add(
        "MiniMax", MINIMAX, os.getenv("MINIMAX_API_KEY"), os.getenv("MINIMAX_MODELS", "MiniMax-M4").split(",")
    )
    local_url = os.getenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
    if valid_base(local_url) and urlsplit(local_url).hostname == "127.0.0.1":
        add(
            "本机模型",
            local_url,
            os.getenv("LOCAL_LLM_API_KEY") or "local-only-placeholder",
            os.getenv("LOCAL_LLM_MODELS", "").split(","),
            True,
        )
    return result


def profile_for(option):
    route = profiles().get(option)
    if not route:
        raise ValueError("模型未配置或已变更，请刷新后选择")
    return route


def describe_profiles():
    return {
        option: dict(provider=p.provider, model=p.model, local=p.local) for option, p in profiles().items()
    }


def diagnostic(exc, fallback):
    """Never pass an upstream message, header or full URL to users or logs."""
    import openai

    if isinstance(exc, (httpx.TimeoutException, openai.APITimeoutError, TimeoutError)):
        return "模型请求超时，请稍后重试或缩短转写"
    if isinstance(exc, (httpx.RequestError, openai.APIConnectionError)):
        return "无法连接模型服务，请检查服务地址或网络"
    code = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if code in (401, 403):
        return "认证失败，请检查所选服务商的密钥和模型权限"
    if code == 402:
        return "模型服务余额不足，请核对可用额度"
    if code == 429:
        return "请求限流或额度不足，请稍后重试并检查额度"
    if isinstance(code, int) and code >= 500:
        return "模型服务暂时不可用，请稍后重试"
    if code in (400, 404, 422):
        return "请检查模型名称、接口地址、输入长度及工具调用支持"
    return fallback


def check_connection(option):
    """Only a user-initiated models list request. Never include meeting content."""
    profile = profile_for(option)
    started = monotonic()
    headers = {} if profile.key == "local-only-placeholder" else {"Authorization": "Bearer " + profile.key}
    try:
        with httpx.Client(
            timeout=6,
            follow_redirects=False,
            trust_env=not profile.local,
            proxy=None if profile.local else os.getenv("OPENAI_PROXY") or None,
        ) as client:
            response = client.get(profile.url + "/models", headers=headers)
            if response.status_code in (404, 405):
                return dict(ok=False, message="该服务未提供模型列表，无法通过此方式验证")
            response.raise_for_status()
            models = response.json().get("data")
            if not isinstance(models, list):
                raise ValueError
            listed = any(isinstance(m, dict) and m.get("id") == profile.model for m in models)
            return dict(
                ok=True,
                listed=listed,
                elapsed_ms=round((monotonic() - started) * 1000),
                message="连接成功，模型在列表中" if listed else "连接成功，列表中未找到该模型，请核对权限",
            )
    except Exception as exc:
        return dict(ok=False, message=diagnostic(exc, "无法读取服务商模型列表，请核对配置"))

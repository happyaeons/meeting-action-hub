"""Only allowlisted response metadata crosses the API boundary."""

import os
import re
from threading import Lock

OPENAI_MODELS = ("gpt-5.4-mini", "gpt-5.4", "gpt-5.4-nano")


def safe_id(value):
    """Never store arbitrary header values, URLs, or a credential echoed by a provider."""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127}", value):
        return None
    key = os.getenv("OPENAI_API_KEY")
    sensitive = re.search(r"(?i)(?:^|[./_:-])(sk-|bearer|gh[pousr]_)", value)
    if (key and key in value) or "://" in value or sensitive:
        return None
    return value


def model_options():
    default = safe_id(os.getenv("LLM_MODEL"))
    if not default or not os.getenv("OPENAI_API_KEY"):
        return []
    base = os.getenv("OPENAI_BASE_URL", "").rstrip("/")
    extra = os.getenv("LLM_MODELS", "").strip()
    choices = OPENAI_MODELS if base in ("", "https://api.openai.com/v1") else ()
    if extra:
        choices = tuple(s.strip() for s in extra.split(","))
    return list(dict.fromkeys([default, *(v for v in choices if safe_id(v))]))


def resolve_model(model_id):
    options = model_options()
    if model_id and model_id not in options:
        raise ValueError("该模型不在本机可选范围内，请刷新后重新选择")
    return model_id or (options[0] if options else "")


def token_count(n):
    return n if type(n) is int and 0 <= n < 2**53 else None


class CallRecorder:
    """One recorder per analysis, shared by its parallel workers and API retries."""

    def __init__(self):
        self.calls = []
        self._lock = Lock()

    def record(self, response):
        # ChatOpenAI runs synchronously without streaming. read() buffers the response
        # for the SDK as well. Ignore redirects and never persist a request/response body.
        if response.is_redirect:
            return
        body = {}
        if response.is_success:
            response.read()
            try:
                data = response.json()
                if isinstance(data, dict):
                    body = data
            except ValueError:
                pass
        usage = body.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        inputs = token_count(usage.get("input_tokens", usage.get("prompt_tokens")))
        outputs = token_count(usage.get("output_tokens", usage.get("completion_tokens")))
        total = token_count(usage.get("total_tokens"))
        if total is None and inputs is not None and outputs is not None:
            total = inputs + outputs
        call = {
            "model": safe_id(body.get("model")),
            "request_id": safe_id(response.headers.get("x-request-id")),
            "input_tokens": inputs,
            "output_tokens": outputs,
            "total_tokens": total,
            "status": response.status_code,
        }
        with self._lock:
            self.calls.append(call)

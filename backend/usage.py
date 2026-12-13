"""Only allowlisted response metadata crosses the API boundary."""

from threading import Lock
from time import monotonic

from .providers import profiles, safe_id


def model_options():
    return list(profiles())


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

    @staticmethod
    def start(request):
        request.extensions["hub_started_at"] = monotonic()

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
        try:
            started = response.request.extensions.get("hub_started_at")
        except RuntimeError, AttributeError:
            started = None
        if started is not None:
            call["elapsed_ms"] = round((monotonic() - started) * 1000)
        with self._lock:
            self.calls.append(call)

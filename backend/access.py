"""Optional access control for a single-user hosted instance."""

import base64
import binascii
import hmac

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse


class HostedAccess:
    def __init__(self, app, username: str, password: str, origin: str):
        if not username or not password or not origin.startswith("https://"):
            raise RuntimeError("Hosted mode requires credentials and an HTTPS public origin")
        self.app = app
        self.credentials = f"{username}:{password}".encode()
        self.origin = origin.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or (scope["path"] == "/healthz" and scope["method"] in {"GET", "HEAD"}):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        scheme, _, value = headers.get("authorization", "").partition(" ")
        try:
            supplied = base64.b64decode(value, validate=True) if scheme.lower() == "basic" else b""
        except (ValueError, binascii.Error):
            supplied = b""
        if not hmac.compare_digest(self.credentials, supplied):
            response = PlainTextResponse("Authentication required", status_code=401, headers={
                "WWW-Authenticate": 'Basic realm="Meeting Action Hub", charset="UTF-8"',
                "Cache-Control": "private, no-store",
            })
            await response(scope, receive, send)
            return
        if scope["method"] not in {"GET", "HEAD", "OPTIONS"} and headers.get("origin", self.origin) != self.origin:
            await PlainTextResponse("Origin not allowed", status_code=403)(scope, receive, send)
            return

        async def private_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = [
                    (key, value) for key, value in message.get("headers", [])
                    if key.lower() != b"cache-control"
                ] + [(b"cache-control", b"private, no-store")]
            await send(message)

        await self.app(scope, receive, private_send)

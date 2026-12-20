"""Allow CORS for verified merchant custom domains."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services.custom_domain_cache import is_active_custom_origin

_ALLOW_HEADERS = "Authorization, Content-Type, X-Tenant-ID, Accept, Accept-Language"
_ALLOW_METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"


class CustomDomainCORSMiddleware:
    """Adds CORS headers when Origin is a registered custom storefront host."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        origin = headers.get("origin", "")
        if not origin or not is_active_custom_origin(origin):
            await self.app(scope, receive, send)
            return

        if scope.get("method") == "OPTIONS":
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"access-control-allow-origin", origin.encode("latin1")),
                        (b"access-control-allow-credentials", b"true"),
                        (b"access-control-allow-methods", _ALLOW_METHODS.encode("latin1")),
                        (b"access-control-allow-headers", _ALLOW_HEADERS.encode("latin1")),
                        (b"access-control-max-age", b"600"),
                        (b"vary", b"Origin"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                mutable = MutableHeaders(scope=message)
                mutable["Access-Control-Allow-Origin"] = origin
                mutable["Access-Control-Allow-Credentials"] = "true"
                mutable.append("Vary", "Origin")
            await send(message)

        await self.app(scope, receive, send_with_cors)

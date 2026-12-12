"""A small client for MCP servers that speak Streamable HTTP with a bearer token."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

PROTOCOL = "2025-03-26"
LIMIT = 1_000_000


class McpError(Exception):
    """A readable reason why the app could not be used."""


class NoRedirect(HTTPRedirectHandler):
    # Following a redirect could hand the token to another server.
    def redirect_request(self, *args, **kwargs):
        return None


def opener():
    return build_opener(NoRedirect)


def probe(url: str) -> str:
    """Without a token: 'available' if the app asks for one, 'disabled' if it says MCP is off."""
    request = Request(url, data=b'{"jsonrpc":"2.0","id":1,"method":"ping"}', method="POST",
                      headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    try:
        with opener().open(request, timeout=4):
            return "none"  # Open to everyone or not MCP at all; DKHub only connects with a token.
    except HTTPError as exc:
        body = exc.read(2000).decode("utf-8", "replace")
        is_json = "json" in (exc.headers.get("Content-Type") or "")
        if exc.code in {401, 403} and is_json:
            return "available"
        if exc.code == 404 and is_json and "mcp" in body.lower():
            return "disabled"
        return "none"
    except (URLError, OSError, ValueError):
        return "none"


class Client:
    def __init__(self, url: str, token: str):
        self.url, self.token, self.session, self.number = url, token, None, 0

    def send(self, method: str, params: dict | None = None, *, notification=False) -> dict:
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notification:
            self.number += 1
            message["id"] = self.number
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "Authorization": f"Bearer {self.token}", "MCP-Protocol-Version": PROTOCOL}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        request = Request(self.url, data=json.dumps(message).encode(), method="POST", headers=headers)
        try:
            with opener().open(request, timeout=20) as response:
                self.session = response.headers.get("Mcp-Session-Id") or self.session
                kind = response.headers.get("Content-Type") or ""
                raw = response.read(LIMIT + 1)
        except HTTPError as exc:
            reason = {401: "Der Token wurde abgelehnt.", 403: "Dem Token fehlt die Berechtigung (mcp:read).",
                      404: "MCP ist in der App nicht eingeschaltet.", 429: "Die App meldet zu viele Anfragen."}
            raise McpError(reason.get(exc.code, f"Die App antwortet mit Fehler {exc.code}.")) from exc
        except (URLError, OSError, ValueError) as exc:
            raise McpError("Die App ist nicht erreichbar.") from exc
        if notification:
            return {}
        if len(raw) > LIMIT:
            raise McpError("Die Antwort der App ist zu groß.")
        try:
            text = raw.decode("utf-8")
            if "text/event-stream" in kind:
                messages = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]
                reply = next(item for item in messages if item.get("id") == message["id"])
            else:
                reply = json.loads(text)
            if "error" in reply:
                raise McpError(f"Die App meldet: {str(reply['error'].get('message', 'Fehler'))[:200]}")
            return reply["result"]
        except (ValueError, KeyError, TypeError, StopIteration, AttributeError) as exc:
            raise McpError("Die App antwortet nicht wie ein MCP-Server.") from exc

    def connect(self) -> None:
        self.send("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                 "clientInfo": {"name": "dkhub", "version": "1"}})
        self.send("notifications/initialized", notification=True)

    def tools(self) -> list[dict]:
        found, cursor = [], None
        for _ in range(5):
            result = self.send("tools/list", {"cursor": cursor} if cursor else {})
            found += result.get("tools") or []
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return found[:60]

    def call(self, name: str, arguments: dict) -> str:
        result = self.send("tools/call", {"name": name, "arguments": arguments})
        text = "\n".join(part.get("text", "") for part in result.get("content") or [] if part.get("type") == "text")
        if not text and result.get("structuredContent") is not None:
            text = json.dumps(result["structuredContent"], ensure_ascii=False)
        return ("Fehler des Werkzeugs: " if result.get("isError") else "") + text

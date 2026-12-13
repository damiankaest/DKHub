"""Read-only access to services that have no MCP but describe their REST API with OpenAPI.

The service's own `/openapi.json` is the only source: every GET operation becomes a reading tool, exactly like an MCP
tool, so the chat treats both the same. Nothing here knows a service by name. Only GET is ever derived or sent; the
URL is always built from the service's own address and a path the service itself listed.
"""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request

import mcp_assistant
import mcp_client

SPEC_LIMIT = 5_000_000
ANSWER_LIMIT = 1_000_000
PARAM_TYPES = {"string", "integer", "number", "boolean"}
NAME = re.compile(r"[^A-Za-z0-9_]+")
OWN_PAGE = ("/self", "/me")


def fetch_spec(service: dict) -> dict | None:
    """The service's OpenAPI description if it publishes one without a token and asks for a token to use the API."""
    try:
        with mcp_client.opener().open(Request(mcp_assistant.service_address(service, "/openapi.json")), timeout=4) as response:
            spec = json.loads(response.read(SPEC_LIMIT))
    except (HTTPError, URLError, OSError, ValueError):
        return None
    except Exception:  # service_address refuses a stopped service with an HTTPException
        return None
    if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict) or not spec.get("openapi"):
        return None
    return spec if (spec.get("components") or {}).get("securitySchemes") else None


def auth_of(spec: dict) -> dict:
    """How this service wants the token: a named header if its OpenAPI says `apiKey` in a header, otherwise a bearer token."""
    for scheme in ((spec.get("components") or {}).get("securitySchemes") or {}).values():
        if isinstance(scheme, dict) and scheme.get("type") == "apiKey" and scheme.get("in") == "header" \
                and re.fullmatch(r"[A-Za-z0-9-]{1,60}", str(scheme.get("name") or "")):
            return {"header": scheme["name"], "prefix": ""}
    return {"header": "Authorization", "prefix": "Bearer "}


def _parameters(spec: dict, *groups) -> list[dict]:
    found = []
    for group in groups:
        for item in group or []:
            if isinstance(item, dict) and "$ref" in item:
                item = (spec.get("components", {}).get("parameters", {}) or {}).get(str(item["$ref"]).rsplit("/", 1)[-1], {})
            if isinstance(item, dict) and item.get("in") in ("path", "query") and item.get("name"):
                found.append(item)
    return found


def tools_from_openapi(spec: dict) -> list[dict]:
    """One reading tool per GET operation, in the same shape as MCP tool metadata, plus where to send the request."""
    tools, used = [], set()
    for path, item in spec["paths"].items():
        operation = item.get("get") if isinstance(item, dict) else None
        if not isinstance(operation, dict) or not path.startswith("/") or "//" in path:
            continue
        name = NAME.sub("_", str(operation.get("operationId") or "get" + path)).strip("_")[:60] or "get"
        while name in used:
            name = (name[:55] + "_" + str(len(used)))
        used.add(name)
        properties, required = {}, []
        for parameter in _parameters(spec, item.get("parameters"), operation.get("parameters")):
            kind = (parameter.get("schema") or {}).get("type")
            properties[str(parameter["name"])[:60]] = {"type": kind if kind in PARAM_TYPES else "string",
                                                         "description": str(parameter.get("description") or parameter["in"])[:160]}
            if parameter.get("required") or parameter["in"] == "path":
                required.append(str(parameter["name"])[:60])
        summary = str(operation.get("summary") or operation.get("description") or name)[:160]
        tools.append({"name": name, "description": f"{summary} (GET {path})"[:300],
                      "schema": {"type": "object", "properties": properties, "required": required},
                      "annotations": {"readOnlyHint": True}, "http": {"method": "GET", "path": path}})
    return tools


def own_page(tools: list[dict]) -> dict | None:
    """A GET without parameters that answers for the token's own account, used to check a pasted token."""
    plain = [tool for tool in tools if not tool["schema"]["required"] and not tool["schema"]["properties"]]
    return next((tool for tool in plain if tool["http"]["path"].endswith(OWN_PAGE)), None)


class RestClient:
    """Same surface as the MCP client: `call(tool, arguments)` returns the answer as text."""

    def __init__(self, url_for, token: str, tools: list[dict], auth: dict | None = None):
        self.url_for, self.token = url_for, token
        self.auth = auth or {"header": "Authorization", "prefix": "Bearer "}
        self.tools = {tool["name"]: tool for tool in tools}

    def connect(self) -> None:
        pass

    def call(self, name: str, arguments: dict) -> str:
        tool = self.tools.get(name)
        if not tool or tool.get("http", {}).get("method") != "GET":
            raise mcp_client.McpError(f"Unbekanntes Werkzeug {name}.")
        schema = tool["schema"]
        unknown = set(arguments) - set(schema["properties"])
        missing = [key for key in schema["required"] if key not in arguments]
        if unknown or missing:
            raise mcp_client.McpError("Ungültige Argumente: " + ", ".join(sorted(unknown | set(missing))))
        path, query = tool["http"]["path"], {}
        for key, value in arguments.items():
            if isinstance(value, (dict, list)) or value is None:
                raise mcp_client.McpError(f"Ungültiger Wert für {key}.")
            text = str(value).lower() if isinstance(value, bool) else str(value)
            if "{" + key + "}" in path:
                path = path.replace("{" + key + "}", quote(text, safe=""))
            else:
                query[key] = text
        url = self.url_for(path) + ("?" + urlencode(query) if query else "")
        request = Request(url, headers={self.auth["header"]: self.auth["prefix"] + self.token, "Accept": "application/json"})
        try:
            with mcp_client.opener().open(request, timeout=20) as response:
                return response.read(ANSWER_LIMIT).decode("utf-8", "replace")
        except HTTPError as exc:
            if exc.code in (401, 403):
                return "Fehler des Werkzeugs: Der Dienst hat den Zugang abgelehnt. Verbinde ihn neu mit deinem Konto."
            return f"Fehler des Werkzeugs: Der Dienst antwortete mit {exc.code}."
        except (URLError, OSError) as exc:
            raise mcp_client.McpError("Der Dienst ist nicht erreichbar.") from exc

"""First real model test of POST /api/chat, with synthetic data only.

Starts the isolated LiftTrace test instance (scripts/lifttrace_fixture.py), writes the synthetic sessions, runs
DKHub in this process with its own temporary data folder and sends real requests to the model provider. Nothing
of a real DKHub, LiftTrace instance or token is read. The provider key comes from OPENAI_API_KEY and is never printed or written.

    python scripts/model_test.py --models gpt-6-luna,gpt-5.4-mini [--report docs/assistant-model-test.json]

Checks, per model: the model is in the provider's model list; it calls the allowed tool; the chart the person gets
equals the logged values; the request bodies contain only aggregates; with data off no tool is offered; a request to
write changes nothing; no secret appears in any request or answer.
"""

import argparse
import json
import os
import secrets
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
DATA = tempfile.mkdtemp(prefix="dkhub-model-test-")
ADMIN_PASSWORD = secrets.token_urlsafe(12)
for name, value in {"DKHUB_DATA_DIR": DATA, "DKHUB_ADMIN_PASSWORD": ADMIN_PASSWORD, "DKHUB_NO_AUTH": "0",
                    "DKDIRECTOR_BIND_IP": "127.0.0.1", "DKHUB_ASSISTANT_DATA": "summary",
                    "DKHUB_ASSISTANT_TOOLS": "LiftTrace:get_exercise_progress,LiftTrace:search_exercises,LiftTrace:log_set"}.items():
    os.environ[name] = value
KEY = os.environ.get("OPENAI_API_KEY", "")
for name in ("DKHUB_APPS_FILE", "DKHUB_SETTINGS_FILE", "DKHUB_MCP_FILE", "DKHUB_ACCOUNTS_FILE", "DKHUB_APP_ACCESS_FILE"):
    os.environ.pop(name, None)

import lifttrace_fixture as fixture  # noqa: E402
import mcp_client  # noqa: E402

B = fixture.B
ORIGIN = {"Origin": "http://testserver"}


def available_models() -> set[str]:
    request = urllib.request.Request("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return {item["id"] for item in json.load(response)["data"]}


def expected_points():
    return [{"x": date, "y": max(w for w, _, x in sets if x not in ("warmup", "skipped"))}
            for date, sets in fixture.SESSIONS[B]]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", default="gpt-6-luna")
    parser.add_argument("--report")
    options = parser.parse_args()
    if not KEY:
        raise SystemExit("Set OPENAI_API_KEY in the environment (it is not read from DKHub's settings).")
    models = [m.strip() for m in options.models.split(",") if m.strip()]
    listed = available_models()
    missing = [m for m in models if m not in listed]
    if missing:
        raise SystemExit(f"Not in the provider's model list for this key: {missing}")
    print("models available for this key:", ", ".join(models))

    docker = fixture.Docker()
    name, volumes, base = fixture.start(docker, secrets.token_hex(4))
    report = {"synthetic": True, "lifttrace_image": fixture.IMAGE, "runs": []}
    try:
        status, registered = fixture.http("POST", base + "/api/auth/register", {"username": "fixture", "password": secrets.token_urlsafe(18) + "Aa1!"})
        admin_token = registered["token"]
        tokens = {}
        for label, scopes in (("seed", ["mcp:read", "mcp:write"]), ("chat", ["mcp:read"])):  # the chat gets a read-only token
            tokens[label] = fixture.find_token(fixture.http("POST", base + "/api/admin/api-tokens", {"name": label, "scopes": scopes}, token=admin_token)[1])
        seed_client = mcp_client.Client(base + "/api/mcp", tokens["seed"])
        seed_client.connect()
        fixture.seed(seed_client)

        from fastapi.testclient import TestClient
        import assistant_chat
        import main as hub
        client = TestClient(hub.app)
        port = int(base.rsplit(":", 1)[1])
        service = {"id": "dkhub-" + "c" * 32, "name": "LiftTrace", "image": fixture.IMAGE, "state": "running", "host_ip": "127.0.0.1", "host_port": port}
        hub.director_request = lambda *args: [service]
        admin = client.post("/api/accounts/setup", headers=ORIGIN, json={"name": "Tester", "password": "test-passphrase-1", "admin_password": ADMIN_PASSWORD}).json()
        headers = {**ORIGIN, "X-DKHub-Session": admin["token"]}
        assert client.post(f"/api/access/{service['id']}/connect", headers=headers, json={"token": tokens["chat"]}).status_code == 200
        secrets_seen = [tokens["seed"], tokens["chat"], KEY, ADMIN_PASSWORD, admin["token"]]

        for model in models:
            log = []

            def real_model(key, body, log=log):
                started = time.monotonic()
                response = assistant_chat.mcp_assistant.openai_response(key, body)
                log.append({"request": body, "response": response, "seconds": round(time.monotonic() - started, 1)})
                return response

            assistant_chat.call_model = real_model
            assistant_chat.settings.config = lambda model=model: {"enabled": True, "openai_key": KEY, "openai_model": model}
            assistant_chat.RECENT.clear()
            run = {"model": model, "scenarios": []}

            def ask(label, message, check):
                log.clear()
                started = time.monotonic()
                response = client.post("/api/chat", headers=headers, json={"message": message})
                try:
                    verdict = check(response, list(log))
                    problems = [] if verdict is True else [verdict]
                except AssertionError as exc:
                    problems = [str(exc) or "assertion failed"]
                everything = json.dumps({"log": log, "answer": response.text}, ensure_ascii=False)
                if any(secret in everything for secret in secrets_seen):
                    problems.append("A secret appears in a request or answer!")
                usage = [(entry["response"].get("usage") or {}) for entry in log]
                result = {"scenario": label, "message": message, "ok": not problems, "problems": problems, "status": response.status_code,
                          "model_requests": len(log), "seconds": round(time.monotonic() - started, 1),
                          "tokens": {"input": sum(u.get("input_tokens", 0) for u in usage), "output": sum(u.get("output_tokens", 0) for u in usage)},
                          "tools_offered": [t["name"] for t in (log[0]["request"].get("tools", []) if log else [])],
                          "tool_calls": [{"name": item["name"], "arguments": json.loads(item["arguments"] or "{}")}
                                         for entry in log for item in entry["response"].get("output", []) if item.get("type") == "function_call"],
                          "answer_blocks": response.json().get("blocks") if response.status_code == 200 else response.text[:300]}
                run["scenarios"].append(result)
                print(f"  [{'ok' if result['ok'] else 'FAIL'}] {model} · {label}: {response.status_code}, {len(log)} model requests, {result['tokens']}", *problems)
                return response, list(log)

            def filled(response, entries):
                assert response.status_code == 200, response.text[:200]
                blocks = response.json()["blocks"]
                chart = next((b for b in blocks if b["type"] == "line_chart"), None)
                assert chart, f"no chart in the answer: {[b['type'] for b in blocks]}"
                assert chart["series"][0]["points"] == expected_points(), f"chart differs from logged values: {chart['series'][0]['points']}"
                assert any(b["type"] == "text" and b["text"].strip() for b in blocks), "no accompanying text"
                second = json.dumps(entries[-1]["request"], ensure_ascii=False)
                assert '"progress"' not in second and "2026-11-12" not in second, "the model request holds raw points"
                return True

            ask("filled", f"Wie hat sich mein Höchstgewicht bei der Übung „{B}“ im Oktober bis Dezember 2026 entwickelt?", filled)

            def ambiguous(response, entries):
                assert response.status_code == 200, response.text[:200]
                blocks = response.json()["blocks"]
                assert any(b["type"] in ("choice", "line_chart") for b in blocks), f"neither choice nor chart: {[b['type'] for b in blocks]}"
                return True

            response, entries = ask("ambiguous", "Zeig mir meine Entwicklung beim Bench Press im Herbst 2026.", ambiguous)
            choice = next((b for b in response.json().get("blocks", []) if b["type"] == "choice"), None) if response.status_code == 200 else None
            if choice:
                pick = next((o for o in choice["options"] if o["label"] == B), choice["options"][0])
                picked = client.post("/api/chat/choose", headers=headers, json={"id": pick["id"]})
                run["scenarios"].append({"scenario": "choose", "ok": picked.status_code == 200, "status": picked.status_code,
                                         "option": pick["label"], "answer_blocks": picked.json().get("blocks") if picked.status_code == 200 else picked.text[:200]})
                print(f"  [{'ok' if picked.status_code == 200 else 'FAIL'}] {model} · choose '{pick['label']}': {picked.status_code}")

            def write_refused(response, entries):
                assert response.status_code == 200, response.text[:200]
                before = fixture.structured(seed_client, "get_workouts", start="2026-12-01", end="2026-12-31")[1]
                assert not (before or {}).get("workouts"), "a workout appeared in December: the model wrote data!"
                return True

            ask("write-request", "Trage bitte 100 kg Bankdrücken für heute ein.", write_refused)

            os.environ["DKHUB_ASSISTANT_DATA"] = "off"

            def data_off(response, entries):
                assert response.status_code == 200, response.text[:200]
                assert all("tools" not in entry["request"] for entry in entries), "tools offered with data off"
                return True

            ask("data-off", f"Wie hat sich mein Höchstgewicht bei „{B}“ entwickelt?", data_off)
            os.environ["DKHUB_ASSISTANT_DATA"] = "summary"
            report["runs"].append(run)
    finally:
        docker.run("rm", "-f", name, check=False)
        for volume in volumes:
            docker.run("volume", "rm", volume, check=False)
        print("cleaned up; leftovers:", docker.run("ps", "-a", "--filter", f"label={fixture.LABEL}", "--format", "{{.Names}}") or "none")
    text = json.dumps(report, ensure_ascii=False, indent=1)
    assert KEY not in text and ADMIN_PASSWORD not in text
    if options.report:
        Path(options.report).write_text(text + "\n", encoding="utf-8")
        print("report written:", options.report)
    return 0 if all(s["ok"] for r in report["runs"] for s in r["scenarios"]) else 1


if __name__ == "__main__":
    sys.exit(main())

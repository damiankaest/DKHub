"""Isolated LiftTrace test instance with synthetic training data; records real tool payloads as fixtures.

    python scripts/lifttrace_fixture.py            run, write backend/tests/fixtures/lifttrace/*.json, clean up
    python scripts/lifttrace_fixture.py --keep     leave the container and volumes for manual inspection

Safety
* Own container, own volumes, own random port on 127.0.0.1, labelled `dkhub-test=lifttrace-fixture`.
  No `io.dkhub.*` labels, so DKDirector never lists it. Nothing of the running LiftTrace is touched.
* Does not read DKHub's mcp.json or any real token. The test account, its password and its API token are
  random, exist only in memory and in the test container, and are never printed or written to a file.
* Every call to the app goes through DKHub's own MCP client (backend/mcp_client.py), the one the assistant uses.
* All data is synthetic.
"""

import argparse
import json
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import mcp_client  # noqa: E402  (DKHub's own MCP client)

IMAGE = "traceapps/lifttrace:latest"
LABEL = "dkhub-test=lifttrace-fixture"
OUT = ROOT / "backend" / "tests" / "fixtures" / "lifttrace"

# name -> list of (date, [(weight, reps, extra)]) ; extra: warmup / skipped (not completed) / rpe
# A is a substring of another catalog name ("Wide-Grip Decline Barbell Bench Press"), B is not.
A, B = "Decline Barbell Bench Press", "Barbell Bench Press - Medium Grip"
SESSIONS = {
    A: [("2026-10-20", [(40, 8, "warmup"), (60, 8, 7.0), (60, 8, 7.5), (57.5, 8, 8.0)]),
        ("2026-10-27", [(40, 8, "warmup"), (62.5, 8, 7.0), (62.5, 7, 8.0)]),
        ("2026-11-03", [(65, 6, 8.0), (65, 6, 8.5), (60, 8, None)]),
        ("2026-11-10", [(45, 8, "warmup"), (65, 8, 7.0), (67.5, 5, "skipped")]),
        ("2026-11-17", [(67.5, 6, 8.0), (67.5, 6, 8.5), (70, 3, "skipped")]),
        ("2026-11-24", [(70, 5, 8.5), (70, 5, 9.0), (65, 8, None)]),
        ("2026-11-28", [(72.5, 4, 9.0), (72.5, 4, 9.0), (67.5, 6, 8.0)])],
    B: [("2026-11-05", [(50, 8, 7.0), (50, 8, 7.5)]),
        ("2026-11-12", [(52.5, 8, 7.5), (55, 6, 8.0)]),
        ("2026-11-26", [(57.5, 6, 8.0), (55, 8, None)])],
}


class Docker:
    def run(self, *args, check=True):
        result = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if check and result.returncode:
            raise SystemExit(f"docker {args[0]} failed: {result.stderr.strip()[:300]}")
        return result.stdout.strip()


def http(method, url, body=None, token=None):
    request = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"null") if exc.headers.get("Content-Type", "").startswith("application/json") else None


def find_token(value):
    """The raw API token is shown once in the creation response; its position in the JSON is not part of the contract."""
    if isinstance(value, str):
        return value if value.startswith("lt_pat_") else None
    for item in (value.values() if isinstance(value, dict) else value if isinstance(value, list) else []):
        found = find_token(item)
        if found:
            return found
    return None


def start(docker, suffix):
    name = f"lifttrace-fixture-{suffix}"
    volumes = [f"{name}-db", f"{name}-uploads"]
    for volume in volumes:
        docker.run("volume", "create", "--label", LABEL, volume)
    docker.run("run", "-d", "--name", name, "--label", LABEL, "--pull", "never",
               "-p", "127.0.0.1::3002",
               "--mount", f"type=volume,src={volumes[0]},dst=/data/db", "--mount", f"type=volume,src={volumes[1]},dst=/data/uploads",
               "-e", "DB_PATH=/data/db/lifttrace.db", "-e", "UPLOADS_PATH=/data/uploads",
               "-e", f"JWT_SECRET={secrets.token_hex(32)}", "-e", "INSECURE_COOKIES=1",
               "-e", "MCP_ENABLED=1", "-e", "MCP_WRITE_ENABLED=1", "-e", "PUBLIC_API_ENABLED=1",
               # Default is 60 requests per minute and token; the script makes more while it records.
               "-e", "API_RATE_LIMIT_PER_MIN=1000",
               # Public exercise list (free-exercise-db), downloaded on first start; needs internet.
               "-e", "EXERCISE_SOURCES=free-db",
               "--", IMAGE)
    port = docker.run("port", name, "3002/tcp").splitlines()[0].rsplit(":", 1)[1]
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if http("GET", base + "/api/auth/status")[0] == 200:
                return name, volumes, base
        except OSError:
            pass
        time.sleep(1)
    raise SystemExit("The test instance did not become ready.")


def structured(client, tool, **arguments):
    """Read tools only (it sends the request twice): the text DKHub hands to the model, the structured payload, isError."""
    raw = client.send("tools/call", {"name": tool, "arguments": arguments})
    return client.call(tool, arguments), raw.get("structuredContent"), bool(raw.get("isError"))


def write(client, tool, **arguments):
    """A write tool, sent exactly once through DKHub's client. Returns the text it answered."""
    return client.call(tool, arguments)


def seed(client):
    """Write the synthetic sessions through the supported write tool; returns the exercise ids of this instance."""
    # --- synthetic data through the supported write tool
    # The exercise catalog is imported in the background right after the first start.
    for _ in range(90):
        if structured(client, "search_exercises", query="bench press", limit=10)[1].get("count"):
            break
        time.sleep(1)
    else:
        raise SystemExit("The exercise catalog stayed empty.")
    ids = {}
    for exercise in (A, B):
        _, found, _ = structured(client, "search_exercises", query=exercise, limit=10)
        match = [row for row in found["exercises"] if row["name"] == exercise]
        assert len(match) == 1, f"catalog has no unique '{exercise}'; found: {[r['name'] for r in found['exercises']]}"
        ids[exercise] = match[0]["exercise_id"]
    for exercise, sessions in SESSIONS.items():
        for date, sets in sessions:
            for weight, reps, extra in sets:
                arguments = {"exercise_id": ids[exercise], "date": date, "weight": weight, "reps": reps}
                if extra == "warmup": arguments["warmup"] = True
                elif extra == "skipped": arguments["completed"] = False
                elif extra is not None: arguments["rpe"] = extra
                answer = write(client, "log_set", **arguments)
                assert not answer.startswith("Fehler des Werkzeugs"), f"log_set failed for {exercise} {date}: {answer[:120]}"
    print(f"logged {sum(len(s) for v in SESSIONS.values() for _, s in v)} sets in {sum(len(v) for v in SESSIONS.values())} sessions")
    return ids


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep", action="store_true")
    options = parser.parse_args()
    docker = Docker()
    if not docker.run("image", "inspect", IMAGE, check=False):
        raise SystemExit(f"{IMAGE} is not on this machine. Pull it first: docker pull {IMAGE}")
    package = docker.run("run", "--rm", "--entrypoint", "node", IMAGE, "-p", "require('/app/package.json').version")
    digest = docker.run("image", "inspect", "--format", "{{index .RepoDigests 0}}", IMAGE)
    revision = docker.run("image", "inspect", "--format", '{{index .Config.Labels "org.opencontainers.image.revision"}}', IMAGE)
    suffix = secrets.token_hex(4)
    name, volumes, base = start(docker, suffix)
    print(f"test instance {name} on {base} (LiftTrace {package}, {digest.split('@')[1][:19]}, revision {revision[:7]})")
    try:
        password = secrets.token_urlsafe(18) + "Aa1!"
        status, registered = http("POST", base + "/api/auth/register", {"username": "fixture", "password": password})
        assert status == 200 and registered.get("token"), f"register failed: {status}"
        status, created = http("POST", base + "/api/admin/api-tokens", {"name": "fixture", "scopes": ["mcp:read", "mcp:write"]},
                               token=registered["token"])
        assert status in (200, 201), f"token creation failed: {status}"
        token = find_token(created)
        assert token, f"no lt_pat_ token in the response (keys: {sorted(created)})"
        client = mcp_client.Client(base + "/api/mcp", token)
        client.connect()
        tools = {tool["name"]: tool for tool in client.tools()}
        print("tools:", ", ".join(sorted(tools)))

        ids = seed(client)

        def expected(exercise):
            """What a correct 'max weight per session' is, from what was logged (completed working sets only)."""
            rows = []
            for date, sets in SESSIONS[exercise]:
                working = [(w, r, x) for w, r, x in sets if x not in ("warmup", "skipped")]
                if working:
                    rows.append({"date": date, "maxWeight": max(w for w, _, _ in working), "sets": len(working),
                                 "totalVolume": round(sum(w * r for w, r, _ in working))})
            return rows

        captured = {}
        # --- filled progress for the uniquely named exercise, explicit range
        text, payload, failed = structured(client, "get_exercise_progress", exercise_name=B, start="2026-10-01", end="2026-11-30")
        assert not failed and json.loads(text) == payload, "text part and structuredContent differ"
        captured["progress_filled"] = payload
        got = [{k: row[k] for k in ("date", "maxWeight", "sets", "totalVolume")} for row in payload["progress"]]
        print("compare filled progress with logged sessions:", "IDENTICAL" if got == expected(B) else f"DIFFERENT\n got {got}\n exp {expected(B)}")
        # --- empty range
        _, empty, failed = structured(client, "get_exercise_progress", exercise_name=B, start="2026-01-01", end="2026-01-31")
        captured["progress_empty_range"] = empty
        # --- ambiguity: a partial name and the exact name of the canonical exercise
        _, partial, _ = structured(client, "get_exercise_progress", exercise_name="bench press", start="2026-10-01", end="2026-11-30")
        _, exact, _ = structured(client, "get_exercise_progress", exercise_name=A, start="2026-10-01", end="2026-11-30")
        captured["progress_ambiguous_partial"], captured["progress_ambiguous_exact_name"] = partial, exact
        print("ambiguous (partial):", partial.get("ambiguous"), len(partial.get("candidates", [])), "candidates;",
              "ambiguous (exact name of the canonical exercise):", exact.get("ambiguous"))
        # --- can the canonical exercise be chosen at all? try what a caller could try
        attempts = {}
        for label, arguments in {"exercise_id extra argument": {"exercise_name": A, "exercise_id": ids[A]},
                                 "trailing space": {"exercise_name": A + " "},
                                 "uppercase": {"exercise_name": A.upper()}}.items():
            _, result, failed = structured(client, "get_exercise_progress", start="2026-10-01", end="2026-11-30", **arguments)
            attempts[label] = ("error" if failed else "ambiguous" if result and result.get("ambiguous") else "selected" if result and "progress" in result else "other")
        captured["selection_attempts"] = attempts
        print("can the canonical name be selected?", attempts)
        # --- the same data through other read tools (alternative source for an exact ID)
        _, workouts, _ = structured(client, "get_workouts", start="2026-10-01", end="2026-11-30")
        captured["get_workouts"] = workouts
        _, search, _ = structured(client, "search_exercises", query="bench press", limit=10)
        captured["search_exercises"] = search
        _, nomatch, failed = structured(client, "get_exercise_progress", exercise_name="zzz-no-such-exercise")
        captured["progress_no_match"] = {"isError": failed, "text": client.call("get_exercise_progress", {"exercise_name": "zzz-no-such-exercise"})}
        # --- the REST twin of the same core
        status, rest = http("GET", f"{base}/api/v1/exercises/{urllib.request.quote(B)}/progress?start=2026-10-01&end=2026-11-30", token=token)
        captured["rest_status"] = status
        print("REST /api/v1/exercises/:name/progress:", status, "same payload as MCP:", rest == payload)

        OUT.mkdir(parents=True, exist_ok=True)
        meta = {"lifttrace_version": package, "image_digest": digest.split("@")[1], "image_revision": revision,
                "synthetic": True, "exercise_ids_in_this_run": "omitted (differ per instance)"}
        for key, value in captured.items():
            (OUT / f"{key}.json").write_text(json.dumps({"_meta": meta, "data": value}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for secret in (token, password):
            assert not any(secret in path.read_text(encoding="utf-8") for path in OUT.glob("*.json")), "a secret reached a fixture"
        print(f"fixtures written: {', '.join(sorted(captured))}")
    finally:
        if options.keep:
            print(f"kept: container {name}, volumes {', '.join(volumes)}")
        else:
            docker.run("rm", "-f", name, check=False)
            for volume in volumes:
                docker.run("volume", "rm", volume, check=False)
            left = docker.run("ps", "-a", "--filter", f"label={LABEL}", "--format", "{{.Names}}")
            print("cleaned up; leftovers with the test label:", left or "none")


if __name__ == "__main__":
    main()

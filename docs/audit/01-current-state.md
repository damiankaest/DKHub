# 01 – Current State (evidence-based)

Audit baseline

| Item | Value |
| --- | --- |
| Branch | `main` (local, **2 commits ahead of `origin/main`**, not CI-verified) |
| Commit | `b815fc55cb751d073a70d563dd2dc814b39297d2` |
| Working tree | Uncommitted MCP feature: modified `README.md`, `backend/admin_auth.py`, `backend/main.py`, 5 frontend files; untracked `backend/mcp_assistant.py`, `backend/mcp_client.py`, `backend/tests/test_mcp_assistant.py`, `frontend/e2e/mcp.spec.js`, `frontend/src/assistant/AppsAccess.jsx`, `frontend/src/director/McpPanel.jsx`. Preserved, not modified by this audit. |
| Audit host | Windows 11 Home, Docker Desktop 29.2.1 client (WSL2 engine), Python 3.12.10, Node 24.14.0 |
| Runtime observations | 2026-11-27, read-only (no container, volume, network or config was changed) |

Secrets, tokens, the LAN IP address and personal paths are deliberately not reproduced in this report.

## 1. Technology stack (actual)

| Layer | Technology | Evidence |
| --- | --- | --- |
| Hub frontend | React 19.3, Vite 8.3, js-yaml (compose import), no router library, no TypeScript | `frontend/package.json` |
| Hub backend | FastAPI 0.141.1 + Uvicorn 0.52.1, stdlib `urllib` for outbound HTTP, JSON files for state | `backend/requirements.txt`, `backend/main.py` |
| DKDirector | Separate FastAPI process on `127.0.0.1:8765`, drives Docker **through the `docker` CLI** (`subprocess`) | `director/main.py:48-59` |
| Persistence | JSON files under `backend/.local/` and `director/.local/` (inside the git checkout, gitignored), Docker named volumes | `backend/main.py:32-34`, `director/service_data.py:38-39`, `.gitignore:9` |
| Process model | Foreground scripts `start.sh` (Linux/macOS) / `start.ps1` (Windows), started manually in a terminal | `start.sh`, `start.ps1` |
| Containerisation of DKHub itself | **None.** There is no Dockerfile, no compose file, no systemd unit, no Windows service/scheduled task for DKHub or DKDirector | `git ls-files` (no compose/Dockerfile except the Forge template) |
| AI providers | TypeSafe "Jev" (`https://api.typesafe.ai/v1/systemone`) for intent selection, OpenAI Responses API for free text, plans, themes, page analysis, MCP chat | `backend/chat_ai.py:53`, `backend/mcp_assistant.py:92` |
| MCP | Hand-written Streamable-HTTP MCP client (protocol `2025-03-26`) in the hub backend; browser WebMCP registration of 7 hub navigation tools | `backend/mcp_client.py`, `frontend/src/assistant/webMcp.js`, `frontend/src/assistant/hubTools.js` |
| CI | GitHub Actions: frontend build+unit, backend pytest, start smoke test, Playwright (mocked) + Jev integration, DKDirector tests **with real Docker** | `.github/workflows/ci.yml` |

There are no AGENTS.md / CLAUDE.md files at the repository root (only inside the Forge template). Existing design docs: `docs/volume-backups.md`, `docs/dkforge-mvp.md`, `docs/ui-release.md`, `README.md` (German).

## 2. Components and relationships

```
Browser ──HTTP :8000──▶ DKHub backend (FastAPI, 0.0.0.0:8000)
   │                      ├─ serves frontend/dist (static)
   │                      ├─ catalog/settings/themes/MCP store (JSON files)
   │                      ├─ outbound: TypeSafe, OpenAI, MCP servers of managed apps, analysed web pages
   │                      └─ HTTP + X-Director-Token ──▶ DKDirector (127.0.0.1:8765)
   │                                                       └─ docker CLI ──▶ Docker Engine
   │                                                                          └─ managed containers
   └──HTTP <LAN-IP>:20000-29999 (iframe / new tab) ─────────────────────────────▶ managed containers
```

* The hub never talks to Docker directly; every Docker action goes through DKDirector (`backend/main.py:286-315`).
* DKDirector authenticates the hub by a per-start random token (`start.sh:37`, `start.ps1:75`, `director/main.py:42-45`).
* Managed containers are published only on `DKDIRECTOR_BIND_IP` (`director/main.py:220-224`); the browser reaches them directly, not through the hub.
* Managed containers are independent Docker objects (`docker run -d`), so a stopped/crashed hub or Director does not stop running apps (by construction; no test kills the Director and checks the app).

## 3. Implemented functionality

### 3.1 Hub / catalog
* App catalog (`/api/apps`) with tiles: id, route, name, description, free-text `manifest` (search text, not a machine manifest), category, image, URL, embed/external mode (`backend/main.py:42-70`).
* Admin CRUD + reorder + image upload, atomic file replacement via `os.replace` without `fsync` (`backend/main.py:79-90`, `131-270`).
* Deep links per app route (`backend/main.py:556-569`).
* Theme studio, TV mode, favourites/recents in browser `localStorage`.

### 3.2 Admin authentication
* One shared admin password from the environment, sent on every request in `X-DKHub-Admin`, constant-time compare, plus a same-origin `Origin` check (`backend/admin_auth.py:26-37`).
* `DKHUB_NO_AUTH=1` disables the password for **all** admin actions including Docker installs; only a Host-header check remains (`backend/admin_auth.py:10-23`).
* New (uncommitted): `authorize_private` always requires the password for MCP/app-data endpoints unless `DKHUB_MCP_NO_AUTH=1` (`backend/admin_auth.py:40-52`).
* No sessions, no lockout/rate limit, no TLS.

### 3.3 DKDirector service lifecycle

| Step | Status in code | Evidence |
| --- | --- | --- |
| Discover image (Docker Hub search) | Implemented | `director/main.py:311-322` |
| Inspect image (ports, VOLUME paths, env names, curated recipe) | Implemented, pulls the image if missing | `director/main.py:181-198`, `342-355`, `director/recipes.py` |
| Compose import (single service subset, browser-side) | Implemented | `frontend/src/director/composeFile.js` |
| Install (`docker run -d --pull never --restart unless-stopped`, fixed random host port 20000–29999, named volumes, env via temp env-file) | Implemented | `director/main.py:217-272`, `358-395` |
| Persist service definition | **Only when volumes were requested** | `director/main.py:389-393` |
| Start / Stop | Implemented, with port-conflict and volume-ownership checks | `director/main.py:584-614` |
| Restart | **Missing** (only stop + start) | `director/main.py:587` |
| Health | HTTP GET `/` on the published port, any HTTP status counts as `reachable`; Docker `HEALTHCHECK` ignored | `director/main.py:275-284`, `402-419` |
| Change env (recreate) | Implemented; keeps port and managed volumes, keeps the old container as `<id>-alt-<hex>` if data outside volumes exists | `director/main.py:477-559` |
| Logs | Implemented, last ≤1000 lines with best-effort secret masking | `director/main.py:567-581` |
| Update image / change tag | **Missing** for normal services; Forge only | — |
| Backup | Offline (service must be stopped) tar of managed volumes, SHA-256 manifest | `director/service_data.py:201-219`, `director/backups.py:61-106` |
| Restore | Writes into **new** volumes `<id>.<key>.restore-<gen>`; does not change the service | `director/backups.py:181-249`, `director/service_data.py:246-262` |
| Activate restored data | **Missing** (no UI/API/CLI) | `docs/volume-backups.md:56`, `BackupPanel.jsx:149` |
| Uninstall / remove data | **Missing** (UI only removes the library tile) | `director/main.py` has no delete route; `Director.jsx:82-85` |
| External container import | **Missing** (only `io.dkhub.director=managed` containers are listed) | `director/main.py:325-334` |

### 3.4 DKForge
Plan → generate project folder → `docker build` → Director start on fixed port → `/health` check → tile. Release builds a new tag, keeps the previous container as `-rollback` until the new one is healthy, restarts it on failure (`director/main.py:718-773`). Optional source watcher auto-releases (`backend/forge.py:205-232`). Shared PostgreSQL instance `dkforge-postgres` on a private bridge network, one DB/role per project, `pg_dump` backup without restore tooling (`director/forge_postgres.py`).

### 3.5 Assistant / AI
* **Local mode:** browser-only catalog search and navigation.
* **KI-Chat:** Jev chooses one of 11 fixed intents; the browser executes only DKHub navigation tools; OpenAI optionally answers recommendations with a strict JSON schema and only catalog IDs (`backend/chat_ai.py`, `backend/chat_routing.py`).
* **Meine Apps (uncommitted):** OpenAI tool-calling loop (≤6 rounds, ≤12 calls) over **read-only** MCP tools of Director-managed apps; tokens stored in plaintext `backend/.local/mcp.json` (`backend/mcp_assistant.py`).
* **WebMCP:** 7 hub tools registered on `document.modelContext`, fallback to local execution, iframe-spoofing protection via handle source check (`frontend/src/assistant/webMcp.js`).
* The assistant has **no access to service state, health, logs, volumes, backups or Docker** — it only knows catalog fields.

## 4. Observed runtime state of the audit host (read-only)

| Observation | Value | Significance |
| --- | --- | --- |
| Last host boot | 2026-11-27 13:44 | — |
| Docker Desktop | **Not running** (`npipe dockerDesktopLinuxEngine` missing), `com.docker.service` StartType Manual/Stopped, settings `AutoStart = False`, an HKCU Run entry exists | After this reboot, no managed app came back |
| DKHub / DKDirector | **No listener** on 8000 / 8765; no service, scheduled task or startup entry for DKHub | After reboot the hub stays down until someone runs `start.ps1` |
| `.env` | `DKHUB_NO_AUTH=1`, `DKHUB_ENABLE_DIRECTOR=1`, explicit LAN bind IP, an admin password variable set | Unauthenticated Docker installs from the LAN are possible on this host |
| Catalog `backend/.local/apps.json` | 7 tiles, all `director-*` | — |
| | Tiles **`donetick` and `nutritrace` point to the same host:port (`…:28096`)** | Stale tile / registry inconsistency (most likely a container removed outside DKHub; root cause not verifiable without Docker) |
| | Tile `whoami` uses port 55505 (outside 20000–29999) | Legacy service from the first Director version (`28d58b4` used `--publish ip::port` without `--restart`) → probably no autostart |
| Service definitions `director/.local/services/` | **1** of 7 services (`lifttrace`) | Six services have no stored definition → no volume backup, no storage-drift detection |
| MCP store | 1 connected app (LiftTrace, 14 tools snapshot, image `traceapps/lifttrace:latest`) | — |
| Forge | 1 project (VinylSammlung, status ready, PostgreSQL) | Its data lives in the shared Postgres volume, which no backup covers except a manual per-project dump |

Container state, restart policies, volume list and port bindings could **not** be inspected because Docker was not running; starting Docker Desktop would have modified live infrastructure.

## 5. Verification executed during this audit

| Check | Result | Notes |
| --- | --- | --- |
| Backend pytest (`backend/tests`) in an isolated scratch venv | **61 passed** | Includes uncommitted MCP tests (real local HTTP MCP fake server, provider mocked) |
| Director pytest (`director/tests`) without Docker | **40 passed, 5 skipped** | Skipped = all real-Docker tests (`DKDIRECTOR_DOCKER_TEST`, `DKHUB_TEST_DOCKER_IMAGE`, `DKFORGE_DOCKER_TEST`) |
| Frontend unit tests (`npm test`) | **18 passed** | |
| Production build (`vite build`, written to a scratch dir) | **Success**, 370 kB JS | Live `frontend/dist` untouched |
| Playwright e2e (`npx playwright test`) | **42 passed** (34 s) | **All APIs mocked via `page.route`**. Older specs do not mock the new `/api/mcp/*/probe` → `ECONNREFUSED` proxy errors, silently swallowed by `McpPanel` |
| pyflakes over 20 backend/director modules | Clean | No linter/formatter/type-checker is configured in the repo |
| Jev control integration (`playwright.control.config.js`) | **Not run** | Its server serves the live `frontend/dist` and does not isolate `DKFORGE_ROOT`/`DKHUB_MCP_FILE` (would read live state) |
| Real-Docker tests | **Not run** (BLOCKED) | Docker not running; running them would create containers on the live engine |
| CI results | **BLOCKED** | `gh` CLI not installed; local `main` is ahead of `origin/main`, so the newest code has not run in CI anyway |

## 6. What the tests actually prove

| Area | Kind of test | What is proven | What is not |
| --- | --- | --- | --- |
| Catalog, auth, origin checks | FastAPI TestClient, temp files | Validation, atomic writes, password/origin enforcement | Behaviour after power loss (no fsync) |
| Director install/start/stop/config/logs | `subprocess` **mocked** (`fake_docker`) | Argument construction, port retry logic, secret handling, rollback paths | Real Docker semantics |
| Director real-Docker (CI only) | `traefik/whoami`, two volumes | Install, fixed port across stop/start, port conflict → 409, backup, restore into new volumes, originals untouched | **Daemon restart, host reboot**, activation of restored volumes, non-root images |
| Forge real-Docker (opt-in, **not in CI**) | Build, lost start response, release, rollback, Postgres isolation, `pg_dump` | Idempotent start, container rollback | Postgres restore, reboot ordering |
| MCP assistant | Local fake MCP server + mocked OpenAI | Token never returned, read-only filter, chat loop | Real MCP servers, real model behaviour, injection resistance |
| Frontend e2e | Mocked APIs | UI flows, layout, accessibility basics | Any backend/Docker integration |

## 7. Known limitations stated by the project itself

From `README.md` and `docs/`: single-container web apps only; no database sidecars; no automatic updates; HTTP only, trusted home network assumed; backups unencrypted on the same machine; restored volumes require "manual activation by controlled re-creation"; the real Docker daemon restart test "remained open" (`docs/volume-backups.md:19`).

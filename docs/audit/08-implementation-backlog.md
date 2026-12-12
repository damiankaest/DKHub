# 08 – Implementation Backlog (dependency-ordered)

Complexity: S ≤ 1 day · M 2–4 days · L 1–2 weeks (single developer, including tests).
Every task's Definition of Done additionally includes: tests in CI green, docs/README updated, no secrets in logs, ACC scenario evidence attached where listed.

## Implementation status (branch `feature/p0-hardening`, 2026-12-01)

| Task | State | What was done | Still open |
| --- | --- | --- | --- |
| SEC-01 | **Done** | `authorize_privileged` (`backend/admin_auth.py`): Director, settings, page analysis, Forge and MCP probe always need the password; `/api/auth` reports `privileged_password_required`; UI asks for it in *Dienste* and *Einstellungen*. Tests: `test_no_auth_never_opens_docker_settings_or_forge` (8 routes), e2e "services always ask for the password". | Operator: set a password (already set on the audit host). |
| REL-03 | **Done** | Start scripts install/build only when fingerprints of requirements/lockfile/sources change; fall back to the existing install when offline; `backend/constraints.txt` pins all transitive deps; `DKHUB_SKIP_INSTALL`, `DKHUB_REBUILD`, `DKHUB_INSTALL_ONLY`. Verified on a copy of the repo: second start with blocked network served the catalog without installing; CI job "Restart without internet". | — |
| DATA-01 | **Done** | `data_paths.py` (hub + director): default `%LOCALAPPDATA%\DKHub` / `~/.local/share/dkhub` or `DKHUB_DATA_DIR`; `python -m director.migrate_data` copies, verifies, then renames `.local` → `.local-migrated-<time>`; runs before every start; unmigrated checkouts keep working. Tests isolate all data via `conftest.py`. | Live host migrates on the next `start.ps1` run (dry run: 31 small files). |
| REL-01 | **Done (Windows logon task, Linux units)** | `deploy/windows/install-autostart.ps1` (logon task, `-Stop`, `-Remove`) + `run-dkhub.ps1` supervisor loop with log rotation; `deploy/linux/*.service` + guide. Fixed PS 5.1 stderr abort under redirection; `start.ps1` now only stops its own uvicorn processes and returns the server's exit code. | Operator: run the installer; reboot acceptance (ACC-02/13). |
| REL-02 | Open (operator) | Installer warns if Docker Desktop autostart or Windows auto-logon is off. | Enable Docker Desktop autostart, decide on auto-logon or Linux. |
| LIFE-01 | **Done** | `DELETE /services/{id}?data=keep|delete`, hub `/uninstall` (name confirmation for delete) removes tile, MCP token, resets Forge project; UI panel "Deinstallieren". Real-Docker test added. | — |
| LIFE-02 | **Done** | `install_id` from the install form; Director returns the existing service for a repeated ID (also inside the install lock); definitions written for every install. | — |
| LIFE-03 | **Done** | Leftover `-alt-`/`-rollback` containers are renamed back automatically after Director start; UI "Zurückgelassene Daten" with restore/delete. | — |
| REL-04 | **Done (first step)** | After Director start, autostart services with a Docker start error are started again once their bind address exists and the port is free (15-minute window); UI shows "Start fehlgeschlagen". | IP change workflow (move all services to a new address). |
| LIFE-04 | **Partial** | Definitions for all new services and backfill for existing fixed-port services on listing; UI lists tiles whose service no longer exists. | Image digest, explicit desired state, legacy restart-policy fix. |
| DATA-03 | **Done** | `GET …/backups/restores`, `POST …/restores/{gen}/activate`: safety backup of current data, then copy restored data into the service's own volumes; UI "Aktivieren". Real-Docker test extended to activate and verify content. | — |
| DATA-04, DATA-02 | Open | — | Postgres restore; complete scheduled off-host backup. |
| TEST-01 | **Done** | MCP probe and new routes mocked in e2e; Jev server isolated; Forge real-Docker job and offline restart in CI. | ruff/ESLint (P2). |

### Update 2026-12-12 (host verification run)

| Task | State | What was done / verified |
| --- | --- | --- |
| REL-01 | **Verified on the audit host (copy + live)** | Fixed: `start.ps1` and `install-autostart.ps1 -Stop` now end the whole process tree (the venv `python.exe` is only a launcher; its child is the real server). Fixed: `-Stop` aborted on a second `taskkill` under `ErrorActionPreference=Stop`. Verified in an isolated copy: crash → supervisor restarts hub + Director; `-Stop` ends only this checkout's processes; foreign process on the port → clear error, not killed. Live DKHub now runs under `run-dkhub.ps1` with log. |
| REL-02 | **Done (UI)** | `director/host.py` + **Dienste → Server**: Docker status, "Docker starten" (`docker desktop start`), "Docker reparieren und neu starten" for a hung Docker Desktop (seen live: backend crashed, `docker desktop restart` failed), DKHub autostart switch (task "DKHub"). `start.ps1` starts a stopped Docker Desktop and installs a missing one with winget (interactive only); `start.sh` likewise with get.docker.com/systemctl. Docker down now returns 503 "Docker läuft nicht" instead of a generic 502. |
| LIFE-04 | **Partial+** | Per-service "Mit dem Server starten" (`docker update --restart`, no recreate; definition updated). Real Docker: Docker Desktop restart kept the running test service (same container, port, data) and left the stopped one stopped; hub + Director restart likewise. |
| DATA-03 | **Verified with real Docker** | Via the hub API on a test service: backup → change marker → restore → activate → start: service serves, marker restored, safety backup present, restore volumes removed. |
| LIFE-05/DATA (new) | **Done, verified with real Docker and live** | `POST /services/{id}/volumes/adopt` (hub: `/api/director/services/{id}/volumes/adopt`): stops the service, copies files/folders from the container into new managed volumes (SQLite `-wal/-shm/-journal` optional), recreates with mounts and path settings, keeps the old container stopped as `-alt-`. Applied live (approved 2026-12-12) to nutritrace (DB + WAL, uploads), donetick (DB, /config), habbittracker (/app/data); checksums identical, all HTTP 200. UI for this is a follow-up. |
| Live clean-up (approved) | **Done** | nutritrace tile → port 24289; both legacy whoami containers uninstalled (no data), their tile removed. DKTools has no user data (static site), no volume needed. |
| Live inventory | Reported, then fixed as above | nutritrace tile points to donetick's port (28096 instead of 24289); nutritrace, donetick, habbittracker, DKTools have no volumes (data in the container layer); two legacy whoami containers without restart policy/fixed port, one with a stale tile. |

Test counts after these changes: backend 76 passed, director 57 passed + 6 real-Docker tests skipped locally (run in CI), frontend unit 18, Playwright 45 (mocked APIs).

## Dependency overview

```
SEC-01 ─┐
REL-03 ─┼─▶ REL-01 ─▶ REL-02 ─▶ ACC-RUN-1 (reboot evidence)
DATA-01 ┘        │
                 ▼
LIFE-04 (service record v2) ─┬─▶ LIFE-01 uninstall ─┐
                             ├─▶ LIFE-02 idempotent install
                             ├─▶ LIFE-03 crash-safe ops + reconciler ─▶ REL-04
                             ├─▶ DATA-03 restore activation ─▶ DATA-02 platform backup ─▶ ACC-RUN-2
                             └─▶ LIFE-06 update/rollback
DATA-04 postgres restore ────────────────────────────────▶ DATA-02
P1: LIFE-05, LIFE-07, OBS-01, OBS-02, TEST-01, UX-01, NET-01 ─▶ ID-01 ─▶ REG-01 ─▶ DATA-05, AI-01, MCP-01, LIFE-08, AI-02
```

---

## P0 – data loss, security, boot, recovery, essential lifecycle

### SEC-01 Require authentication for privileged actions
* **Problem:** `DKHUB_NO_AUTH=1` (active on the audit host) lets any LAN client or container install images and change keys; Origin/Host checks do not stop non-browser clients.
* **Evidence:** `backend/admin_auth.py:10-37`; `.env` of audit host; 06 S1.
* **Implementation:** Split permissions: `NO_AUTH` may only cover catalog viewing/navigation and favourites; Director, settings, Forge, MCP and catalog writes always require the password. Startup warning if `NO_AUTH=1`. Set a password on the live host.
* **Components:** `admin_auth.py`, routers in `main.py`, `forge.py`, `themes.py`; frontend password prompts.
* **Dependencies:** none. **Complexity:** S.
* **Acceptance:** ACC-31 returns 403 with NO_AUTH=1 for install/settings/forge; browsing still works without password.
* **Tests:** API tests per privileged route with `NO_AUTH=1`, forged `Origin`.
* **DoD:** Live `.env` updated by the operator; README updated.

### REL-03 Offline-capable, reproducible start
* **Problem:** Every start runs `pip install`, `npm ci`, `vite build`; aborts without internet; transitive Python deps unpinned.
* **Evidence:** `start.sh:28-31`, `start.ps1:41-50`, `backend/requirements.txt`.
* **Implementation:** Separate `install`/`update` script (deps + build) from `run` script (only uvicorn). Add a lock file (`pip-compile`/`uv` with hashes) for backend. Run script fails fast only if artefacts are missing.
* **Components:** `start.sh`, `start.ps1`, requirements lock, CI start-smoke.
* **Dependencies:** none. **Complexity:** S.
* **Acceptance:** With network disabled, `run` starts hub + Director in < 10 s.
* **Tests:** CI job runs `install`, then `run` with network blocked (`unshare -n` or iptables) and checks `/api/apps`.
* **DoD:** README start sections rewritten.

### DATA-01 Move all platform state and backups out of the source tree
* **Problem:** Catalog, settings, tokens, Forge sources, definitions and backups live under the git checkout.
* **Evidence:** `backend/main.py:32-34`, `settings.py:9`, `mcp_assistant.py:35`, `forge.py:41`, `director/service_data.py:38-39`; 04 §5.
* **Implementation:** One `DKHUB_DATA_DIR` (default Linux `/var/lib/dkhub`, Windows `%ProgramData%\DKHub`) with subfolders `hub/`, `director/`, `forge/`, `backups/`; existing per-file env vars stay as overrides. One-time migration that moves `.local` contents (copy → verify → rename old to `.local.migrated`).
* **Components:** all modules reading paths; `director/backups.py:config_paths`.
* **Dependencies:** none. **Complexity:** M.
* **Acceptance:** `git clean -xdf` in the repo leaves platform state intact; migration idempotent.
* **Tests:** Migration unit test with temp dirs; path resolution tests.
* **DoD:** Migration documented with rollback.

### REL-01 Run DKHub and DKDirector as supervised services
* **Problem:** No autostart; foreground scripts; per-start token; `start.ps1` kills foreign processes.
* **Evidence:** 01 §4; `start.ps1:52-62`.
* **Implementation:** Linux: systemd units (04 §9), Director as separate user in group `docker`, persisted token in `/etc/dkhub/dkhub.env` (0600). Windows interim: Task Scheduler task "At log on" running the run-script with restart-on-failure; remove `Stop-PortListeners` or restrict to PIDs recorded by DKHub. Hub/Director logs to journald / rotating files.
* **Components:** new `deploy/` folder, scripts, README.
* **Dependencies:** REL-03, DATA-01. **Complexity:** M.
* **Acceptance:** After `kill -9` of either process it is back within 10 s; after reboot both are up without login (Linux).
* **Tests:** T3 ACC-02, ACC-11; script lint (shellcheck).
* **DoD:** Install guide for Linux and Windows; logs retained across restarts.

### REL-02 Docker starts at boot (and host-platform decision)
* **Problem:** Docker Desktop not configured to autostart; Windows Home requires logon.
* **Evidence:** `AutoStart=False`, service Manual, daemon absent after boot.
* **Implementation:** Decide target OS (recommendation: Linux + Docker Engine, `systemctl enable docker containerd`). If Windows stays: enable Docker Desktop *Start when you sign in*, configure automatic logon, disable Resource Saver for always-on services, document that a Windows Update reboot requires logon.
* **Dependencies:** REL-01. **Complexity:** S (config) / M (migration to Linux).
* **Acceptance:** ACC-02 and ACC-13 pass.
* **Tests:** T3 only.
* **DoD:** Evidence (timestamps, `docker ps`) stored in `docs/audit/evidence/`.

### LIFE-04 Canonical service record for every service + tile reconciliation
* **Problem:** Four unsynchronised stores; definitions only with volumes; duplicate/stale tiles observed; legacy services without restart policy.
* **Evidence:** `director/main.py:389-393`; live catalog (two tiles on one port); `28d58b4`.
* **Implementation:** Service record v2 (05 §1) written at install for all services, including `desired_state`, `autostart`, image ref **and digest** (`docker image inspect --format {{index .RepoDigests 0}}`), env key list. Backfill from `docker inspect` for existing services. Director endpoint `GET /reconcile` reports: tile without service, two tiles same address, service without tile, legacy restart policy, missing definition. Hub shows findings with one-click fixes (remove tile, update address, enable autostart = recreate with `unless-stopped`).
* **Components:** `director/service_data.py`, `director/main.py`, `backend/main.py` tiles, Director UI.
* **Dependencies:** DATA-01. **Complexity:** L.
* **Acceptance:** Live catalog inconsistencies are listed; after fixes `reconcile` is clean; record exists for all 7 services.
* **Tests:** Unit tests for backfill and each drift type; T2 test with a container removed via `docker rm`.
* **DoD:** Definition v1 still readable (migration).

### LIFE-01 Uninstall with "keep data" / "delete data"
* **Problem:** No uninstall; users remove containers manually → drift, orphan tokens/volumes.
* **Evidence:** No delete route in `director/main.py`; `Director.jsx:82-85`.
* **Implementation:** `DELETE /services/{id}?data=keep|delete` under `DATA_LOCK`: stop, `docker rm`, remove tile, MCP entry and token, record → archived (keep) or removed; with `delete`, require typed confirmation of the service name and a fresh backup offer; Forge: also prompt about images and Postgres DB. "Orphaned data" list of volumes without service, with reinstall-attach or delete.
* **Dependencies:** LIFE-04. **Complexity:** M.
* **Acceptance:** ACC-30 passes; second click is idempotent (404 → treated as done).
* **Tests:** Mocked unit tests for both modes; T2 test.
* **DoD:** UI wording distinguishes "Aus Bibliothek entfernen" and "Dienst deinstallieren".

### LIFE-02 Idempotent install and orphan cleanup
* **Problem:** Retry after a timeout creates a duplicate service; orphan volumes after failed installs; definition written after `docker run`.
* **Evidence:** `director/main.py:365,389-393`, `InstallPanel.jsx:157`, `Director.jsx:103-107`.
* **Implementation:** Client generates `install_id` (UUID) per form; Director derives service ID from it and returns the existing service if already created; write a "pending" record before provisioning, finalise after start; reconciler lists pending records older than 15 min with cleanup action.
* **Dependencies:** LIFE-04. **Complexity:** M.
* **Acceptance:** ACC-17 passes (no duplicate after simulated lost response).
* **Tests:** Mocked "lost response" test like Forge's `lose_first_response`; T2 test.

### LIFE-03 Crash-safe recreate/release + Director startup reconciler
* **Problem:** Rename-then-launch leaves invisible `-alt-`/`-rollback` containers; failed boot starts are never retried.
* **Evidence:** `director/main.py:505-525`, `759-771`; 04 §2.
* **Implementation:** Write an operation journal entry (`op_id`, step) before each step; on Director start: complete or roll back unfinished ops (rename back if original missing); then bring services with `desired_state=running` up (with back-off while Docker/IP are unavailable). Show `-alt-` containers in the UI with "restore old container" / "delete".
* **Dependencies:** LIFE-04. **Complexity:** M.
* **Acceptance:** ACC-18 passes; injected crash at every step recovers automatically.
* **Tests:** Fault-injection unit tests per step; one T2 test.

### REL-04 Boot-time network/bind-IP resilience
* **Problem:** Containers bound to an explicit LAN IP fail when the address is missing or changed.
* **Evidence:** `director/main.py:66-74,224`.
* **Implementation:** Reconciler (LIFE-03) waits for the bind IP to exist on an interface before starting services, reports `waiting_for_network`; detect IP change (configured IP not present, another private IP present) and offer "move all services to new IP" (recreate + tile update). Document DHCP reservation as prerequisite. Evaluate binding `0.0.0.0` + host firewall as an alternative setting.
* **Dependencies:** LIFE-03. **Complexity:** M.
* **Acceptance:** ACC-16 passes.
* **Tests:** Unit tests with fake interface list; T3.

### DATA-03 Activate restored volumes (verified restore)
* **Problem:** Restore cannot be applied to a service.
* **Evidence:** `director/backups.py:187-199`; `director/main.py:106-113`; `BackupPanel.jsx:149,168`.
* **Implementation:** `POST /services/{id}/restore/{generation}/activate` (stopped service): take an automatic safety backup, recreate the container mounting `.restore-<gen>` volumes at the recorded targets, update record (`generation`), adapt `service_view`/`storage_issue` to accept the recorded generation; keep previous volumes until the admin deletes them. Alternative simpler variant (copy restore → original, 04 §8.5) is acceptable if documented.
* **Dependencies:** LIFE-04. **Complexity:** M.
* **Acceptance:** ACC-23 passes end-to-end in T2.
* **Tests:** Extend `test_hub_to_director_real_service` to activate and read the restored marker through the running app.

### DATA-04 PostgreSQL restore and cluster backup
* **Problem:** Dumps cannot be restored with tooling; cluster volume and project secrets not backed up.
* **Evidence:** `director/forge_postgres.py:138-156`; `docs/dkforge-mvp.md:67`.
* **Implementation:** `POST /forge/{id}/postgres/restore {dump}` into a new DB, swap names after verification; include secrets dir and `pg_dumpall --globals-only` in platform backup.
* **Dependencies:** none (DATA-02 consumes it). **Complexity:** M.
* **Acceptance:** Forge Postgres app shows restored notes after restore (T2).
* **Tests:** Extend `test_forge_docker.py`; add it to CI.

### DATA-02 Complete, scheduled, off-host platform backup
* **Problem:** Partial coverage, same disk, no schedule/retention, Docker Desktop reset wipes volumes.
* **Evidence:** `director/backups.py:27-35`; 04 §5–6.
* **Implementation:** "Platform backup" job: for each service with backup enabled stop → volume backup → start in a maintenance window; `pg_dump` each Forge DB; copy `DKHUB_DATA_DIR` (incl. records, env secrets encrypted with a backup passphrase, MCP store, Forge sources); push to an off-host target via **restic** (encrypted, deduplicated, retention `--keep-daily 7 --keep-weekly 4`). Backup status (last success, size, failures) in diagnostics. Restore-platform CLI.
* **Dependencies:** DATA-01, DATA-03, DATA-04, LIFE-04. **Complexity:** L.
* **Acceptance:** Disaster-recovery drill on a second machine/VM restores all services and data (04 §7).
* **Tests:** T2 round trip of a 2-service platform; T3 drill once per quarter.

### ACC-RUN-1 / ACC-RUN-2 Evidence runs
* **ACC-RUN-1** after REL-01..04, LIFE-03: ACC-02, 11, 12, 13, 14, 15, 16, 24 on the target host. **ACC-RUN-2** after DATA-02/03: ACC-23 and DR drill. Store logs in `docs/audit/evidence/`. Complexity S each.

---

## P1 – platform functionality and operational usability

| ID | Title | Problem / evidence | Implementation | Deps | Cx | Acceptance & tests |
| --- | --- | --- | --- | --- | --- | --- |
| LIFE-05 | Volume ownership for non-root images | `volume-nocopy` root-owned dirs (`volumes.py:57`) | On provision: read image `Config.User`; if non-root numeric/resolvable, `chown` the empty volume via helper container; allow optional UID/GID field; or drop `volume-nocopy` for first mount and document | LIFE-04 | S | ACC-05 passes (T2 with a non-root image) |
| LIFE-06 | Update with digest pinning and rollback | No update path; `latest` default | `POST /services/{id}/update {tag}`: pull, record new digest, recreate (keep old container + old image as rollback), health gate, auto-rollback on failure; offer pre-update backup | LIFE-04, LIFE-03, LIFE-07 | L | ACC-21/22 pass; mocked + T2 tests |
| LIFE-07 | Health model + restart action | Any HTTP status = "reachable"; no restart | Prefer Docker HEALTHCHECK, else manifest/recipe health path, else HTTP 2xx/3xx; states `starting/healthy/unhealthy/stopped/failed/waiting_for_network`; `POST /services/{id}/restart`; per-service lock instead of global non-blocking lock for start/stop | LIFE-04 | M | Unit tests for state mapping; UI shows "unhealthy" for 500 |
| LIFE-08 | Dependencies and shared Postgres for any service | Only Forge can use Postgres (`forge_postgres.py`) | Generalise `Postgres.project_args` to any service with manifest/recipe `requires.postgres`; record `depends_on`; start ordering + health wait | REG-01 | M | ACC-07 passes; reuse Forge isolation test |
| OBS-01 | Diagnostics view | No disk, Docker, backup, restart, provider status | Hub page with: Docker reachable, Director version, disk free (data dir + Docker root), per service restart count/last start/health, last backup age, failed Forge jobs, AI provider and MCP reachability, reconcile findings; library tiles show stopped/unhealthy badge | LIFE-04, LIFE-07 | M | Mocked API tests; manual check with Docker stopped |
| OBS-02 | Operation and tool-call log | No audit trail | Append-only JSONL in data dir: who/what/when/result for lifecycle ops, backups, settings changes, MCP calls (no payloads); viewer with filter | DATA-01 | S | Every Director mutation writes one entry (unit tests) |
| TEST-01 | Close test gaps | Forge Docker test not in CI; MCP probe unmocked in e2e; jev server reads live state; newest commits not pushed | Add `DKFORGE_DOCKER_TEST=1` job; mock `/api/mcp/*/probe` in fixture; set `DKFORGE_ROOT`/`DKHUB_MCP_FILE` to temp in `jev_server.py`; add ruff + ESLint; commit/push MCP feature through PR | — | S | CI green incl. new jobs |
| UX-01 | Safer install defaults | `latest` preselected; nocopy/data hints only in docs | Preselect newest semver tag if available, warn on `latest`, show digest after install, explain empty volumes, confirm before installing an image with no declared volumes | LIFE-06 | S | e2e (mocked) |
| NET-01 | Network isolation and internal names | Default bridge, no DNS, ICC allowed | Per-service bridge network by default; opt-in `dkhub-apps` with alias = app id; MCP and platform calls use internal names | LIFE-04 | M | ACC-29 network part passes (T2) |
| ID-01 | Service identities | No per-service credentials | Per-service token generated by Director, stored in secret store, injected only when approved manifest requests `platform_api`; hub validates scopes | NET-01, REG-01 | M | Unit tests for scope enforcement |
| REG-01 | Registry API + manifest v1 | No machine-readable capabilities | Parse `io.dkhub.manifest` label / `/.well-known/dkhub.json`; approval UI; `GET /api/platform/services` (admin + service token, filtered) | LIFE-04 | M | Manifest schema tests; Forge template ships a manifest |
| DATA-05 | Shared media store, asset catalog, grants | No shared data | `dkhub-media` volume with owner subfolders, ro grants, SQLite asset catalog and API (05 §4) | ID-01, REG-01, NET-01 | L | ACC-06, ACC-27, ACC-29 (API) pass (T2) |
| AI-01 | Platform awareness for the assistant | Assistant knows catalog only | Hub-internal read-only tools (05 §7) offered in "Meine Apps" mode together with app MCP tools | LIFE-07, OBS-01 | M | ACC-26 passes with mocked model; manual test with real model |
| MCP-01 | MCP registry hardening | Snapshot only, heuristic permissions, breaks on Forge release, no audit | Tool refresh on start/update, change detection resets approval, admin per-tool approval, stable namespaced IDs, write tools with confirmation card, connections bound to service ID + approved image repo (not exact tag) | REG-01, OBS-02 | M | ACC-28 passes; unit tests for approval reset |

## P2 – important, non-blocking

| ID | Title | Summary | Deps | Cx |
| --- | --- | --- | --- | --- |
| AI-02 | Model registry + AI gateway | Provider/model capabilities, per-service gateway with rate limits; replace single global `AI_LOCK` with per-feature limits | ID-01 | M |
| SEC-02 | Sessions and brute-force protection | Login endpoint, HttpOnly cookie, rate limit, lockout | SEC-01 | S |
| SEC-03 | Reverse proxy + local TLS + names | Caddy with internal CA, `hub.dkhub.lan`, `<app>.dkhub.lan`, bind hub to loopback behind proxy | NET-01 | M |
| SEC-04 | Tighten analyser SSRF | Block loopback and Director port, check all resolved addresses | — | S |
| SEC-05 | Secret store for service env | Keep secret env values outside `docker inspect` where apps support `_FILE` variables; encrypted at rest in data dir | DATA-01 | M |
| SEC-06 | Iframe sandbox | Add sandbox attributes, verify with first-party apps | — | S |
| REL-05 | Durable writes | `fsync` file + directory on save, keep `.bak` of last good catalog/settings, fall back on parse error | DATA-01 | S |
| REG-02 | Read-only view of unmanaged containers | List non-DKHub containers, optional "adopt" for simple ones | LIFE-04 | M |
| CLEAN-01 | Housekeeping | Prune unreferenced tile images, old Forge tags, `-alt-` containers, expired restore volumes (with confirmation) | LIFE-01 | S |
| DOC-01 | Split `backend/main.py` routers, error codes instead of message regex in UI | — | S |

## P3 – optional

| ID | Title | Summary |
| --- | --- | --- |
| EVT-01 | Webhook events on asset creation | Hub fan-out to subscribed services |
| MCP-02 | Service-to-service MCP via broker | With caller identity and grants |
| LIFE-09 | Compose subset with multiple containers | Only after LIFE-08 proves insufficient |
| AI-03 | Local models (Ollama) in registry | Provider plug-in |

## Recommended order

1. **Week 1:** SEC-01, REL-03, TEST-01, DATA-01.
2. **Week 2:** REL-01, REL-02 (decide OS), ACC-RUN-1 baseline.
3. **Weeks 3–5:** LIFE-04 → LIFE-03 → REL-04 → LIFE-02 → LIFE-01 → DATA-03.
4. **Weeks 6–7:** DATA-04 → DATA-02 → ACC-RUN-2 (DR drill).
5. **Then P1:** LIFE-07, LIFE-05, OBS-01, OBS-02, LIFE-06, UX-01 → NET-01 → REG-01 → ID-01 → DATA-05, AI-01, MCP-01, LIFE-08.

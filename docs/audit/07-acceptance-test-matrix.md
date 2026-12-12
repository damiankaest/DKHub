# 07 – Acceptance Test Matrix

Tiers
* **T1 Automated** – unit / API tests with mocks (run in CI on every push).
* **T2 Isolated integration** – real Docker on a disposable engine (CI runner or test VM), random IDs, cleans up after itself.
* **T3 Homeserver acceptance** – real target host, real reboot/power events. **Only with explicit operator approval**, after a fresh backup.

Status values as in 02. "Actual" lists only what was observed in this audit (2026-11-27) or what existing test code asserts (marked *test code*, CI execution not confirmed).

---

### ACC-01 Clean installation on a supported host (T3)
* **Preconditions:** Fresh Linux host (or Windows with Docker Desktop), no DKHub data.
* **Steps:** Install Docker, clone/release DKHub, configure env, start services.
* **Expected:** Hub reachable from LAN; Director healthy; no internet required after installation.
* **Actual:** Not executed. CI `start-smoke` job (test code) checks `start.sh` reaches `/api/apps` on Ubuntu.
* **Status:** BLOCKED (no clean host). **Risks:** start scripts need internet each start. **Repro:** follow README "Start für den Heimnetztest"; then disconnect network and repeat start.

### ACC-02 Initial Docker and DKHub start after boot (T3)
* **Preconditions:** Host configured for autostart (REL-01/02).
* **Steps:** Power on, do not log in (Linux) / auto-logon (Windows), wait 5 min.
* **Expected:** `docker info` OK, `:8765/health` OK with token, `:8000/api/apps` OK.
* **Actual:** 10 min after boot on the audit host: Docker not running, no listener on 8000/8765.
* **Status:** **BROKEN.** **Risks:** total outage after every reboot. **Repro:** reboot; `Get-NetTCPConnection -LocalPort 8000,8765 -State Listen`; `docker info`.

### ACC-03 Install a basic third-party app (T2)
* **Preconditions:** Director with `alpine:3.22` and internet.
* **Steps:** Install `traefik/whoami:v1.10.4` without port.
* **Expected:** 201, fixed port in 20000–29999, tile added, `unless-stopped`.
* **Actual:** Asserted by `test_hub_to_director_real_service` (test code).
* **Status:** IMPLEMENTED_UNVERIFIED (CI only). **Repro:** `DKDIRECTOR_DOCKER_TEST=1 DKHUB_TEST_DOCKER_IMAGE=alpine:3.22 pytest director/tests`.

### ACC-04 App with persistent database (T2)
* **Preconditions:** Image with SQLite (e.g. LiftTrace recipe).
* **Steps:** Install with recipe volumes, create data, stop/start, recreate via settings change.
* **Expected:** Data survives all three.
* **Actual:** Stop/start persistence asserted with markers (test code); recreate covered only with mocks.
* **Status:** PARTIAL. **Risks:** non-root images and `volume-nocopy` (LIFE-05).

### ACC-05 App with non-root user and volume (T2)
* **Steps:** Install an image running as non-root that writes to its data path (e.g. `grafana/grafana:<pinned>` with volume `/var/lib/grafana`).
* **Expected:** App starts and writes.
* **Actual:** Not executed. Code uses `volume-nocopy` → root-owned empty dir.
* **Status:** IMPLEMENTED_UNVERIFIED (expected to fail). **Repro:** as steps; check logs for "permission denied".

### ACC-06 App with shared storage (T2)
* **Status:** MISSING (no shared storage). Becomes testable with DATA-05.
* **Expected (future):** producer rw, consumer ro mount of exactly the granted folder; consumer write fails.

### ACC-07 App with dependencies (T2)
* **Status:** MISSING for general apps; Forge+Postgres asserted by opt-in `test_forge_docker.py` (test code, not in CI).
* **Expected (future):** dependency started first, dependent healthy after dependency healthy; dependent survives dependency restart.

### ACC-08 App exposing MCP (T2)
* **Preconditions:** App with MCP and token (LiftTrace with `MCP_ENABLED=1`).
* **Steps:** Probe, connect with token, list tools, ask a read question in *Meine Apps*.
* **Expected:** Only read tools offered; token never returned; tool calls listed.
* **Actual:** Backend test with a local fake MCP server and mocked OpenAI: 4 tests pass (this audit). No real app tested.
* **Status:** IMPLEMENTED_UNVERIFIED.

### ACC-09 Restart individual services (T2)
* **Steps:** Stop + start (no restart action exists).
* **Expected:** Same port, same volumes.
* **Actual:** Asserted (test code).
* **Status:** IMPLEMENTED_UNVERIFIED; restart action MISSING.

### ACC-10 Recreate container without data loss (T2)
* **Steps:** Change an env var via *Einstellungen ändern*.
* **Expected:** Same port and volumes, new env, data intact; data outside volumes requires consent and keeps old container.
* **Actual:** Mocked tests pass (`test_new_settings_keep_secrets_port_and_volumes…`, `test_data_outside_volumes_needs_consent…`, `test_a_failed_start_brings_the_previous_container_back`).
* **Status:** IMPLEMENTED_UNVERIFIED (no real-Docker test). **Risk:** stopped service briefly runs.

### ACC-11 Restart DKHub / Restart DKDirector (T2)
* **Steps:** Kill hub process, restart; kill Director mid-idle, restart.
* **Expected:** Apps keep running; lists identical; Forge jobs marked interrupted and resumable.
* **Actual:** Forge resume asserted with mocks. No test kills the processes with apps running.
* **Status:** IMPLEMENTED_UNVERIFIED.

### ACC-12 Restart Docker daemon (T2/T3)
* **Preconditions:** Two test services: A running, B stopped via DKHub.
* **Steps:** Restart the daemon (`systemctl restart docker` / Docker Desktop restart).
* **Expected:** A running with same container ID, port, volumes, data; B stopped.
* **Actual:** Not executed; documented as open in `docs/volume-backups.md:19`.
* **Status:** BLOCKED (Docker not running; disruptive). **Repro:** record `docker inspect --format '{{.Id}} {{.State.Status}} {{index .Config.Labels "io.dkhub.host-port"}}'` before/after.

### ACC-13 Reboot the host (T3)
* **Preconditions:** ACC-02 passing; services A (running), B (stopped), C (legacy), Forge app + Postgres.
* **Steps:** `shutdown -r now`; wait; no manual action.
* **Expected:** A, Forge app, Postgres running and healthy; B stopped; C flagged; tiles valid; hub reachable from a phone.
* **Actual:** Observed one natural reboot: nothing came back (Docker and hub down).
* **Status:** **BROKEN.**

### ACC-14 Unexpected container termination (T2)
* **Steps:** `docker kill <svc>` (SIGKILL, not a stop).
* **Expected:** Docker restarts it (not manually stopped); UI shows running again; restart count visible.
* **Status:** IMPLEMENTED_UNVERIFIED (restart count not shown – OBS-01).

### ACC-15 Unexpected host power loss (T3)
* **Steps:** Hard power-off during idle and during a catalog write loop.
* **Expected:** Services return as in ACC-13; `apps.json`, `settings.json` valid.
* **Status:** BLOCKED. **Risk:** no fsync (REL-05).

### ACC-16 Delayed dependencies / delayed network at boot (T3)
* **Steps:** Boot with network cable unplugged, plug in after 2 min.
* **Expected:** Services bound to the LAN IP come up once the address exists (reconciler); hub starts without internet.
* **Actual:** Not executed. Start scripts need internet; binding to an absent IP fails.
* **Status:** IMPLEMENTED_UNVERIFIED (expected to fail).

### ACC-17 Interrupted service installation (T2)
* **Steps:** Kill Director after `docker run` but before response; retry in UI.
* **Expected:** No duplicate; orphan volumes listed; definition complete.
* **Actual:** Code analysis: retry creates a second service (new UUID).
* **Status:** BROKEN by design (LIFE-02).

### ACC-18 Interrupted recreate / Forge release (T2)
* **Steps:** Kill Director between `docker rename` and `docker run` in `recreate` (inject delay).
* **Expected:** After Director restart, service restored to its ID automatically.
* **Actual:** Code analysis: service invisible (`-alt-` name).
* **Status:** BROKEN by design (LIFE-03).

### ACC-19 Unavailable storage (T2)
* **Steps:** Remove one managed volume of a stopped test service; try start.
* **Expected:** Start refused with a clear message.
* **Actual:** `test_missing_volume_is_reported_and_start_is_blocked` passes (mocked engine).
* **Status:** IMPLEMENTED_UNVERIFIED (mocked).

### ACC-20 Port conflicts (T2)
* **Steps:** Occupy a stopped service's fixed port; start it.
* **Expected:** 409 with explanation; service stays stopped.
* **Actual:** Asserted in real-Docker test code; mocked tests pass.
* **Status:** IMPLEMENTED_UNVERIFIED (CI).

### ACC-21 Update an application (T2)
* **Status:** MISSING (no update for normal services). Forge release asserted by opt-in test (test code).

### ACC-22 Roll back a failed update (T2)
* **Status:** Forge: IMPLEMENTED_UNVERIFIED (opt-in test breaks `/health` and checks old image serves). Normal services: MISSING. DB changes are not rolled back (documented).

### ACC-23 Back up and restore an application (T2)
* **Steps:** Stop, backup, modify data, restore, activate, start, verify original data.
* **Expected:** Service serves the backed-up data.
* **Actual:** Backup + restore into new volumes asserted in test code; activation impossible.
* **Status:** **MISSING (activation)** – the restore is not verified.

### ACC-24 Preserve intentionally stopped state after reboot (T3)
* **Steps:** Part of ACC-13 (service B).
* **Status:** IMPLEMENTED_UNVERIFIED.

### ACC-25 Access an app from another LAN device (T3)
* **Steps:** From a phone on Wi‑Fi open hub via IP, open an embedded app, log in.
* **Expected:** Loads; sign-in cookie works when hub and app use the same host (IP).
* **Status:** IMPLEMENTED_UNVERIFIED (README warns about localhost vs IP).

### ACC-26 Discover a new service through DKAssistant (T1/T2)
* **Steps:** Install service; ask "Welche Dienste laufen?" / "Ist X gesund?".
* **Expected:** Correct live answer.
* **Actual:** Assistant has no platform tools; only catalog names.
* **Status:** MISSING (AI-01).

### ACC-27 Discover and consume an authorized shared dataset (T2)
* **Status:** MISSING (DATA-05).

### ACC-28 Discover and invoke a newly registered MCP tool (T2)
* **Steps:** App adds a tool in a new version; update app.
* **Expected:** New tool appears as *declared*, admin approves, assistant uses it.
* **Actual:** Tool snapshot only at connect; Forge release changes image tag and silently disconnects (`mcp_assistant.py:276`).
* **Status:** PARTIAL.

### ACC-29 Deny unauthorized cross-service access (T2)
* **Steps:** From container X, connect to container Y's unpublished port via bridge IP; call platform API without grant.
* **Expected:** Both denied.
* **Actual:** Default bridge allows the connection; no platform API.
* **Status:** **BROKEN** (network) / MISSING (API).

### ACC-30 Remove an application while preserving its data (T2)
* **Expected:** Container removed, tile/definition/MCP entry removed, volumes kept and listed as "orphaned data" with reinstall/delete option.
* **Status:** MISSING (LIFE-01).

### ACC-31 Unauthenticated LAN client cannot administer (T1/T3)
* **Steps:** With production config, `POST /api/director/install` from another device without password, with forged `Origin`.
* **Expected:** 403.
* **Actual:** With the audit host's `DKHUB_NO_AUTH=1`: allowed (code analysis, `admin_auth.py:33-37`).
* **Status:** **BROKEN on the live configuration** (SEC-01).

---

## Summary

| Tier | Scenarios | VERIFIED in this audit | Test code exists (CI/opt-in) | BROKEN / MISSING |
| --- | --- | --- | --- | --- |
| T1 | Unit/API | 61 backend + 40 director + 18 frontend + 42 mocked e2e passed | — | — |
| T2 | 03–12, 14, 17–23, 26–30 | none (Docker unavailable) | 03, 04 (part), 09, 20, 22 (Forge), 23 (copy) | 05?, 06, 07, 17, 18, 21, 23 (activation), 26, 27, 29, 30 |
| T3 | 01, 02, 13, 15, 16, 24, 25, 31 | 02 and 13 observed failing | — | 02, 13, 31 |

Minimum evidence before declaring the platform ready: ACC-02, 12, 13, 15, 16, 17, 18, 23, 24, 30, 31 passing on the real homeserver or a VM of the same OS, with logs archived in `docs/audit/evidence/`.

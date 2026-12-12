# 02 – Capability Matrix

Status values: VERIFIED · IMPLEMENTED_UNVERIFIED · PARTIAL · MISSING · BROKEN · BLOCKED · NOT_APPLICABLE.
"VERIFIED" is used only where a real (non-mocked) execution was observed, either during this audit or by a real-Docker test whose code was read (CI execution itself could not be confirmed, see 01 §5). Backlog IDs refer to `08-implementation-backlog.md`.

## A. Infrastructure and boot reliability

| # | Capability | Status | Evidence | Missing | Risk | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | Docker starts on host boot | **BROKEN** on audit host | Docker Desktop not running after boot 2026-11-27, `AutoStart=False`, `com.docker.service` Manual | Autostart config; Windows needs user logon | All apps down after reboot | P0 | REL-02 |
| A2 | DKHub + Director start on boot | **MISSING** | No unit/task/startup entry; `start.*` are foreground scripts; no listener after boot | Service manager integration | Hub unavailable after every reboot | P0 | REL-01 |
| A3 | Start works without internet | **PARTIAL / unverified** | `start.sh:29-31`, `start.ps1:42-48` run `pip install` + `npm ci` + `vite build` on every start, `set -e`/`$ErrorActionPreference='Stop'` | Prebuilt artefacts, offline start | Boot during network outage aborts start | P0 | REL-03 |
| A4 | Restart policy for managed apps | IMPLEMENTED_UNVERIFIED (CI test asserts `unless-stopped`) | `director/main.py:220`, test `test_hub_to_director_real_service` | Legacy services (first version had no `--restart`, `28d58b4`) | Legacy apps stay down after reboot | P0 | LIFE-04 |
| A5 | Manually stopped app stays stopped after daemon restart | IMPLEMENTED_UNVERIFIED | Docker `unless-stopped` semantics; `docs/volume-backups.md:19` says the real test "remained open" | Real test | Unexpected restarts or none | P0 | ACC-01 |
| A6 | Crash recovery of an app container | IMPLEMENTED_UNVERIFIED | Docker restart policy; UI shows "Startet nicht" for `restarting` (`serviceStatus.js:19-21`) | Backoff/alerting | Silent crash loops | P1 | OBS-01 |
| A7 | Port binding after reboot with DHCP / late network | IMPLEMENTED_UNVERIFIED (high risk) | Binding to one explicit IPv4 (`director/main.py:66-74`, `224`) | Readiness wait / reconciliation / fallback | Containers fail to bind if the IP is missing or changed at boot | P0 | REL-04 |
| A8 | Director reconciles Docker state after restart | VERIFIED by design (stateless reads `docker ps/inspect` each call) | `director/main.py:325-334` | Reconciliation of hub tiles, definitions, MCP store | Stale tiles (observed duplicate port) | P0 | LIFE-04 |
| A9 | Recovery of interrupted Forge jobs | VERIFIED (mocked) | `backend/forge.py:116-120`, `test_resume_build_start_and_catalog_without_duplicates` | — | — | — | — |
| A10 | Recovery of interrupted recreate/release | **PARTIAL** | Rename-before-launch in `recreate` (`director/main.py:505-525`) and `release_forge` (`759-771`); orphans invisible (`SERVICE` regex) | Startup scan for `-alt-`/`-rollback` | Service disappears from UI after crash mid-operation | P0 | LIFE-03 |
| A11 | Graceful shutdown | PARTIAL | `start.sh:41` trap kills Director; uvicorn SIGTERM | Draining long ops, Windows Ctrl+C semantics | Partial operations | P2 | LIFE-03 |
| A12 | Hub failure isolation from apps | IMPLEMENTED_UNVERIFIED | Detached containers | Test | Low | P2 | ACC-07 |
| A13 | Behaviour when Docker down but hub up | VERIFIED (mocked) | `director/main.py:53-54` → 503 message | Diagnostics view | Low | P1 | OBS-01 |
| A14 | Start script safety | **BROKEN (unsafe)** | `start.ps1:52-62,68,77` force-kills *any* process listening on 8000/8765 | Ownership check | Kills unrelated software | P1 | REL-01 |

## B. Service lifecycle

| # | Capability | Status | Evidence | Missing | Risk | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B1 | Image discovery | IMPLEMENTED_UNVERIFIED | `director/main.py:311-322` | Non-Docker-Hub registries search | Low | P3 | — |
| B2 | Version selection, reproducibility | **PARTIAL** | Default tag `latest` (`InstallPanel.jsx:32,77`), no digest recorded, digests rejected (`composeFile.js:43`, `IMAGE` regex `director/main.py:32`) | Digest capture & pinning | Restore after disk loss pulls a different version | P1 | LIFE-06 |
| B3 | Configure env / secrets | VERIFIED (mocked) + real install test | env-file `director/main.py:233-245`; values in container config (`docker inspect`) | Secret store separate from container config | Secrets readable by anyone with Docker access | P2 | SEC-05 |
| B4 | Configure storage (named volumes) | VERIFIED (CI real-Docker test code) | `director/volumes.py`, `test_hub_to_director_real_service` | Bind mounts / host media paths by design absent | — | — | — |
| B5 | Volume permissions for non-root images | **IMPLEMENTED_UNVERIFIED (likely broken)** | `volume-nocopy` (`director/volumes.py:57`) → root-owned empty dir | Ownership init / UID option | Non-root apps crash-loop on first write | P1 | LIFE-05 |
| B6 | Install | VERIFIED (CI real-Docker test code) | `director/main.py:358-395` | Idempotency | — | — | — |
| B7 | Install idempotency / duplicate protection | **MISSING** | New UUID per request (`director/main.py:365`); UI offers "Erneut versuchen" after an error (`InstallPanel.jsx:157`) while the first request may have succeeded (`Director.jsx:103-107`) | Request ID | Duplicate containers | P0 | LIFE-02 |
| B8 | Interrupted install cleanup | PARTIAL | Only "created" containers removed (`director/main.py:201-207`); volumes kept (`docs/volume-backups.md:94`); definition written after run (`389-393`) | Orphan detection | Orphan volumes; service with volumes but no definition | P1 | LIFE-02 |
| B9 | Start / stop | VERIFIED (CI real-Docker test code) | `director/main.py:593-614` | — | — | — | — |
| B10 | Restart | MISSING | Only start/stop accepted (`director/main.py:587`) | Restart action | Low | P2 | LIFE-07 |
| B11 | Health / readiness | **PARTIAL** | Any HTTP status = reachable (`director/main.py:414-416`); Docker healthcheck ignored | Healthy/unhealthy/starting model | "Bereit" shown for a 500-error app | P1 | LIFE-07 |
| B12 | Update (new tag/version) | **MISSING** (Forge only) | No route; config recreate reuses `Config.Image` (`director/main.py:513`) | Update + rollback | Stuck on old/insecure versions or manual docker work | P1 | LIFE-06 |
| B13 | Recreate preserving config | VERIFIED (mocked) | `recreate` keeps port/volumes; consent for data outside volumes | Briefly *starts* a stopped service (`director/main.py:513,526-527`) | Side effects for stopped apps | P2 | LIFE-06 |
| B14 | Backup | VERIFIED (CI real-Docker test code) | offline tar + checksum | Schedule, retention, off-host, online mode | Backups lost with the disk | P0 | DATA-02 |
| B15 | Restore into running service | **MISSING** (copy works, activation impossible) | Restore creates `.restore-<gen>` volumes; `service_view` drops them (key regex) so a hand-recreated container fails `storage_issue` (`director/main.py:106-113`, `service_data.py:117-119`) | Activation step | **No verified restore path at all** | P0 | DATA-03 |
| B16 | Uninstall (keep/delete data) | **MISSING** | No delete route; UI removes tile only | Uninstall | Manual `docker rm` → stale tiles (observed), orphan definitions/volumes/MCP tokens | P0 | LIFE-01 |
| B17 | Concurrency control | PARTIAL | Global non-blocking `DATA_LOCK` (409) and `INSTALL_LOCK` (`service_data.py:128-136`, `director/main.py:36`) | Install not under DATA_LOCK; backup blocks all start/stop for hours | Operator confusion | P2 | LIFE-07 |
| B18 | External containers discovery/import | MISSING | Label filter only | Import / read-only listing | Unmanaged apps invisible | P2 | REG-02 |
| B19 | Multi-container apps / dependencies | MISSING (Forge-only Postgres) | README, `InstallPanel.jsx:153` | Dependency model | Most self-hosted apps with DB unsupported | P1 | LIFE-08 |

## C. Persistence and durability

| # | Capability | Status | Evidence | Missing | Risk | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | Data survives stop/start | VERIFIED (CI test code) | markers persist across stop/start | — | — | — | — |
| C2 | Data survives recreate | VERIFIED (mocked) for managed volumes; consent for others | `unsaved_data` | — | — | — | — |
| C3 | Data survives daemon restart / reboot | IMPLEMENTED_UNVERIFIED | Named volumes | Real test | — | P0 | ACC-12 |
| C4 | Platform state outside code tree | **MISSING** | All state + backups under repo `.local/` | Data dir | `git clean -xdf` or re-clone deletes catalog, settings, tokens, Forge sources, definitions **and backups** | P0 | DATA-01 |
| C5 | Complete platform backup | **PARTIAL** | CLI `--config` covers catalog, images, settings, `.env` only (`director/backups.py:27-35`) | `mcp.json`, Director definitions, Forge projects/state, Postgres secrets and data | Incomplete disaster recovery | P0 | DATA-02 |
| C6 | Postgres backup / restore | PARTIAL / MISSING restore | `forge_postgres.py:138-156`; restore only documented manually | Restore, cluster backup | Unverified DB recovery | P0 | DATA-04 |
| C7 | Off-host backup, retention, schedule | MISSING | Backups in `director/.local/backups`, no deletion API | All | Disk failure = total loss | P0 | DATA-02 |
| C8 | Crash-safe writes | PARTIAL | `os.replace` without `fsync` (`backend/main.py:83-87`, `settings.py:50-54`) | fsync + last-good copy | Corrupt/empty catalog after power loss → whole hub 500 (`backend/main.py:127-128`) | P2 | REL-05 |
| C9 | Schema versioning of state files | PARTIAL | Definitions/backups `version: 1`; catalog, settings, MCP store, Forge state unversioned | Versions + migrations | Painful upgrades | P2 | REG-01 |
| C10 | Disk-space handling | MISSING | No checks before pull/backup | Guard + display | Full disk breaks Docker and all apps | P1 | OBS-01 |
| C11 | Missing host mount writes to wrong place | NOT_APPLICABLE today | No bind mounts allowed | — (becomes relevant with shared media) | — | — | DATA-05 |
| C12 | Docker Desktop data loss on reset | Risk (by platform) | Volumes live in the Docker Desktop VM disk | Off-host backups | "Reset/Purge data" wipes all volumes | P0 | DATA-02 |

## D. Networking

| # | Capability | Status | Evidence | Missing | Risk | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | Browser → hub | IMPLEMENTED_UNVERIFIED (CI smoke test) | `0.0.0.0:8000` | TLS | Password in clear on LAN | P2 | SEC-03 |
| D2 | Browser → apps | IMPLEMENTED_UNVERIFIED | Published `<bind-ip>:<fixed port>` | Stable names, reverse proxy | IP change breaks all tiles | P1 | NET-02 |
| D3 | Stable addresses across recreate/reboot | VERIFIED (CI test: same port after stop/start) | labels `io.dkhub.host-port` | — | — | — | — |
| D4 | App → app | MISSING (only via LAN IP:port or default-bridge IPs) | No user-defined network for apps | Internal network with DNS | Hard-coded IPs, no isolation | P1 | NET-01 |
| D5 | Network isolation between apps | **MISSING** | Default bridge, inter-container traffic allowed | Per-app network | Third-party app can reach unpublished ports of others | P1 | NET-01 |
| D6 | Infrastructure not exposed | PARTIAL | Director on loopback ✓, Postgres unpublished ✓, hub on all interfaces | Bind hub to LAN only / firewall | — | P2 | SEC-03 |
| D7 | CORS / iframe | IMPLEMENTED_UNVERIFIED | No CORS middleware (same-origin only), iframes without `sandbox` (`AppCard.jsx:66`) | `sandbox` attributes | Top-navigation phishing from an embedded app | P2 | SEC-06 |
| D8 | WebSocket support | IMPLEMENTED_UNVERIFIED | Direct browser→app connections, no proxy | — | — | — | — |

## E. Registry

| # | Capability | Status | Evidence | Missing | Risk | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E1 | Canonical service registry | **PARTIAL (4 stores)** | Catalog tiles, Docker labels, definitions (only with volumes), `mcp.json` – linked only by ID convention `director-<hex>` ↔ `dkhub-<hex>` | One service record | Drift (observed) | P0 | LIFE-04 |
| E2 | Image digest, desired state, health in registry | MISSING | — | Fields | — | P1 | LIFE-04 |
| E3 | Capabilities / API endpoints / dependencies / AI needs | MISSING | `manifest` is free text for search | Manifest spec | No machine discovery | P1 | REG-01 |
| E4 | Self-declared vs approved vs verified capabilities | MISSING (MCP: self-declared only, heuristically classified) | `mcp_assistant.py:60-64` | Approval states | Trusting app claims | P1 | MCP-01 |
| E5 | Third-party apps without manifest | VERIFIED-by-design | Everything works without manifest | — | — | — | — |

## F. Shared data and interoperability

| # | Capability | Status | Evidence | Missing | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- |
| F1 | Shared storage | MISSING | Volumes are per service, no grant model | Shared media store | P1 | DATA-05 |
| F2 | Data catalog / dataset ownership / discovery | MISSING | — | Asset catalog | P1 | DATA-05 |
| F3 | Service identities / scoped tokens | MISSING | Only the Director token (hub↔Director) | Per-service identity | P1 | ID-01 |
| F4 | Access grants / denial of cross-service access | MISSING (and default bridge allows network access) | — | Grants + network isolation | P1 | DATA-05, NET-01 |
| F5 | Shared database | PARTIAL (Forge Postgres with per-project roles – VERIFIED by opt-in test code) | `forge_postgres.py:118-130`, test asserts no cross-DB CONNECT | Generalisation for any service | P1 | LIFE-08 |
| F6 | Cross-service events | MISSING | — | Simple webhook/outbox | P3 | EVT-01 |
| F7 | Provenance, lifecycle, schema versioning of datasets | MISSING | — | Asset metadata | P2 | DATA-05 |

## G. AI / DKAssistant

| # | Capability | Status | Evidence | Missing | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- |
| G1 | Knows installed apps (catalog) | VERIFIED (mocked provider) | catalog context `chat_ai.py:72-75` | — | — | — |
| G2 | Knows running/unhealthy services, logs, volumes, backups | **MISSING** | No platform tools | Platform read tools | P1 | AI-01 |
| G3 | Reads app data via MCP (read-only) | IMPLEMENTED_UNVERIFIED (uncommitted; fake server test) | `mcp_assistant.py` | Real server test | P1 | MCP-01 |
| G4 | Provider / model configuration | PARTIAL | Two hard-wired providers, free-text model names, keys plaintext (`settings.py:25-33`) | Model registry, capability info | P2 | AI-02 |
| G5 | Model access for other apps without key duplication | MISSING | — | AI gateway | P2 | AI-02 |
| G6 | Structured outputs | VERIFIED (mocked) | strict JSON schema in chat/plan/theme/analysis | — | — | — |
| G7 | Permission enforcement for actions | VERIFIED (mocked) | Jev picks intent only, browser resolves IDs; MCP read-only filter | Write confirmation flow | P1 | MCP-01 |
| G8 | Prompt-injection mitigation | PARTIAL | "data, not instructions" instructions; read-only tools; plain-text rendering (`AssistantMessages.jsx:59`) | Tool-description review, cross-app argument exfil limits | P2 | MCP-01 |
| G9 | Concurrency | PARTIAL | One global `AI_LOCK` (`chat_ai.py:14`), MCP chat can hold it for minutes | Per-feature limits | P2 | AI-02 |
| G10 | Conversation state | IMPLEMENTED (browser memory only, ≤6 turns sent) | `useAssistantChat.js:5,17` | Persistence (optional) | P3 | — |

## H. MCP

| # | Capability | Status | Evidence | Missing | Prio | Action |
| --- | --- | --- | --- | --- | --- | --- |
| H1 | Server registration | PARTIAL | Manual token per Director service, URL = `<bind-ip>:<port>/api/mcp` (`mcp_assistant.py:193-198`) | Non-Director/remote servers, manifest-driven | P1 | MCP-01 |
| H2 | Tool discovery | PARTIAL | Snapshot at connect, max 60 tools (`mcp_client.py:91-99`) | Refresh, change detection | P1 | MCP-01 |
| H3 | Namespacing / identity | PARTIAL | `a<index>__<tool>` per request (`mcp_assistant.py:132`) | Stable `service.tool` IDs | P1 | MCP-01 |
| H4 | Permissions | PARTIAL | Name-prefix + annotation heuristic | Admin per-tool approval | P1 | MCP-01 |
| H5 | Logging / audit | MISSING | Only returned `used` list | Audit log | P1 | OBS-02 |
| H6 | Timeouts / limits | IMPLEMENTED | 20 s per call, 1 MB, 12 calls, 12 k chars result | Long-running ops | P2 | MCP-01 |
| H7 | Token binding | IMPLEMENTED | Image string check before sending token (`mcp_assistant.py:276`); no redirects (`mcp_client.py:15-18`) | Breaks on every Forge release (tag changes) | P2 | MCP-01 |
| H8 | Exposure of MCP tools to other services | MISSING | — | Broker (later) | P3 | MCP-02 |
| H9 | Browser WebMCP | VERIFIED (unit + mocked e2e) | `webMcp.js`, `webMcp.test.js` | Real Chromium WebMCP run only in CI integration | — | — |

## I. Security

See `06-security-assessment.md`. Headline statuses: Docker access isolated to Director on loopback (IMPLEMENTED, good); **unauthenticated admin incl. Docker installs on the live host (`DKHUB_NO_AUTH=1`)** – P0; no brute-force protection – P1; plaintext secrets – P2; SSRF analyser allows loopback/private – P2.

## J. Observability

| # | Capability | Status | Evidence | Prio | Action |
| --- | --- | --- | --- | --- | --- |
| J1 | Container logs in UI | IMPLEMENTED_UNVERIFIED (mocked e2e) | `LogPanel.jsx`, `director/main.py:567-581` | — | — |
| J2 | Hub/Director logs persisted | MISSING (stdout of a terminal only) | `start.*` | P1 | OBS-01 |
| J3 | Lifecycle operation log | MISSING | — | P1 | OBS-02 |
| J4 | Restart count, last start, resources | MISSING in UI (RestartCount read internally only, `director/main.py:102`) | — | P1 | OBS-01 |
| J5 | Disk space, backup age, failed jobs, provider availability | MISSING | — | P1 | OBS-01 |
| J6 | State vocabulary (starting/degraded/unhealthy/failed) | PARTIAL | `serviceStatus.js:13-29` | P1 | LIFE-07 |
| J7 | Library tiles show service state | MISSING | `AppCard.jsx` has no service state | P2 | OBS-01 |

## K. Functional UX (correctness-relevant)

| # | Journey | Status | Problem | Prio | Action |
| --- | --- | --- | --- | --- | --- |
| K1 | Install | IMPLEMENTED | Retry may duplicate; `latest` default; nocopy explained only in docs | P0/P1 | LIFE-02, UX-01 |
| K2 | Remove service | MISSING | "Aus Bibliothek entfernen" suggests removal but the container keeps running | P0 | LIFE-01 |
| K3 | Restore | MISSING activation | UI ends with "Aktivierung erfolgt manuell" – no way to do it | P0 | DATA-03 |
| K4 | Autostart | PARTIAL | Only a hint for legacy services; no toggle | P1 | LIFE-04 |
| K5 | Configure AI / MCP | IMPLEMENTED | Separate password prompts per panel; confusing in NO_AUTH mode | P2 | SEC-01 |
| K6 | Shared data sources | MISSING | — | P1 | DATA-05 |

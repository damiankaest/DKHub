# 09 – Platform Readiness Report (executive summary)

Baseline: `main` @ `b815fc5` plus uncommitted MCP feature, audited 2026-11-27. Details and evidence in documents 01–08.

## 1. Overall readiness

Rating per area against explicit criteria (no percentages). **Met** = criterion satisfied with evidence; **Partly** = implemented but unverified or incomplete; **Not met** = missing or failing.

| Area | Criterion for "ready" | Rating | Key evidence |
| --- | --- | --- | --- |
| Boot reliability | Docker, Director, hub and autostart services come back after reboot without interaction | **Not met** | After the 2026-11-27 reboot nothing was running; no autostart for hub/Director (01 §4) |
| Lifecycle | Install, start, stop, restart, update, uninstall, recover interrupted ops via DKHub | **Partly** | Install/start/stop/config solid; uninstall, update, restart, crash recovery missing |
| Persistence | All platform and app state in known, protected locations, durable across recreate/reboot | **Partly** | Named volumes good; platform state and backups inside repo tree |
| Backup/restore | Scheduled, complete, off-host, **restore demonstrated** | **Not met** | Restored volumes cannot be activated; several stores not covered |
| Security | Privileged actions authenticated; Docker access isolated | **Partly** | Director isolation good; live host runs with `DKHUB_NO_AUTH=1` |
| Networking | Stable addresses, isolation, internal discovery | **Partly** | Fixed ports good; no isolation, no internal names, IP-bound |
| Registry | One canonical record per service, drift detected | **Not met** | Four stores, drift observed (two tiles on one port) |
| Interoperability | Discoverable datasets, grants, service identities | **Not met** | None exists |
| Assistant | Answers platform questions from live state | **Not met** | Catalog text only; read-only app MCP (uncommitted) |
| MCP ecosystem | Registry, approval, refresh, audit | **Partly** | Working server-side client for Director apps |
| Observability | Health, restarts, disk, backups, op log visible | **Partly** | Container logs only |
| Test evidence | Real-environment tests for boot, daemon restart, restore | **Not met** | Unit/mocked suites green (61 + 40 + 18 + 42); no real reboot/restore evidence |

## 2. Verdict for private homeserver use

**Not production-ready.** It is a well-engineered single-user prototype with good safety instincts, but it currently fails the most basic server requirement (unattended recovery after reboot) and cannot demonstrate a restore. Operating it today requires a person to start Docker and the hub after every reboot and to repair drift by hand.

## 3. Verified capabilities (evidence observed or real-Docker test code)

* Backend, Director, frontend unit/API suites and mocked e2e pass (this audit).
* Director install with fixed port, `unless-stopped`, named volumes, stop/start with stable port and data, port-conflict refusal, offline backup and restore *into new volumes* – asserted by real-Docker test code in CI (CI result not independently confirmed).
* Forge build/release/rollback and per-project Postgres isolation – asserted by opt-in real-Docker test code (not in CI).
* Docker access isolated to a loopback Director with a token; no bind mounts, privileged flags or docker.sock for apps.
* Conservative AI control design (intent-only Jev, schema-validated OpenAI output, read-only MCP, plain-text rendering).

## 4. Critical blockers

1. No unattended start of Docker (audit host), DKHub and DKDirector after reboot; start requires internet.
2. Restore cannot be applied to a service; backups incomplete and stored on the same disk inside the repo tree.
3. No uninstall and no canonical registry → drift (already present in the live catalog).
4. Crash during recreate/release makes a service disappear; install retries create duplicates.
5. Unauthenticated platform administration on the live configuration.

## 5. Remaining P0 tasks

SEC-01, REL-03, DATA-01, REL-01, REL-02, LIFE-04, LIFE-01, LIFE-02, LIFE-03, REL-04, DATA-03, DATA-04, DATA-02, ACC-RUN-1, ACC-RUN-2.

## 6. Remaining P1 tasks

LIFE-05, LIFE-06, LIFE-07, LIFE-08, OBS-01, OBS-02, TEST-01, UX-01, NET-01, ID-01, REG-01, DATA-05, AI-01, MCP-01.

## 7. Recommended implementation order

1. Quick safety wins: SEC-01, REL-03, TEST-01, DATA-01.
2. Boot: REL-01, REL-02 (decide Linux vs. Windows), first reboot evidence.
3. Lifecycle integrity: LIFE-04 → LIFE-03 → REL-04 → LIFE-02 → LIFE-01 → DATA-03.
4. Data safety: DATA-04 → DATA-02 → disaster-recovery drill.
5. Operations: LIFE-07, LIFE-05, OBS-01, OBS-02, LIFE-06, UX-01.
6. Ecosystem: NET-01 → REG-01 → ID-01 → DATA-05, AI-01, MCP-01, LIFE-08.

## 8. Real-world verification still required

On the actual homeserver (or a VM of the same OS), with operator approval and a fresh backup: ACC-02 boot, ACC-12 daemon restart, ACC-13 reboot with running/stopped/legacy/Forge services, ACC-14 kill, ACC-15 power loss, ACC-16 delayed network, ACC-23 backup → restore → activation, ACC-24 stopped stays stopped, ACC-25 phone access, ACC-31 unauthenticated access denied, plus a disaster-recovery drill on a second machine. Archive logs in `docs/audit/evidence/`.

## 9. Answers to the ten questions

| # | Question | Answer today |
| --- | --- | --- |
| 1 | Shut down and restart without data loss or manual recovery? | **Data:** probably yes for named volumes (unverified). **Recovery:** no – manual start of Docker and hub required (observed). |
| 2 | Reliable lifecycle management? | For install/start/stop/config yes; no uninstall/update/restart, not crash-safe, not idempotent. |
| 3 | Install new apps without repeated infrastructure work? | Single-container web apps yes; apps needing a DB, shared files, non-root volumes or other containers no. |
| 4 | Discover and securely share data? | No mechanism exists; network isolation also absent. |
| 5 | Assistant understands services, datasets, models, capabilities? | Only catalog names/descriptions and read-only data of connected apps. |
| 6 | New apps expose APIs/MCP to the ecosystem? | Partly: a Director app's MCP server can be connected manually for the assistant; no registry/manifest/identity. |
| 7 | Back up, restore, troubleshoot, recover? | Back up partly; restore not usable; troubleshooting via container logs only. |
| 8 | What prevents "technically complete"? | The P0 list in §5 plus the P1 ecosystem foundation (registry, identities, shared data, platform-aware assistant). |
| 9 | Order? | §7. |
| 10 | Evidence before declaring ready? | §8 scenarios passing on the target host, a successful DR drill, CI green including real-Docker Director and Forge jobs. |

## 10. Go / no-go for developing additional DKHub applications

* **No-go for ecosystem-integrated apps** (DKStudio, DKVideoDirector, DKCinema sharing media, platform API, assistant integration) until P0 is complete and REG-01, ID-01, NET-01 and DATA-05 define the contract – otherwise each app will invent its own integration that must be rewritten.
* **Conditional go for standalone apps** that only need one web port, `/health`, named volumes and optional read-only MCP tools (like LiftTrace/NutriTrace): they work today. Build them against the contract in 05 §7 (health endpoint, tolerant DB connection, read tools named `get_*/list_*`, data only under declared volume paths) so they can join the ecosystem later without changes. Do not store anything they cannot afford to lose until DATA-02/03 are done, or back it up with the app's own export.

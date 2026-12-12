# 04 – Reliability and Recovery

## 1. Boot behaviour today

| Stage | What happens now | Evidence | Status |
| --- | --- | --- | --- |
| Host boots | — | Audit host booted 2026-11-27 13:44 | — |
| Docker starts | **Not on the audit host.** Docker Desktop `AutoStart=False`; `com.docker.service` Manual/Stopped; daemon pipe missing ~10 min after boot. On Linux, depends on `systemctl is-enabled docker` (not checked: no Linux host available) | 01 §4 | BROKEN (Windows) / BLOCKED (Linux) |
| Managed containers start | Docker starts containers with `unless-stopped` that were not stopped manually. Legacy containers from the first Director version have **no restart policy** (`28d58b4`: `docker run -d` without `--restart`) | `director/main.py:220`, `ServiceCard.jsx:44` | IMPLEMENTED_UNVERIFIED |
| Port publishing | Each container binds `<BIND_IP>:<port>`. If the interface does not yet have that address (DHCP, Wi‑Fi, late network) or the address changed, publishing fails | `director/main.py:224` | Risk, unverified |
| DKDirector starts | **Never automatically.** Only `start.sh`/`start.ps1` start it, in the foreground session | `start.sh:39`, `start.ps1:80-82` | MISSING |
| DKHub starts | **Never automatically.** Start script additionally runs `pip install`, `npm ci`, `vite build` and aborts on any failure | `start.sh:28-31` | MISSING |
| Reconciliation | Director reads Docker live; hub tiles are only corrected when a service is started *through the hub* (`sync_tile`) | `backend/main.py:411-420` | PARTIAL |

**Answer to "Can I reboot the homeserver without manual recovery?" – No.** Today at least these manual steps are needed: start Docker Desktop, open a terminal, run `start.ps1`, then check legacy services.

## 2. Restart-policy semantics (what DKHub relies on)

`unless-stopped` (set for all services since commit `040359d`):

| Event | Effect |
| --- | --- |
| App process crashes | Docker restarts it with increasing back-off (state `restarting`, shown as "Startet nicht") |
| User clicks *Stoppen* in DKHub | `docker stop` → container marked as manually stopped → **stays stopped** after daemon restart / reboot |
| Daemon stop / host shutdown | Not a manual stop → container **is started again** when the daemon comes back |
| `docker rm` / recreate | Flag is lost with the container; the new container runs |
| Start fails at daemon start (e.g. bind address missing) | Docker logs the error; the container stays in `created`/`exited` and is **not retried** automatically (expected moby behaviour; must be verified on the target host, ACC-13) |
| Port blocked on start through DKHub | Director stops the container again (`director/main.py:610-613`), which also marks it manually stopped – correct |

DKHub therefore already distinguishes desired and observed state, but **only implicitly inside Docker**. The desired state is invisible in the UI, cannot be restored after a recreate, and nothing repairs a failed start at boot.

Side effect to fix: `recreate()` launches a *stopped* service (it runs) and stops it again (`director/main.py:513`, `526-527`), so a stopped app executes briefly on every settings change.

## 3. Target boot and recovery sequence

1. **Host** boots; network-online target reached (Linux: `network-online.target`; Windows: logon).
2. **Docker** starts (Linux: `systemctl enable --now docker`; Windows: Docker Desktop AutoStart + automatic logon).
3. **DKDirector** starts (systemd unit `After=docker.service network-online.target`, `Restart=always`). On startup it runs a **reconciler** (REL-04/LIFE-03):
   * wait until `docker info` succeeds (bounded retry, log each attempt);
   * for each service record with `desired_state=running` whose container is not running → `docker start`; if the bind IP is missing, wait and retry with back-off and report `waiting_for_network`;
   * detect `-alt-`/`-rollback` orphans and services whose name is missing → report, and restore the original name where safe;
   * verify volumes and definitions (`storage_issue`), report issues.
4. **DKHub** starts (`After=dkdirector.service`, `Restart=always`) from a **prebuilt** frontend and a pre-installed venv – no network required.
5. Hub reconciles tiles with service records (stale port, missing service, duplicate addresses) and shows them in a diagnostics view.
6. Readiness: hub marks a service *healthy* only after its health check (manifest path or Docker HEALTHCHECK) succeeds; dependent services wait for their dependencies' health (LIFE-08).

## 4. Dependency readiness

* Today: no dependency model. The Forge template connects to Postgres lazily per request (`backend/forge_template/backend/app.py:26-33`), so a Forge app tolerates a late Postgres – good pattern for future first-party apps.
* Third-party apps with DB dependencies are unsupported (`InstallPanel.jsx:153`).
* Target: dependencies declared in the service record (`depends_on: [postgres]`), Director starts dependencies first and waits for their health with a timeout; apps must still retry connections (document this in the app contract, see 05).

## 5. Persistence map (where state lives)

| Data | Location | Survives reboot | In any backup today | Notes |
| --- | --- | --- | --- | --- |
| Catalog (tiles) | `backend/.local/apps.json` (or `DKHUB_APPS_FILE`) | Yes | CLI `--config` | Inside repo tree |
| Tile images | `backend/.local/images/` | Yes | CLI `--config` | Unreferenced images never cleaned |
| Admin settings incl. API keys | `backend/.local/settings.json` | Yes | CLI `--config --include-secrets` | Plaintext |
| MCP tokens, profile | `backend/.local/mcp.json` | Yes | **No** | Plaintext |
| Forge projects (source code!) | `backend/.local/forge/projects/` | Yes | **No** | Not a git repo by default |
| Forge job state, build logs | `backend/.local/forge/state/` | Yes | **No** | |
| Service definitions | `director/.local/services/` | Yes | Embedded in API volume backups only | Only for services with volumes |
| Volume backups | `director/.local/backups/<svc>/<id>/` | Yes | — | **Same disk, inside repo tree** |
| Postgres project passwords | `director/.local/forge-postgres/<instance>/*.secret` | Yes | **No** | Loss = projects cannot log in |
| Postgres dumps | `director/.local/forge-postgres/<instance>/backups/` | Yes | — | Same disk |
| App data in managed volumes | Docker volumes `<svc>.<key>` | Yes (unverified) | Volume backup (offline) | In Docker Desktop VM disk on Windows |
| App data outside volumes / anonymous volumes | Container layer / anonymous volume | Until container removal | **No** | Recreate asks for consent |
| Shared Postgres data | Volume `dkforge-postgres-data` | Yes | Per-project `pg_dump` only, manual | |
| Container env incl. secrets | Docker container config | Yes | **No** (CLI docs: "store separately") | Needed to recreate a service after disk loss |
| `.env` | repo root | Yes | CLI `--config --include-secrets` | |
| Hub/Director logs | Terminal stdout | **No** | No | |
| Favourites, recents, tour | Browser `localStorage` | Per browser | No | Acceptable |

Dangerous defaults: everything above the line "App data" lives in the git working tree; `git clean -xdf`, re-cloning, or deleting the checkout destroys all platform state **and all backups**.

## 6. Backup assessment

| Criterion | Current | Required |
| --- | --- | --- |
| Consistency | Volumes: offline (service stopped) → application-consistent ✓. Postgres: `pg_dump` ✓. Config: no coordination with running hub | Keep offline mode; add scheduled stop-backup-start window; `pg_dump` per DB |
| Completeness | Missing MCP store, Forge projects/state, definitions of services without volumes, Postgres secrets, container env, image digests | Full platform bundle (DATA-02) |
| Location | Same disk | Off-host copy (NAS/USB/restic) |
| Schedule / retention | None, manual; no deletion | Daily schedule, keep N daily / M weekly, deletion API |
| Encryption | None | Encrypt off-host copies (restic/age) |
| Restore | Volumes copied to new volumes, **cannot be activated**; Postgres no tooling | Activation + tested restore (DATA-03/04) |
| Verification | Real-Docker test proves copy fidelity (content, symlink, mode, UID/GID) | Periodic restore drill |

**A backup is not verified until a restore has been demonstrated – today no restore into a running service is possible with DKHub tooling.**

## 7. Disaster recovery (complete host disk failure)

Target procedure (after DATA-01/02 are implemented):

1. Install OS, Docker Engine (enable at boot), DKHub release (prebuilt) and systemd units.
2. Restore `DKHUB_DATA_DIR` from the off-host backup (catalog, settings, MCP store, service records, Forge projects, Postgres secrets).
3. Pull images **by recorded digest** (requires LIFE-06/LIFE-04).
4. `dkdirector restore-platform <bundle>`: recreate volumes from archives, recreate containers from service records (env from the encrypted bundle), restore Postgres dumps.
5. Start Director (reconciler brings services to their desired state), start hub, run diagnostics.
6. Acceptance: ACC-20 (backup/restore), ACC-05 (reboot) on the new host.

Today this is **not possible**: env/secrets and digests are not backed up, several state files are not covered, and restored volumes cannot be attached.

## 8. Operational runbook (current system, interim)

> All commands are read-only unless marked **(changes state)**. Run state-changing steps only after a fresh backup.

### 8.1 After a reboot (Windows host, today)
1. Start Docker Desktop and wait until `docker info` succeeds.
2. `docker ps -a --filter label=io.dkhub.director=managed --format "{{.Names}} {{.Status}} {{.Ports}}"` – every service you expect to run should be `Up`.
3. Run `.\start.ps1` in the repo root (requires internet for `npm ci` today). Note: it kills any process on ports 8000/8765.
4. Open *Dienste* → *Aktualisieren*. For each "Älterer Dienst" hint: the service has no autostart and must be started manually after every reboot until it is reinstalled.
5. Check that tiles marked "zeigt noch auf eine alte Adresse" are updated (*Adresse aktualisieren*).

### 8.2 Bind IP changed (router gave a new address)
1. Set a DHCP reservation for the server in the router (recommended permanent fix).
2. Otherwise **(changes state)**: update `DKDIRECTOR_BIND_IP` in `.env`, restart via `start.ps1`. Existing containers keep their old published IP; they must be recreated (open *Einstellungen ändern* → *Speichern und neu starten* per service, which recreates with the new IP), then *Adresse aktualisieren*.

### 8.3 Service vanished after a crash during a settings change or Forge release
1. `docker ps -a --filter label=io.dkhub.director=managed --format "{{.Names}} {{.Status}}"` and look for `dkhub-<id>-alt-<hex>` or `dkhub-<id>-rollback` without a matching `dkhub-<id>`.
2. **(changes state)** `docker rename dkhub-<id>-alt-<hex> dkhub-<id>` (or `-rollback`), then start it in DKHub.

### 8.4 Stale or duplicate tiles (e.g. two tiles on one port)
1. Compare tile addresses (*Dienste* list or `backend/.local/apps.json`) with `docker ps` ports.
2. Remove the tile whose service no longer exists via *Aus Bibliothek entfernen*. Also remove its entry from `mcp.json` (*Trennen*) and delete its orphan definition in `director/.local/services/` if present.

### 8.5 Activating a restored volume backup (interim, untested – see DATA-03)
DKHub cannot attach `.restore-<gen>` volumes. Interim approach that keeps the stored mount mapping intact:
1. Stop the service in DKHub; create a fresh backup of the current state first.
2. **(changes state, destructive for current data)** For each key:
   `docker run --rm --network none -v <svc>.<key>.restore-<gen>:/from:ro -v <svc>.<key>:/to alpine:3.22 sh -ec 'find /to -mindepth 1 -delete; cp -a /from/. /to/'`
3. Start the service, verify the data, then remove the restore volumes when no longer needed.
This procedure has **not** been executed in this audit and must be validated on a test service before use.

### 8.6 Corrupt catalog (`/api/apps` returns 500)
1. Stop the hub. Validate `backend/.local/apps.json` with `python -m json.tool`.
2. Restore the last CLI config backup (`python -m director.backup_cli --root <tmp> restore <bundle>`) into a temporary root and copy `apps.json` back.

### 8.7 Disk full
Check `docker system df` and free space on the Docker data disk; old Forge image tags and `-alt-` containers are kept forever and can be removed manually after review (`docker image ls dkforge/*`).

## 9. Example units for the recommended Linux setup (REL-01, not yet implemented)

```ini
# /etc/systemd/system/dkdirector.service
[Unit]
Description=DKDirector
After=docker.service network-online.target
Wants=network-online.target
Requires=docker.service

[Service]
User=dkhub
EnvironmentFile=/etc/dkhub/dkhub.env          # contains DKDIRECTOR_TOKEN (0600), BIND_IP, data dirs
WorkingDirectory=/opt/dkhub
ExecStart=/opt/dkhub/backend/.venv/bin/python -m uvicorn director.main:app --host 127.0.0.1 --port 8765
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/dkhub.service
[Unit]
Description=DKHub
After=dkdirector.service network-online.target
Wants=dkdirector.service network-online.target

[Service]
User=dkhub
EnvironmentFile=/etc/dkhub/dkhub.env
WorkingDirectory=/opt/dkhub/backend
ExecStart=/opt/dkhub/backend/.venv/bin/python -m uvicorn main:app --host <LAN-IP or 0.0.0.0> --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

The user `dkhub` needs Docker access (group `docker`), which is root-equivalent; keep the hub process unprivileged if possible by running the two units as different users (only Director in group `docker`). The token must then be persisted in the env file instead of being generated per start.

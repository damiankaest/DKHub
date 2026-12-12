# 03 – Architecture Assessment

Sections 1–4 describe **what exists**. Sections 5–7 are **recommendations**.

## 1. Current architecture (as implemented)

```mermaid
flowchart LR
  subgraph LAN["Home network"]
    B["Browser (desktop, phone, TV)"]
  end
  subgraph Host["Single host (manually started processes)"]
    direction TB
    Hub["DKHub backend\nFastAPI 0.0.0.0:8000\nserves frontend/dist"]
    Dir["DKDirector\nFastAPI 127.0.0.1:8765\nX-Director-Token"]
    subgraph Files["JSON state in repo tree (.local, gitignored)"]
      Cat["backend/.local/apps.json\n(catalog / tiles)"]
      Set["settings.json\n(API keys, theme)"]
      Mcp["mcp.json\n(MCP tokens, tool snapshot)"]
      Forge["forge/ projects + state"]
      Def["director/.local/services/*.json\n(only services with volumes)"]
      Bak["director/.local/backups\n(+ forge-postgres secrets, dumps)"]
    end
    subgraph Docker["Docker Engine / Docker Desktop VM"]
      direction TB
      A1["App containers\n(default bridge, published on BIND_IP:20000-29999,\nrestart unless-stopped)"]
      PG["dkforge-postgres\n(private network, no host port)"]
      F1["Forge app containers"]
      V["Named volumes\n<svc>.<key>, <svc>.<key>.restore-<gen>"]
    end
  end
  Ext["TypeSafe Jev, OpenAI"]
  B -- "HTTP :8000, X-DKHub-Admin" --> Hub
  B -- "HTTP BIND_IP:port (iframe/tab)" --> A1
  B -. "WebMCP document.modelContext (hub tools)" .- B
  Hub --> Files
  Dir --> Def
  Dir --> Bak
  Hub -- "HTTP + token" --> Dir
  Dir -- "docker CLI (subprocess)" --> Docker
  Hub -- "MCP Streamable HTTP + bearer" --> A1
  Hub --> Ext
  F1 --- PG
```

### Component responsibilities

| Component | Owns | Depends on |
| --- | --- | --- |
| DKHub backend | Catalog, admin auth, AI calls, MCP client, Forge jobs, static UI, Director proxy | Director (optional), files, providers |
| DKDirector | All Docker mutations, ports, volumes, backups, Forge runtime, shared Postgres | `docker` CLI, Docker daemon, `alpine:3.22` helper image locally present, `postgres:16-alpine` locally present |
| Docker | Actual runtime state, restart policy, "manually stopped" flag | Host boot / Docker Desktop autostart |
| Frontend | All UX; WebMCP registration; favourites/recent in localStorage | Hub API |

## 2. Strengths (keep these)

1. **Clear privilege boundary.** Only DKDirector touches Docker; it listens on loopback with a per-start random token (`director/main.py:42-45`, `start.sh:37`). The hub is not Docker-privileged.
2. **Narrow Docker surface.** No user-supplied Docker flags, no bind mounts, no `--privileged`, no capabilities; generated container names; env passed through a temp file, not the process list (`director/main.py:217-245`). This is a good basis for running third-party images.
3. **Docker is the source of truth for runtime state.** The Director keeps no cache of container state, so a Director restart cannot desynchronise runtime state (`director/main.py:325-334`).
4. **Fixed host ports recorded as labels**, so addresses survive stop/start and Docker Desktop's hidden bindings (`director/main.py:77-83`, `220-224`).
5. **Careful failure handling in several places:** port-conflict retries, rollback of a failed recreate, Forge container rollback, resumable Forge jobs, offline-consistent backups with checksums, restore that never overwrites existing data.
6. **AI safety design is conservative:** Jev chooses an intent, never a URL or ID; the browser resolves catalog IDs; OpenAI output is schema-constrained; MCP chat offers read-only tools only; replies are rendered as plain text.
7. **Tests exist at several levels**, including real-Docker tests in CI for the Director.

## 3. Weaknesses and technical debt

| # | Weakness | Evidence | Consequence |
| --- | --- | --- | --- |
| W1 | **No process supervision.** Hub and Director are terminal processes; start scripts rebuild the frontend and reinstall dependencies on every start. | `start.sh:28-31`, `start.ps1:41-50` | Not reboot-safe; start depends on network; long cold starts. |
| W2 | **Fragmented registry.** Four stores (tiles, labels, definitions, MCP store) joined by an ID naming convention; definitions only exist for services with volumes. | `backend/main.py:343-366`, `director/main.py:389-393`, `backend/mcp_assistant.py:34-57` | Drift that nothing repairs (observed: two tiles on one port, six services without definition). |
| W3 | **Incomplete lifecycle.** No uninstall, update, restart, restore activation, or import. | 02 §B | Users fall back to manual Docker commands, which creates further drift. |
| W4 | **Rename-then-launch operations are not crash-safe.** | `director/main.py:505-525`, `759-771` | A crash leaves only an invisible `-alt-`/`-rollback` container; the service disappears from the UI. |
| W5 | **Platform state lives inside the source checkout.** | `.gitignore:9`, `config_paths` in `director/backups.py:27-35` | One `git clean -xdf` removes all state *and* all backups. |
| W6 | **Health = "answers HTTP at all".** | `director/main.py:414-416` | "Bereit" for broken apps; no basis for dependency readiness. |
| W7 | **No internal network model.** Apps sit on the default bridge and are reachable from each other by IP; no DNS names. | `launch_service` has no `--network` for normal apps | Neither isolation nor discovery. |
| W8 | **Bind to one explicit LAN IPv4.** | `director/main.py:66-74` | Fragile with DHCP and early boot; every tile embeds the IP. |
| W9 | **Single global locks.** `DATA_LOCK` (non-blocking, 409) covers backup, start/stop, config, Forge; `AI_LOCK` covers all OpenAI features. | `director/service_data.py:128-136`, `backend/chat_ai.py:14` | A 2-hour backup blocks every start/stop; one MCP chat blocks theme/analysis. |
| W10 | **CLI-driven Docker integration** parses CLI output and stderr strings for error classification. | `director/main.py:39,62-63` | Brittle across Docker versions/locales; acceptable for now, but keep stderr matching under test. |
| W11 | **Assistant knows only catalog text.** | `backend/chat_ai.py:72-75` | Cannot answer platform questions (running, unhealthy, data location). |
| W12 | **No platform data model for interoperability** (assets, grants, identities). | — | Every future app integration would be bespoke. |
| W13 | **Unpinned transitive Python dependencies** (only fastapi/uvicorn pinned). | `backend/requirements.txt` | Non-reproducible installs; a reinstall at boot can change Starlette/Pydantic. |

## 4. Coupling and failure modes (current)

| Failure | Current behaviour | Verdict |
| --- | --- | --- |
| Hub process dies | Apps keep running; tiles unreachable via hub; nothing restarts the hub | Not acceptable for a server |
| Director dies | Hub shows "DKDirector ist nicht erreichbar"; apps keep running | Acceptable, but no restart |
| Docker daemon down | Director returns 503 with a readable message | Acceptable |
| Host reboot | Hub and Director do not start; Docker Desktop does not start on the audit host | **Fails today** |
| IP address changed | Containers bound to the old IP fail to publish; tiles point to old IP; `sync_tile` only fixes tiles on start via hub | Manual recovery |
| Catalog JSON corrupt | `/api/apps` and every admin write return 500; deep links fail | No self-healing |
| Crash during recreate/release | Service vanishes from list; old container renamed | Manual `docker rename` |
| Container removed outside DKHub | Tile, definition, MCP token remain; port may be reused by another service | Observed in live catalog |
| Restore requested | Data copied to new volumes; cannot be attached | Restore unusable |

## 5. Options for the main architectural decisions (recommendation in bold)

### 5.1 Process model for DKHub and DKDirector
| Option | Pros | Cons |
| --- | --- | --- |
| **A. Host services (systemd units on Linux; Task Scheduler/NSSM on Windows), prebuilt frontend, pinned venv** | Smallest change, keeps Director on loopback and the docker CLI, simple logs via journald | Separate installation step |
| B. Containerise hub + Director with docker.sock mounted into Director | Uniform with apps, restart policy for free | docker.sock in a container is root-equivalent; Forge source paths and build contexts need host mounts; larger change |
| C. Keep scripts | None | Not reboot-safe |

Recommendation: **A** now; B can be revisited later.

### 5.2 Host platform
Docker Desktop on Windows Home only starts after an interactive user logon, and its VM disk holds all volumes. **For the production homeserver, prefer Linux with Docker Engine (`systemctl enable docker`)**. If Windows stays, required are: Docker Desktop autostart, automatic logon (or accepted manual logon), a logon task for DKHub, and off-host backups of volumes.

### 5.3 Desired vs. observed state
| Option | Pros | Cons |
| --- | --- | --- |
| Rely only on Docker `unless-stopped` | Already works for normal cases | Not visible/editable; no recovery from failed starts at boot; not portable when recreating containers by hand |
| **Store `desired_state` (running/stopped) and `autostart` in the service record, keep `unless-stopped`, add a Director startup reconciler** | Explicit, survives recreate/restore, repairs failed boot binds | Small amount of new code |

### 5.4 Registry
**One service record per service in the Director data dir (extend the existing definition v1 → v2 for all services)**, with the catalog tile as a derived view. Optional app manifest declared by image label or `/.well-known/dkhub.json`. Third-party apps continue to work without it.

### 5.5 Interoperability
| Option | Use for |
| --- | --- |
| **Shared media volume with per-owner folders + read-only grants** | Large files (video, images) – no copies, no HTTP streaming between apps |
| **Asset catalog in DKHub (small SQLite) with owner, path, type, provenance** | Discovery and references across apps |
| **App APIs / MCP tools** | Queries and actions on app-owned data |
| Shared database across apps | Only for infrastructure (one Postgres server, one DB + role per app); never shared schemas |
| Event bus | Later (P3); start with polling/catalog timestamps |

## 6. Target architecture (recommendation)

```mermaid
flowchart TB
  subgraph Clients
    B["Browser"]
  end
  subgraph Host["Linux host (systemd)"]
    direction TB
    RP["Reverse proxy (optional, P2)\nhub.dkhub.lan, <app>.dkhub.lan, TLS"]
    Hub["DKHub (systemd)\nUI, auth/sessions, registry API,\nasset catalog, AI gateway, MCP broker,\nplatform MCP tools, diagnostics"]
    Dir["DKDirector (systemd, loopback)\nlifecycle ops, reconciler,\nbackups, op log"]
    Data[("DKHUB_DATA_DIR /srv/dkhub\nservice records, catalog, settings,\nasset db, op log, backups staging")]
    subgraph Docker["Docker Engine (enabled at boot)"]
      direction TB
      N1(["dkhub-apps network\n(opt-in, DNS aliases)"])
      S1["DKVideoDirector"]
      S2["DKStudio"]
      S3["DKCinema"]
      T["Third-party app\n(isolated network)"]
      PG["Platform Postgres\n(one DB/role per app)"]
      MV[("dkhub-media volume\n/<owner>/... rw for owner,\nro grants for consumers")]
    end
    Off[("Off-host backup target\n(NAS / USB / restic repo)")]
  end
  B --> RP --> Hub
  RP --> S1 & S2 & S3 & T
  Hub <--> Data
  Hub -- token --> Dir
  Dir --> Docker
  Dir --> Off
  S1 & S2 & S3 --- N1
  S1 & S2 & S3 -- "service token: registry, assets, AI, MCP" --> Hub
  S1 -- rw --> MV
  S2 -- "ro + rw exports" --> MV
  S3 -- ro --> MV
  S1 & S2 --- PG
```

Key properties of the target:
* Boot: Docker → Director (reconcile) → Hub, all supervised; no network needed to start.
* One service record per service; tiles derived; Director repairs drift on start.
* Apps are isolated by default; joining `dkhub-apps` or getting a media grant is an explicit, recorded admin decision.
* Each managed app receives a **service identity** (token) to call the hub's registry, asset catalog, AI gateway and MCP broker.

## 7. Maintainability concerns

* German user-facing strings are hard-coded in Python and JS; error classification in the frontend matches backend English texts by regex (`BackupPanel.jsx:9-26`). Prefer error codes in API responses.
* `backend/main.py` mixes catalog, proxy, settings and static serving (570 lines) – split the Director proxy into its own router when adding lifecycle endpoints.
* No linter or type checker is configured; add `ruff` and a minimal ESLint config to CI (cheap).
* Real-Docker Forge test is not in CI; MCP feature not yet committed or CI-tested.

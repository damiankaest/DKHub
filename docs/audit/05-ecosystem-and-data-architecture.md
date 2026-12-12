# 05 – Ecosystem and Data Architecture (recommendation)

Everything in this document is a **proposal**. Existing building blocks that it reuses are marked *(exists)*.

Design principles

1. Apps own their data. Others get **explicit, recorded, revocable** access – never another app's DB credentials or whole volume.
2. Bulk files move through a **shared volume with grants**, not through HTTP or MCP.
3. Queries and actions go through **app APIs or MCP tools**; DKHub only brokers identity, discovery and permission.
4. Third-party apps keep working with zero DKHub-specific code; first-party apps opt into a small contract.
5. One host, one Docker engine, JSON/SQLite – no message brokers, service mesh or Kubernetes.

## 1. Service record (canonical registry entry)

Extends the existing Director definition v1 *(exists, `director/service_data.py:54-60`)* to **every** service and makes the catalog tile a derived view.

```json
{
  "version": 2,
  "id": "dkhub-<32 hex>",
  "name": "DKStudio",
  "kind": "docker",                       
  "image": {"ref": "ghcr.io/dk/dkstudio:1.4.2", "digest": "sha256:…", "previous": [{"ref": "…", "digest": "…"}]},
  "runtime": {"container_port": 8000, "host_ip": "<LAN-IP>", "host_port": 21234,
              "networks": ["dkhub-apps"], "aliases": ["dkstudio"]},
  "desired_state": "running",            
  "autostart": true,
  "env": {"keys": ["TZ", "JWT_SECRET"], "secret_keys": ["JWT_SECRET"]},
  "volumes": [{"key": "db", "target": "/data/db", "generation": ""}],
  "grants": [{"dataset": "media:dkvideodirector/raw", "mode": "ro", "target": "/media/raw"}],
  "depends_on": ["platform-postgres"],
  "health": {"type": "http", "path": "/health", "expect": 200},
  "manifest": {"source": "label", "version": 1, "approved_at": "2026-12-01T10:00:00Z"},
  "mcp": {"path": "/api/mcp", "approved_tools": ["dkstudio.search_projects"], "token_ref": "secret:…"},
  "identity": {"token_ref": "secret:…", "scopes": ["assets:read", "assets:write:dkstudio", "ai:responses"]},
  "backup": {"mode": "offline", "schedule": "daily"},
  "created_at": "…", "updated_at": "…"
}
```

* Observed state (`state`, health, restart count, published port) is **never stored**; it is read from Docker on demand *(exists)*.
* Secrets are stored separately (encrypted file or OS keyring), referenced by `token_ref`.
* Legacy services without a record get one generated from `docker inspect` on first reconcile (LIFE-04).

## 2. App manifest v1 (optional, for first-party apps)

Declared as an image label `io.dkhub.manifest` (base64 JSON) **or** served at `GET /.well-known/dkhub.json`. DKHub reads it at install, shows it, and the admin approves it. Unapproved claims are never used.

```json
{
  "manifest_version": 1,
  "app": {"id": "dkstudio", "name": "DKStudio", "version": "1.4.2", "description": "Video editing"},
  "web": {"port": 8000, "health": "/health", "embed": true},
  "storage": [{"key": "db", "target": "/data/db", "purpose": "SQLite"}],
  "env": [{"key": "JWT_SECRET", "secret": true, "generate": true, "required": true}],
  "datasets": {
    "provides": [{"id": "exports", "kind": "media", "path": "/media/out/dkstudio", "schema": "dkhub.video/1"}],
    "consumes": [{"kind": "media", "schema": "dkhub.video/1", "mode": "ro", "target": "/media/in"}]
  },
  "mcp": {"path": "/api/mcp", "tools_hint": ["search_projects", "render_project"]},
  "requires": {"postgres": false, "ai": ["text", "vision"]},
  "platform_api": ["assets:write", "ai:responses"]
}
```

The existing curated recipes *(exists, `director/recipes.py`)* become "manifests written by DKHub for apps that ship none" – same format, source `recipe`.

Capability trust levels (stored per item): **declared** (manifest/recipe) → **approved** (admin confirmed at install or later) → **verified** (runtime check succeeded: health OK, MCP `tools/list` matched, dataset path exists). Only approved items are used; verified is shown in diagnostics.

## 3. Service identity

* At install, Director generates a per-service token, stores it in the secret store, and injects `DKHUB_URL`, `DKHUB_SERVICE_ID` and `DKHUB_SERVICE_TOKEN` as env (only for services whose manifest requests `platform_api`, never for third-party apps by default).
* Apps call the hub at an **internal address** (`http://dkhub:8000` on the `dkhub-apps` network, or the host IP until NET-01 exists) with `Authorization: Bearer`.
* Scopes are the approved `platform_api` entries; the hub enforces them per request. Rotation = recreate with a new token.

## 4. Shared data model

### 4.1 Storage layout
* One Docker volume **`dkhub-media`** *(new)* managed by Director, with folder per owner: `/<owner-app-id>/<dataset>/…`.
* The owner gets its subfolder **read-write** mounted (`--mount type=volume,src=dkhub-media,dst=/media/out/<owner>,volume-subpath=<owner>`; requires Docker ≥ 26 for `volume-subpath` – verify on the target engine, otherwise use one volume per dataset).
* A consumer gets a **read-only** mount of exactly the granted subfolder.
* Grants are recorded in the service record; adding/removing a grant recreates the consumer container (existing recreate path *(exists)*).
* Large files are never copied between apps; derived files are written by the deriving app into its own folder.

### 4.2 Asset catalog (platform metadata)
Small SQLite DB in `DKHUB_DATA_DIR/assets.sqlite`, owned by the hub:

| Table | Columns |
| --- | --- |
| `datasets` | id (`media:dkvideodirector/raw`), owner_service, kind, schema, path, description, created_at |
| `assets` | id (ULID), dataset_id, relative_path, media_type, size, sha256 (optional), title, created_at, created_by_service |
| `asset_links` | from_asset, to_asset, relation (`derived_from`, `part_of`, `rendered_from`), created_by_service |
| `projects` | id, owner_service, title, external_ref |
| `grants` | dataset_id, consumer_service, mode, approved_by, approved_at |

API (service token or admin): `POST /api/platform/assets` (owner only, dataset must be its own), `GET /api/platform/assets?dataset=&q=` (owner or grantee), `POST /api/platform/links`, `GET /api/platform/datasets` (all metadata visible, contents only with grant), `POST /api/platform/grants/requests` (app asks; admin approves in UI).

The catalog stores **references and metadata only**; the file stays in the owner's folder. Provenance = `asset_links` + `created_by_service`.

### 4.3 What goes where

| Need | Mechanism |
| --- | --- |
| Video files, images, renders | `dkhub-media` volume + grants |
| "Which assets exist / belong together" | Asset catalog |
| App-internal records (cuts, workouts, todos) | App's own DB, exposed via its API / MCP read tools |
| Relational DB for an app | Platform Postgres, one DB + role per app *(exists for Forge, generalise – LIFE-08)* |
| Notifications between apps | P3: hub webhook fan-out on asset creation (`POST` to subscribed services); until then consumers poll `GET /assets?since=` |
| Temporary/derived caches | App's own volume, not registered |

## 5. Networking for apps

* **Default:** each service on its own user-defined bridge network (isolated from others; replaces the default bridge where ICC is allowed).
* **Opt-in:** first-party services that need each other join `dkhub-apps` with a DNS alias = app id. The hub itself is reachable there as `dkhub` through a small published-on-network listener or the host gateway (`host.docker.internal`/`host-gateway`).
* User-facing URLs stay `http://<host>:<port>` until a reverse proxy (P2) provides `http(s)://<app>.dkhub.lan`.
* Databases and MCP endpoints are never published on the LAN; MCP is reached by the hub over the internal network once NET-01 exists (today over the published port).

## 6. AI model discovery and gateway

* **Model registry** in hub settings: providers (`openai`, `typesafe`, later local Ollama), models with capabilities (`text`, `vision`, `tools`, `json_schema`), default per capability. Keys stay in the hub *(exists: `settings.py`)*.
* **AI gateway** `POST /api/platform/ai/responses` for services with scope `ai:responses`: the hub forwards to the configured provider, adds the key, enforces per-service rate limits and logs usage (no prompt logging by default). Apps declare needed capabilities in the manifest; the hub maps them to models.
* Rationale: avoids copying the OpenAI key into every container env (where `docker inspect` reveals it) and lets one setting switch models for all apps. For a homeserver this is a thin proxy, not a full gateway product.

## 7. MCP capability architecture

* **Registry (hub):** per service `mcp.path`, token ref, last `tools/list` snapshot with hash, per tool `state ∈ {declared, approved, denied}` and `kind ∈ {read, write, destructive}` (admin decides; the name/annotation heuristic *(exists, `mcp_assistant.py:60-64`)* only proposes).
* **Namespacing:** stable IDs `<app-id>.<tool>`; model-facing names derived deterministically.
* **Refresh:** on service start/update and on demand; changed tool descriptions or schemas reset approval to `declared` (prevents silent capability changes and description-based injection drift).
* **Execution:** hub is the broker for the assistant *(exists)*. Write/destructive tools require an explicit confirmation card in the chat with the exact arguments before execution. Every call is written to the operation log (OBS-02) with service, tool, duration, outcome (no result payloads).
* **Platform MCP tools (hub-provided, read-only):** `dkhub.list_services`, `dkhub.service_status`, `dkhub.service_logs_summary`, `dkhub.list_datasets`, `dkhub.find_assets`, `dkhub.list_models`, `dkhub.list_tools`, `dkhub.backup_status`. These let the assistant answer platform questions from live data instead of hard-coded prompts (AI-01).
* **Long-running work** (render a video): the app returns a job id from a write tool; a read tool `get_job` reports progress. MCP is not used for file transfer.
* **Other services calling MCP tools of other services:** not needed initially; if required later, go through the hub broker with the caller's service identity and a grant (P3, MCP-02).

### Smallest viable integration contract for a new first-party app
1. Serve the web UI on one port; `GET /health` returns 200 when ready; tolerate dependencies being unavailable at start.
2. Ship `io.dkhub.manifest` (§2) declaring storage, env, datasets, MCP path and platform scopes.
3. Write shared files only under the mounted own folder; register them via `POST /api/platform/assets`.
4. Expose read tools as `get_*/list_*/search_*` with `readOnlyHint: true`; mark writes `readOnlyHint: false`.
5. Use `DKHUB_SERVICE_TOKEN` for platform calls; never expect other apps' credentials.

A ~150-line Python and JS helper ("dkhub-sdk") wrapping health, asset registration, AI gateway and token handling is sufficient; it can live in the Forge template so every generated app gets it.

## 8. Concrete cross-service workflows

### 8.1 DKVideoDirector → DKStudio → DKCinema
1. **Install DKVideoDirector.** Manifest provides dataset `raw` at `/media/out/dkvideodirector`. Director mounts `dkhub-media/dkvideodirector` rw. Record + dataset `media:dkvideodirector/raw` created.
2. **Shooting mission uploads a clip.** VideoDirector writes `/media/out/dkvideodirector/raw/2026-12-03/clip01.mp4` and calls `POST /api/platform/assets {dataset:"media:dkvideodirector/raw", relative_path:"2026-12-03/clip01.mp4", media_type:"video/mp4", title:"Küche Tag 1"}` and `POST /api/platform/projects` for the mission.
3. **Install DKStudio.** Manifest consumes `dkhub.video/1`. Hub shows matching datasets; admin grants `media:dkvideodirector/raw` (ro). Director recreates DKStudio with mount `/media/in/dkvideodirector` ro.
4. **DKStudio lists available footage** via `GET /api/platform/assets?schema=dkhub.video/1` (only granted datasets returned), opens the files directly from its ro mount (no copy), renders to `/media/out/dkstudio/exports/kitchen-final.mp4`, registers the asset and a link `rendered_from` → the clip assets.
5. **DKCinema** is granted `media:dkstudio/exports` (ro) and indexes new assets (`GET /assets?dataset=…&since=`), streaming from its ro mount.
6. **Denied access:** DKCoach has no grant → `GET /assets?dataset=media:dkvideodirector/raw` returns 403; it has no mount; it is not on the network of the others.

### 8.2 Assistant questions
* "Wo liegt das fertige Küchenvideo?" → `dkhub.find_assets(q="Küche")` → asset in `media:dkstudio/exports`, owner DKStudio, consumers DKCinema; derived from 12 clips of DKVideoDirector project "Küche".
* "Warum ist NutriTrace rot?" → `dkhub.service_status` (restarting, 14 restarts) + `dkhub.service_logs_summary` (last error lines) → answer with cause and the manual next step.
* "Welche Modelle gibt es?" → `dkhub.list_models`.

### 8.3 Newly installed service discovers data
At install the hub compares the manifest's `consumes` with existing datasets, shows candidates with owner and size, and records approved grants. Later requests come from the app via `POST /api/platform/grants/requests` and appear as a pending item in the hub.

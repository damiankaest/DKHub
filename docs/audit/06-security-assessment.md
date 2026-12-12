# 06 – Security Assessment

Deployment model assumed: one private host in a home LAN, a handful of trusted users, no port forwarding to the internet, first-party apps plus selected third-party images. Severity reflects this model.

## 1. Trust boundaries

| Boundary | Control today |
| --- | --- |
| LAN client → hub admin API | Shared password per request + `Origin` check; **disabled entirely with `DKHUB_NO_AUTH=1` (active on the audit host)** |
| Hub → Director | Loopback + random token per start ✓ |
| Director → Docker | Docker CLI (root-equivalent). Only Director has it ✓ |
| Managed container → host/LAN | Unprivileged container, no bind mounts, default bridge network, published on LAN IP |
| Managed container → other containers | **No isolation** (default bridge, inter-container traffic allowed) |
| Hub → external providers | HTTPS, keys in plaintext settings file |
| Hub → app MCP servers | Bearer token over plain HTTP on the LAN IP, no redirects ✓ |
| Embedded app (iframe) → hub page | Cross-origin (different port), no `sandbox` attribute |

## 2. Findings

| ID | Finding | Evidence | Impact | Likelihood | Severity | Mitigation (proportionate) | Backlog |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | **Unauthenticated platform administration on the live host.** With `DKHUB_NO_AUTH=1` any LAN device – and any managed container, because the `Origin`/Host checks only stop browsers – can install arbitrary images, change env of services, replace API keys, edit tiles (phishing). | `.env` (audit host), `backend/admin_auth.py:10-37` | Arbitrary code in containers on the server, LAN scanning, credential phishing via tiles | Medium (any compromised IoT/guest device) | **High** | Disable `NO_AUTH` on the server; if convenience is needed, allow NO_AUTH only for catalog viewing/navigation, never for Director, settings or Forge. | SEC-01 |
| S2 | No brute-force protection; password sent with every request over HTTP and kept in JS memory; no session expiry. | `backend/admin_auth.py:26-32` | Password guessing / sniffing on LAN | Low–medium | Medium | Login endpoint issuing an HttpOnly session cookie, per-IP rate limit and lockout, TLS via reverse proxy later. | SEC-02, SEC-03 |
| S3 | Docker-privileged component reachable by managed containers? Director is on host loopback; on Docker Desktop, containers can reach host services via `host.docker.internal`, so the Director port is reachable – still protected by the token. | `director/main.py:42-45` | Token is the only barrier | Low | Low | Keep token; persist it 0600; optionally bind Director to a Unix socket on Linux. | REL-01 |
| S4 | **Arbitrary images run without vetting**; `latest` default; no digest pinning. | `InstallPanel.jsx:32`, `director/main.py:32` | Supply-chain change on re-pull | Low | Medium | Record digests, show image publisher/official flag (exists), warn on `latest`, optional allow-list of registries. | LIFE-06, UX-01 |
| S5 | **No network isolation between apps** (default bridge). A third-party container can reach unpublished ports of other containers by IP. | `launch_service` without `--network` | Lateral movement between apps | Low–medium | Medium | Per-service bridge network by default; opt-in shared network. | NET-01 |
| S6 | Secrets in plaintext: `settings.json` (OpenAI/TypeSafe keys), `mcp.json` (app tokens), Postgres project passwords, container env (visible via `docker inspect`), backups unencrypted. | README §Admin, `settings.py`, `forge_postgres.py:105-115`, `docs/volume-backups.md:48` | Disclosure on host/backup compromise | Low | Medium | File mode 0600 (partly exists), keep out of repo tree (DATA-01), encrypt off-host backups, AI gateway so keys are not in app env. | DATA-01, DATA-02, AI-02 |
| S7 | Platform state inside the git working tree. | `.gitignore:9` | Accidental deletion; accidental commit if `.gitignore` changes | Medium | Medium | Separate data dir. | DATA-01 |
| S8 | SSRF in page analysis: loopback and private ranges allowed; only link-local/multicast/reserved blocked; first resolved address only. | `backend/page_analysis.py:54-59` | Admin can make the server fetch internal HTML and send it to OpenAI; no redirects/JSON limit the damage | Low (admin-only) | Low | Block loopback and the Director port; allow private LAN explicitly (it is the main use case). | SEC-04 |
| S9 | Embedded third-party apps run in iframes without `sandbox`; they can attempt top-level navigation (browsers require user activation for cross-origin frame-busting). | `frontend/src/AppCard.jsx:66` | Phishing replacement of the hub page | Low | Low | `sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-downloads allow-modals"` (no `allow-top-navigation`), test with LiftTrace/NutriTrace. | SEC-06 |
| S10 | MCP read-only classification is heuristic (name prefix `get/list/search/find/read` + annotations); a misnamed write tool would be offered to the model. | `backend/mcp_assistant.py:28,60-64` | Unintended writes in an app | Low | Medium | Admin approval per tool; default deny for unknown names; reset approval on description/schema change. | MCP-01 |
| S11 | Prompt injection: tool descriptions (≤900 chars) and tool results go to the model; app descriptions from page analysis enter catalog context. Mitigations exist: "data, not instructions" instructions, read-only tools, plain-text rendering, ID validation for recommendations. Residual: a poisoned result could steer the model to pass private data as arguments to another connected app's read tool. | `mcp_assistant.py:107-117,132-137`, `chat_ai.py:80-100` | Cross-app data leak inside the user's own apps | Low | Low | Per-conversation app scoping, approval reset on description change, audit log. | MCP-01, OBS-02 |
| S12 | MCP tokens travel over plain HTTP to `<LAN-IP>:<port>`. | `mcp_assistant.py:193-198` | Token sniffing on LAN | Low | Low | Use internal Docker network (NET-01). | NET-01 |
| S13 | `start.ps1` force-kills any process on ports 8000/8765. | `start.ps1:52-62` | Availability of unrelated software | Medium | Low | Only stop processes started by DKHub (PID file). | REL-01 |
| S14 | Log secret masking is best effort. | `director/main.py:563-564` | Secrets in copied logs | Medium | Low | Keep warning (exists); never send logs to AI without user action. | — |
| S15 | Backups/restores trust bundle content; checksums give integrity but not authenticity. | `docs/volume-backups.md:48` | Malicious bundle restore | Very low | Low | Document; sign off-host backups (restic) | DATA-02 |

## 3. Docker access – who genuinely needs it

| Component | Needs Docker? | Recommendation |
| --- | --- | --- |
| DKDirector | Yes | Keep as the only holder; run as its own OS user in group `docker`; loopback/Unix socket only. |
| DKHub backend | No | Run as an unprivileged user; it already talks only to Director. Note: Forge `docker build` runs **in the hub** (`backend/forge.py:78-91`) – move the build call into Director so the hub no longer needs Docker. |
| Helper containers | Only volume access | Already `--network=none --read-only --security-opt=no-new-privileges` ✓ (`director/volumes.py:151-160`). |
| Managed apps | No | Keep refusing docker.sock (compose import drops it ✓, `composeFile.js:89-91`). |

## 4. First-party vs. third-party apps

| Aspect | First-party (DK*) | Third-party |
| --- | --- | --- |
| Network | May join `dkhub-apps` | Own isolated network by default |
| Service token / platform API | Yes, scoped by approved manifest | No (unless admin explicitly grants) |
| Media grants | Per dataset | Per dataset, ro only by default |
| MCP | Approved tools | Approved tools; write tools require confirmation |
| Image source | Forge/own registry, digest pinned | Pinned digest, publisher shown |

## 5. Positive controls observed

Loopback Director with token; no host bind mounts or privileged flags; env via temp file; secret values never returned to the browser (config read returns `null` for secrets, `director/main.py:484-487`); Jev cannot inject URLs or IDs; strict JSON schemas; WebMCP spoofed-handle protection; MCP no-redirect opener and image-bound tokens; restore never overwrites existing data; backups refuse symlinked directories.

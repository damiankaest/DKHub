#!/usr/bin/env bash
# Start DKHub from any working directory. Stop it with Ctrl+C.
# Installs and builds only when requirements or sources changed, so a restart works without internet.
#   DKHUB_SKIP_INSTALL=1  never install or build, start what is there
#   DKHUB_REBUILD=1       reinstall dependencies and rebuild the interface
#   DKHUB_INSTALL_ONLY=1  install, build and migrate data, then exit (for systemd setups, see deploy/linux)
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"

warn() { printf 'Warnung: %s\n' "$*" >&2; }

# Settings from .env, like start.ps1. Variables that are already set (e.g. DKHUB_PORT=8000 ./start.sh) win.
load_env() {
  local file="$root/.env" line key value
  [[ -f "$file" ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*(.*)$ ]] || continue
    key="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
    value="${value%"${value##*[![:space:]]}"}"
    if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then value="${BASH_REMATCH[1]}"; fi
    [[ -z "${!key+x}" ]] && export "$key=$value"
  done < "$file"
  return 0
}
load_env

python="${DKHUB_PYTHON:-python3}"
port="${DKHUB_PORT:-8000}"
venv_python="$root/backend/.venv/bin/python"
is_312() { "$1" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>/dev/null; }

# The backend runs on Python 3.12. An existing venv with 3.12 is enough, whatever the system Python is
# (Raspberry Pi OS has 3.11 or 3.13); install.sh creates it with uv in that case.
if [[ -x "$venv_python" ]] && is_312 "$venv_python"; then
  python="$venv_python"
else
  [[ -x "$venv_python" ]] && { warn 'backend/.venv hat nicht Python 3.12 und wird neu erstellt.'; rm -rf "$root/backend/.venv"; }
  command -v python3.12 >/dev/null 2>&1 && python="${DKHUB_PYTHON:-python3.12}"
  if ! command -v "$python" >/dev/null 2>&1 || ! is_312 "$python"; then
    uv_bin="$(command -v uv || true)"; [[ -z "$uv_bin" && -x "$HOME/.local/bin/uv" ]] && uv_bin="$HOME/.local/bin/uv"
    if [[ -n "$uv_bin" ]]; then
      python=""   # created below with uv
    else
      echo 'DKHub benötigt Python 3.12. Am einfachsten: ./install.sh ausführen (richtet es mit uv ein).' >&2
      exit 1
    fi
  fi
fi
fingerprint() { "${python:-python3}" "$root/scripts/fingerprint.py" "$@"; }
stamp_matches() { [[ "${DKHUB_REBUILD:-0}" != "1" && -f "$1" && "$(cat "$1")" == "$2" ]]; }

if [[ "${DKHUB_SKIP_INSTALL:-0}" != "1" ]]; then
  # Backend: only when requirements or constraints changed since the last successful install.
  backend_stamp="$root/backend/.venv/.dkhub-requirements"
  wanted="$(fingerprint backend/requirements.txt backend/constraints.txt)"
  if [[ ! -x "$venv_python" ]]; then
    echo 'Erstelle virtuelle Python-Umgebung …'
    if [[ -n "$python" ]]; then "$python" -m venv "$root/backend/.venv"
    else "$uv_bin" venv --seed --python 3.12 "$root/backend/.venv"; fi
    python="$venv_python"
  fi
  if ! stamp_matches "$backend_stamp" "$wanted"; then
    printf '\nInstalliere Backend-Abhängigkeiten …\n'
    if "$venv_python" -m pip install --disable-pip-version-check -r backend/requirements.txt -c backend/constraints.txt; then
      printf '%s' "$wanted" > "$backend_stamp"
    elif [[ -f "$backend_stamp" ]]; then
      warn 'Abhängigkeiten konnten nicht aktualisiert werden (keine Internetverbindung?). Starte mit dem vorhandenen Stand.'
    else
      echo 'Backend-Abhängigkeiten fehlen und konnten nicht installiert werden.' >&2; exit 1
    fi
  fi

  # Frontend: install on a changed lockfile, build on changed sources.
  modules_stamp="$root/frontend/node_modules/.dkhub-lock"
  build_stamp="$root/frontend/dist/.dkhub-build"
  lock="$(fingerprint frontend/package-lock.json)"
  sources="$(fingerprint frontend/package-lock.json frontend/index.html frontend/vite.config.js frontend/src frontend/public)"
  if ! stamp_matches "$build_stamp" "$sources"; then
    built=0
    if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
      node -e 'process.exit(Number(process.versions.node.split(".")[0]) === 24 ? 0 : 1)' || warn 'DKHub ist für Node.js 24 getestet.'
      printf '\nBaue die Oberfläche …\n'
      if (stamp_matches "$modules_stamp" "$lock" || (cd frontend && npm ci --ignore-scripts --no-audit --no-fund && printf '%s' "$lock" > "$modules_stamp")) \
         && (cd frontend && npm run build); then
        printf '%s' "$sources" > "$build_stamp"; built=1
      fi
    fi
    if [[ "$built" != "1" ]]; then
      if [[ -f "$root/frontend/dist/index.html" ]]; then
        warn 'Die Oberfläche konnte nicht neu gebaut werden. Starte mit dem vorhandenen Build.'
      else
        echo 'Die Oberfläche fehlt und konnte nicht gebaut werden. Node.js 24 mit npm und einmal Internet sind nötig.' >&2; exit 1
      fi
    fi
  fi
fi
[[ -x "$venv_python" ]] || { echo 'backend/.venv fehlt. Ohne DKHUB_SKIP_INSTALL=1 starten.' >&2; exit 1; }

# Move state out of the checkout once. On failure DKHub keeps using the old folders.
"$venv_python" -m director.migrate_data || warn 'Daten bleiben vorerst in backend/.local und director/.local.'
[[ "${DKHUB_INSTALL_ONLY:-0}" == "1" ]] && { echo 'Installation abgeschlossen.'; exit 0; }

if [[ "${DKHUB_ENABLE_DIRECTOR:-0}" == "1" ]]; then
  if ! command -v docker >/dev/null 2>&1; then
    # Install Docker Engine with Docker's official script. Only interactively: it asks for sudo.
    if [[ -t 0 && "${DKHUB_SKIP_DOCKER_INSTALL:-0}" != "1" ]] && command -v curl >/dev/null 2>&1 && command -v sudo >/dev/null 2>&1; then
      echo 'Docker fehlt. Installiere Docker Engine (https://get.docker.com, braucht sudo) …'
      curl -fsSL https://get.docker.com | sudo sh
      sudo systemctl enable --now docker containerd
      sudo usermod -aG docker "$(id -un)"
      echo 'Docker ist installiert. Melde dich einmal ab und wieder an (Gruppe docker) und starte start.sh erneut.'
      exit 0
    fi
    echo 'Docker fehlt. Installieren: curl -fsSL https://get.docker.com | sudo sh && sudo systemctl enable --now docker' >&2; exit 1
  fi
  if ! docker info >/dev/null 2>&1; then
    # Start a stopped daemon if this account may; otherwise DKDirector reports it and DKHub offers to start it.
    sudo -n systemctl start docker 2>/dev/null || systemctl start docker 2>/dev/null || warn 'Docker läuft nicht: sudo systemctl start docker'
  fi
  [[ -n "${DKHUB_ADMIN_PASSWORD:-}" && -n "${DKDIRECTOR_BIND_IP:-}" ]] || {
    echo 'Für DKDirector bitte DKDIRECTOR_BIND_IP und DKHUB_ADMIN_PASSWORD setzen. Dienste verlangen immer das Passwort.' >&2; exit 1;
  }
  # A service manager can keep a fixed token in its environment file; otherwise one per start.
  export DKDIRECTOR_TOKEN="${DKDIRECTOR_TOKEN:-$("$venv_python" -c 'import secrets; print(secrets.token_urlsafe(32))')}"
  export DKDIRECTOR_PORT="${DKDIRECTOR_PORT:-8765}"
  "$venv_python" -m uvicorn director.main:app --app-dir "$root" --host 127.0.0.1 --port "$DKDIRECTOR_PORT" &
  director_pid=$!
  trap 'kill "$director_pid" 2>/dev/null || true' EXIT
  director_ready=0
  for attempt in {1..30}; do
    if "$venv_python" -c 'import os,urllib.request; r=urllib.request.Request("http://127.0.0.1:"+os.environ["DKDIRECTOR_PORT"]+"/health",headers={"X-Director-Token":os.environ["DKDIRECTOR_TOKEN"]}); urllib.request.urlopen(r,timeout=1).close()' 2>/dev/null; then director_ready=1; break; fi
    kill -0 "$director_pid" 2>/dev/null || break
    sleep 1
  done
  [[ "$director_ready" == "1" ]] || { echo 'DKDirector konnte nicht gestartet werden.' >&2; exit 1; }
fi
printf '\nDKHub startet auf Port %s. Beenden mit Strg+C.\n' "$port"
shown_host="${DKHUB_PUBLIC_HOST:-${DKDIRECTOR_BIND_IP:-localhost}}"
printf 'Adresse: http://%s%s/\n\n' "$shown_host" "$([[ "$port" == 80 ]] || echo ":$port")"
cd "$root/backend"
if [[ "${DKHUB_ENABLE_DIRECTOR:-0}" == "1" ]]; then
  "$venv_python" -m uvicorn main:app --host "${DKHUB_HOST:-0.0.0.0}" --port "$port"
else
  exec "$venv_python" -m uvicorn main:app --host "${DKHUB_HOST:-0.0.0.0}" --port "$port"
fi

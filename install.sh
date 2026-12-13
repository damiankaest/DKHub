#!/usr/bin/env bash
# DKHub auf Linux einrichten (Debian, Ubuntu, Raspberry Pi OS), auch per SSH ohne Bildschirm.
#   ./install.sh            Fragen beantworten, alles Nötige installieren, Dienst einrichten
#   ./install.sh --yes      ohne Rückfragen mit den Standardwerten
#   ./install.sh --check    nur prüfen, was fehlt
# Optionen: --password TEXT  --no-docker  --no-service  --no-firewall
# Mehrfach ausführbar: Es wird nur Fehlendes ergänzt, bestehende Einstellungen bleiben unberührt.
# Als normaler Benutzer starten, nicht als root: Der Dienst läuft unter diesem Benutzer, sudo wird nur
# für Installation und Dienst gebraucht.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
assume_yes=0; check_only=0; want_docker=1; want_service=1; want_firewall=1; admin_password=''

say() { printf '\n== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }
fail() { printf 'Fehler: %s\n' "$*" >&2; exit 1; }
as_root() { if [[ $EUID -eq 0 ]]; then "$@"; else sudo "$@"; fi; }
ask_yes() {
  [[ $assume_yes == 1 || ! -t 0 ]] && return 0
  local answer; read -r -p "   $1 [J/n] " answer
  [[ -z "$answer" || "$answer" =~ ^[JjYy] ]]
}

is_312() { "$1" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>/dev/null; }
node_major() { command -v node >/dev/null 2>&1 && node -p 'process.versions.node.split(".")[0]' 2>/dev/null || true; }
uv_path() { command -v uv 2>/dev/null || { [[ -x "$HOME/.local/bin/uv" ]] && echo "$HOME/.local/bin/uv"; } || true; }
lan_address() { { ip -4 route get 1.1.1.1 2>/dev/null || true; } | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1; }
machine_name() { tr -d '\0' < /proc/device-tree/model 2>/dev/null || uname -m; }

new_password() { head -c 15 /dev/urandom | base64 | tr -d '+/=\n' | head -c 20; }

# ---------- Prüfen ----------
print_prerequisites() {
  local venv="$root/backend/.venv/bin/python" python_state='fehlt (wird mit uv eingerichtet)'
  if [[ -x "$venv" ]] && is_312 "$venv"; then python_state='ok (backend/.venv mit 3.12)'
  elif command -v python3.12 >/dev/null 2>&1; then python_state='ok (python3.12)'
  elif [[ -n "$(uv_path)" ]]; then python_state='ok (uv vorhanden)'; fi
  local node; node="$(node_major)"
  printf '   %-16s %s\n' 'System' "$(machine_name) / $(uname -m)"
  printf '   %-16s %s\n' 'Python 3.12' "$python_state"
  printf '   %-16s %s\n' 'Node.js 24' "$([[ "$node" == 24 ]] && echo "ok ($(node -v))" || echo "${node:+vorhanden: v$node, }fehlt (wird installiert)")"
  printf '   %-16s %s\n' 'git, curl' "$(command -v git >/dev/null && command -v curl >/dev/null && echo ok || echo 'fehlt (wird installiert)')"
  printf '   %-16s %s\n' 'Docker' "$(command -v docker >/dev/null && docker --version || echo 'fehlt (wird installiert)')"
  printf '   %-16s %s\n' 'systemd' "$(command -v systemctl >/dev/null && echo ok || echo 'fehlt: kein Dienst möglich')"
}

check_platform() {
  [[ "$(uname -s)" == Linux ]] || fail 'Dieser Installer ist für Linux. Unter Windows: Install-DKHub.cmd.'
  case "$(uname -m)" in
    armv7l|armv6l) fail '32-Bit-System erkannt. Auf dem Raspberry Pi bitte das 64-Bit-Raspberry-Pi-OS verwenden (Node.js und viele Docker-Images gibt es nur für 64 Bit).' ;;
  esac
  command -v apt-get >/dev/null 2>&1 || fail 'Der Installer nutzt apt (Debian, Ubuntu, Raspberry Pi OS). Auf anderen Systemen: Python 3.12, Node.js 24, Git und Docker von Hand installieren, dann ./start.sh.'
  [[ $EUID -ne 0 ]] || fail 'Bitte als normaler Benutzer starten, nicht als root. Der Installer fragt bei Bedarf nach dem sudo-Passwort.'
  command -v sudo >/dev/null 2>&1 || fail 'sudo fehlt. Installiere es als root mit: apt-get install sudo'
}

# ---------- Installieren ----------
install_basics() {
  if command -v git >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then return; fi
  say 'git und curl installieren'
  as_root apt-get update -qq
  as_root apt-get install -y git curl ca-certificates
}

install_node() {
  [[ "$(node_major)" == 24 ]] && return
  say 'Node.js 24 installieren (NodeSource)'
  curl -fsSL https://deb.nodesource.com/setup_24.x | as_root bash -
  as_root apt-get install -y nodejs
}

ensure_venv() {
  local venv="$root/backend/.venv"
  if [[ -x "$venv/bin/python" ]] && is_312 "$venv/bin/python"; then return; fi
  say 'Python 3.12 einrichten'
  rm -rf "$venv"
  if command -v python3.12 >/dev/null 2>&1; then
    as_root apt-get install -y python3-venv >/dev/null 2>&1 || true
    python3.12 -m venv "$venv"
  else
    # Raspberry Pi OS und Debian haben kein Python 3.12: uv lädt eine eigene Kopie (nur für diese Umgebung).
    if [[ -z "$(uv_path)" ]]; then note 'uv installieren (https://astral.sh/uv)'; curl -LsSf https://astral.sh/uv/install.sh | sh; fi
    "$(uv_path)" venv --seed --python 3.12 "$venv"
  fi
}

install_docker() {
  if command -v docker >/dev/null 2>&1; then
    as_root systemctl enable --now docker containerd >/dev/null 2>&1 || true
  else
    say 'Docker installieren (get.docker.com)'
    curl -fsSL https://get.docker.com | as_root sh
    as_root systemctl enable --now docker containerd
  fi
  if ! id -nG "$USER" | tr ' ' '\n' | grep -qx docker; then
    as_root usermod -aG docker "$USER"
    note "Benutzer $USER ist jetzt in der Gruppe docker (gilt für den Dienst sofort, für dieses Terminal nach neuem Anmelden)."
  fi
  note 'Hilfsimage für Backups laden (alpine:3.22) ...'
  as_root docker pull -q alpine:3.22 >/dev/null || note 'alpine:3.22 konnte nicht geladen werden; Backups brauchen es später.'
}

# Ergänzt nur fehlende Schlüssel; ein neu erzeugtes Passwort steht danach in $generated_password.
generated_password=''
init_env() {
  local file="$root/.env" add=() ip
  touch "$file"; chmod 600 "$file"
  has_key() { grep -Eq "^[[:space:]]*$1[[:space:]]*=" "$file"; }
  if ! has_key DKHUB_ADMIN_PASSWORD; then
    [[ -n "$admin_password" ]] || { admin_password="$(new_password)"; generated_password="$admin_password"; }
    add+=("DKHUB_ADMIN_PASSWORD=$admin_password")
  fi
  has_key DKHUB_NO_AUTH || add+=('DKHUB_NO_AUTH=0')
  has_key DKHUB_ENABLE_DIRECTOR || add+=('DKHUB_ENABLE_DIRECTOR=1')
  if ! has_key DKDIRECTOR_BIND_IP; then
    ip="$(lan_address)"
    if [[ -n "$ip" ]]; then add+=("DKDIRECTOR_BIND_IP=$ip"); else note 'Keine LAN-Adresse gefunden: DKDIRECTOR_BIND_IP bitte in der .env eintragen.'; fi
  fi
  has_key DKHUB_PORT || add+=('DKHUB_PORT=80')
  if ((${#add[@]})); then
    [[ -s "$file" && -n "$(tail -c1 "$file")" ]] && echo >> "$file"
    printf '%s\n' "${add[@]}" >> "$file"
    note ".env ergänzt: $(printf '%s ' "${add[@]%%=*}")"
  else note '.env ist vollständig.'; fi
}

render_unit() {
  local user="${1:-$USER}" dir="${2:-$root}"
  cat <<UNIT
[Unit]
Description=DKHub (Bibliothek und DKDirector)
After=network-online.target docker.service
Wants=network-online.target docker.service

[Service]
Type=simple
User=$user
WorkingDirectory=$dir
# start.sh liest die .env, installiert nur bei geänderten Abhängigkeiten und startet DKDirector und DKHub.
ExecStart=/usr/bin/env bash $dir/start.sh
Restart=always
RestartSec=10
# Port 80 ohne root.
AmbientCapabilities=CAP_NET_BIND_SERVICE
KillMode=control-group
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
UNIT
}

install_service() {
  command -v systemctl >/dev/null 2>&1 || { note 'Ohne systemd gibt es keinen Dienst. Starte DKHub mit ./start.sh.'; return; }
  say 'Dienst einrichten (startet beim Hochfahren, auch ohne Anmeldung)'
  local unit; unit="$(mktemp)"; render_unit > "$unit"
  as_root install -m 0644 "$unit" /etc/systemd/system/dkhub.service
  as_root systemctl daemon-reload
  as_root systemctl enable --now dkhub
  as_root ln -sf "$root/deploy/linux/dkhub-ctl.sh" /usr/local/bin/dkhub
  note 'Befehl "dkhub" eingerichtet: dkhub status | start | stop | restart | logs | update'
  if [[ $want_firewall == 1 ]] && command -v ufw >/dev/null 2>&1 && as_root ufw status | grep -q 'Status: active'; then
    if ask_yes 'Die Firewall (ufw) ist aktiv. Ports für DKHub (80) und die Dienste (20000-29999) im Heimnetz freigeben?'; then
      local net; net="$(ip -4 -o addr show scope global | awk '{print $4}' | head -n1)"
      as_root ufw allow from "${net:-192.168.0.0/16}" to any port 80 proto tcp >/dev/null
      as_root ufw allow from "${net:-192.168.0.0/16}" to any port 20000:29999 proto tcp >/dev/null
      note "Freigegeben für $net."
    fi
  fi
  rm -f "$unit"
}

main() {
  while (($#)); do
    case "$1" in
      --yes|-y) assume_yes=1 ;;
      --check) check_only=1 ;;
      --no-docker) want_docker=0 ;;
      --no-service) want_service=0 ;;
      --no-firewall) want_firewall=0 ;;
      --password) shift; admin_password="${1:-}" ;;
      -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
      *) fail "Unbekannte Option: $1" ;;
    esac
    shift
  done
  check_platform
  say 'Voraussetzungen'
  print_prerequisites
  ((check_only)) && exit 0
  ask_yes 'DKHub jetzt einrichten?' || exit 0

  install_basics
  install_node
  ensure_venv
  ((want_docker)) && install_docker
  say 'Einstellungen (.env)'
  init_env
  say 'Pakete installieren und Oberfläche bauen (beim ersten Mal einige Minuten)'
  DKHUB_INSTALL_ONLY=1 bash "$root/start.sh"
  ((want_service)) && install_service

  local ip port; ip="$(lan_address)"; port="$(sed -n 's/^[[:space:]]*DKHUB_PORT[[:space:]]*=[[:space:]]*//p' "$root/.env" | head -n1)"; port="${port:-8000}"
  say 'Fertig'
  note "DKHub: http://${ip:-<Adresse des Rechners>}$([[ "$port" == 80 ]] || echo ":$port")"
  [[ -z "$generated_password" ]] || { note "Admin-Passwort (steht in der .env): $generated_password"; }
  note 'Danach im Browser: Konto → Admin-Konto anlegen, weitere Personen einladen.'
  note "Am Code weiterarbeiten: Änderungen gelten nach \"dkhub restart\". Neue Versionen: \"dkhub update\"."
}

# Nur ausführen, wenn die Datei gestartet (nicht zum Testen eingebunden) wird.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi

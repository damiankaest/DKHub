#!/usr/bin/env bash
# Befehl "dkhub" für Linux und Raspberry Pi: Status, Starten, Stoppen, Updates. Wird von install.sh eingerichtet.
#   dkhub status | start | stop | restart | logs | version | check-update | update | open
set -euo pipefail

root="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/../.." && pwd)"
service=dkhub
as_root() { if [[ $EUID -eq 0 ]]; then "$@"; else sudo "$@"; fi; }
git_run() { git -C "$root" "$@"; }

env_value() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$root/.env" 2>/dev/null | head -n1 | tr -d '\r"'"'"; }
hub_port() { local p; p="$(env_value DKHUB_PORT)"; echo "${p:-8000}"; }
lan_address() { { ip -4 route get 1.1.1.1 2>/dev/null || true; } | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1; }

version() {
  git_run describe --tags --always --dirty 2>/dev/null | tr -d '\n'
  printf ' (%s)\n' "$(git_run log -1 --format=%cd --date=format:%d.%m.%Y 2>/dev/null)"
}

url() { local p; p="$(hub_port)"; printf 'http://%s%s\n' "$(lan_address)" "$([[ "$p" == 80 ]] || echo ":$p")"; }

status() {
  local state; state="$(systemctl is-active "$service" 2>/dev/null || true)"
  echo "dienst=$state"
  echo "version=$(version)"
  echo "adresse=$(url)"
  if (exec 3<>"/dev/tcp/127.0.0.1/$(hub_port)") 2>/dev/null; then echo 'hub=läuft'; else echo 'hub=antwortet nicht'; fi
  if command -v docker >/dev/null 2>&1; then
    if docker version >/dev/null 2>&1; then echo 'docker=läuft'; else echo 'docker=läuft nicht oder keine Berechtigung'; fi
  fi
}

# state=current|behind|dirty|diverged|nogit|error
check_update() {
  [[ -d "$root/.git" ]] || { echo 'state=nogit'; echo 'message=Dieser Ordner ist kein Git-Projekt.'; return; }
  local branch upstream behind ahead dirty
  branch="$(git_run rev-parse --abbrev-ref HEAD)"
  upstream="$(git_run rev-parse --abbrev-ref '@{u}' 2>/dev/null)" || { echo 'state=error'; echo "message=Der Zweig $branch hat keinen Ursprung auf GitHub."; return; }
  git_run fetch --quiet 2>/dev/null || { echo 'state=error'; echo 'message=Abruf fehlgeschlagen (kein Internet?).'; return; }
  behind="$(git_run rev-list --count 'HEAD..@{u}')"; ahead="$(git_run rev-list --count '@{u}..HEAD')"; dirty="$(git_run status --porcelain)"
  if ((behind == 0)); then echo 'state=current'; echo 'message=DKHub ist aktuell.'
  elif ((ahead > 0)); then echo 'state=diverged'; echo "message=$behind neue und $ahead eigene Änderungen: bitte mit git von Hand zusammenführen."
  elif [[ -n "$dirty" ]]; then echo 'state=dirty'; echo "message=$behind neue Version(en), aber du hast nicht gespeicherte Änderungen. Committe sie zuerst."
  else echo 'state=behind'; echo "behind=$behind"; echo "message=$behind neue Version(en) vorhanden."; fi
}

update() {
  local info state before after
  info="$(check_update)"; state="$(sed -n 's/^state=//p' <<<"$info")"
  if [[ "$state" != behind ]]; then sed -n 's/^message=//p' <<<"$info"; return 0; fi
  before="$(git_run rev-parse --short HEAD)"
  git_run merge --ff-only '@{u}' || { echo 'Update abgebrochen.'; return 1; }
  after="$(git_run rev-parse --short HEAD)"
  # Neue Pakete und die Oberfläche installiert start.sh selbst, wenn sich Anforderungen oder Quellen geändert haben.
  if ! DKHUB_INSTALL_ONLY=1 bash "$root/start.sh"; then
    echo "Version $after ist geladen, die Installation der Pakete schlug aber fehl. Nicht neu gestartet. Zurück mit: git reset --hard $before"
    return 1
  fi
  if systemctl is-active --quiet "$service"; then as_root systemctl restart "$service"; fi
  echo "Aktualisiert von $before auf $after. Zurück zu $before mit: git reset --hard $before"
}

case "${1:-status}" in
  status) status ;;
  start) as_root systemctl start "$service"; echo 'DKHub wird gestartet.' ;;
  stop) as_root systemctl stop "$service"; echo 'DKHub wurde beendet.' ;;
  restart) as_root systemctl restart "$service"; echo 'DKHub wird neu gestartet.' ;;
  logs) journalctl -u "$service" -n "${2:-100}" -f --no-pager ;;
  version) version ;;
  check-update) check_update ;;
  update) update ;;
  open) url ;;
  *) echo 'Aufruf: dkhub status | start | stop | restart | logs | version | check-update | update | open' >&2; exit 2 ;;
esac

# DKHub als Dienst unter Linux (systemd)

> **Einfach:** `./install.sh` im Projektordner richtet alles unten Beschriebene mit einem einzigen Dienst `dkhub` ein (läuft unter deinem Benutzer, Befehl `dkhub`). Dieses Dokument beschreibt die **strengere Variante** mit getrennten Benutzern: DKHub ohne Docker-Rechte, nur DKDirector mit Docker-Gruppe.

Ziel: Nach einem Neustart oder Stromausfall laufen Docker, DKDirector, DKHub und alle Dienste mit Autostart wieder, ohne Anmeldung und ohne Internet.

## Einrichtung (einmalig, als root)

```bash
# Docker beim Booten starten
systemctl enable --now docker containerd

# Benutzer: DKHub ohne Docker-Rechte, DKDirector mit
groupadd --system dkhub
useradd --system --gid dkhub --home-dir /var/lib/dkhub --shell /usr/sbin/nologin dkhub
useradd --system --gid dkhub --groups docker --home-dir /var/lib/dkhub --shell /usr/sbin/nologin dkdirector
install -d -o dkhub -g dkhub -m 0770 /var/lib/dkhub

# Code nach /opt/dkhub, Abhängigkeiten installieren, Oberfläche bauen (braucht einmal Internet)
git clone <repo> /opt/dkhub
cd /opt/dkhub && DKHUB_INSTALL_ONLY=1 DKHUB_DATA_DIR=/var/lib/dkhub ./start.sh
chown -R root:dkhub /opt/dkhub && chmod -R g+rX,o-rwx /opt/dkhub

# Konfiguration
install -d -m 0750 -g dkhub /etc/dkhub
install -m 0640 -g dkhub deploy/linux/dkhub.env.example /etc/dkhub/dkhub.env
editor /etc/dkhub/dkhub.env   # Passwort, Server-IP, Token eintragen

install -m 0644 deploy/linux/dkdirector.service deploy/linux/dkhub.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now dkdirector dkhub
```

Docker-Hilfsimages einmal laden, solange Internet besteht: `docker pull alpine:3.22` (Backups) und bei Bedarf `docker pull postgres:16-alpine` (DKForge).

Die Server-IP im Router fest vergeben (DHCP-Reservierung): Dienste werden auf genau dieser Adresse veröffentlicht.

## Betrieb

* Status und Protokoll: `systemctl status dkhub dkdirector`, `journalctl -u dkhub -u dkdirector -f`
* Update: `cd /opt/dkhub && git pull && DKHUB_INSTALL_ONLY=1 DKHUB_DATA_DIR=/var/lib/dkhub ./start.sh && systemctl restart dkdirector dkhub`
* Bestehende Daten aus einer älteren Installation (einmalig, Dienste gestoppt): im alten Projektordner `DKHUB_DATA_DIR=/var/lib/dkhub backend/.venv/bin/python -m director.migrate_data`, danach `chown -R dkhub:dkhub /var/lib/dkhub/hub` und `chown -R dkdirector:dkhub /var/lib/dkhub/director`.

## Abnahme nach der Einrichtung

1. `sudo reboot`, nicht anmelden, 3 Minuten warten.
2. Von einem anderen Gerät `http://SERVER-IP:8000` öffnen: Bibliothek lädt.
3. `docker ps --filter label=io.dkhub.director=managed`: alle zuvor laufenden Dienste sind `Up`, ein vorher über DKHub gestoppter Dienst bleibt gestoppt.

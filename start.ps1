# Startet DKHub unter Windows. Beenden mit Strg+C.
# Optional: $env:DKHUB_PORT = 8080; $env:DKHUB_PYTHON = "3.12"
# Einstellungen kommen aus der Datei .env neben diesem Skript (Vorlage: .env.example).
# Installiert und baut nur, wenn sich Abhaengigkeiten oder Quellen geaendert haben; ein Neustart braucht kein Internet.
#   DKHUB_SKIP_INSTALL=1  nichts installieren oder bauen
#   DKHUB_REBUILD=1       Abhaengigkeiten und Oberflaeche neu installieren und bauen
#   DKHUB_INSTALL_ONLY=1  nur installieren, bauen und Daten migrieren, dann beenden
# 'Continue': Windows PowerShell 5.1 would otherwise abort on the first stderr line of pip, npm or uvicorn
# whenever the output is redirected (as in the autostart log). Exit codes are checked explicitly below.
$ErrorActionPreference = 'Continue'

$root = $PSScriptRoot
Set-Location $root

# .env vor allen anderen Einstellungen laden.
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile -Encoding UTF8) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $name = $Matches[1]
            $value = $Matches[2] -replace '^(["''])(.*)\1$', '$2'
            Set-Item -Path "Env:$name" -Value $value
        }
    }
}

$port = if ($env:DKHUB_PORT) { $env:DKHUB_PORT } else { '8000' }
$hostAddress = if ($env:DKHUB_HOST) { $env:DKHUB_HOST } else { '0.0.0.0' }
$pyVersion = if ($env:DKHUB_PYTHON) { $env:DKHUB_PYTHON } else { '3.12' }
$venvPython = Join-Path $root 'backend\.venv\Scripts\python.exe'

function Invoke-Checked {
    param([scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Befehl fehlgeschlagen (Exit-Code $LASTEXITCODE)." }
}

function Get-Fingerprint {
    param([string[]]$Paths)
    $python = if (Test-Path $venvPython) { $venvPython } else { 'py' }
    $arguments = if ($python -eq 'py') { @("-$pyVersion", 'scripts\fingerprint.py') + $Paths } else { @('scripts\fingerprint.py') + $Paths }
    $value = & $python @arguments
    if ($LASTEXITCODE -ne 0) { throw 'Fingerabdruck der Quellen fehlgeschlagen.' }
    return ($value | Out-String).Trim()
}

function Test-Stamp {
    param([string]$Path, [string]$Wanted)
    return ($env:DKHUB_REBUILD -ne '1') -and (Test-Path $Path) -and ((Get-Content $Path -Raw).Trim() -eq $Wanted)
}

if ($env:DKHUB_SKIP_INSTALL -ne '1') {
    if (-not (Test-Path $venvPython)) {
        if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Fehlt: py. Bitte Python $pyVersion mit py-Launcher installieren." }
        Write-Host "Erstelle virtuelle Python-Umgebung (Python $pyVersion) ..."
        Invoke-Checked { py "-$pyVersion" -m venv (Join-Path $root 'backend\.venv') }
    }

    # Backend nur bei geaenderten Anforderungen.
    $backendStamp = Join-Path $root 'backend\.venv\.dkhub-requirements'
    $wanted = Get-Fingerprint @('backend/requirements.txt', 'backend/constraints.txt')
    if (-not (Test-Stamp $backendStamp $wanted)) {
        Write-Host "`nInstalliere Backend-Abhaengigkeiten ..."
        & $venvPython -m pip install --disable-pip-version-check -r backend\requirements.txt -c backend\constraints.txt
        if ($LASTEXITCODE -eq 0) { Set-Content -Path $backendStamp -Value $wanted -NoNewline -Encoding ascii }
        elseif (Test-Path $backendStamp) { Write-Warning 'Abhaengigkeiten konnten nicht aktualisiert werden (kein Internet?). Starte mit dem vorhandenen Stand.' }
        else { throw 'Backend-Abhaengigkeiten fehlen und konnten nicht installiert werden.' }
    }

    # Oberflaeche nur bei geaenderten Quellen bauen.
    $modulesStamp = Join-Path $root 'frontend\node_modules\.dkhub-lock'
    $buildStamp = Join-Path $root 'frontend\dist\.dkhub-build'
    $lock = Get-Fingerprint @('frontend/package-lock.json')
    $sources = Get-Fingerprint @('frontend/package-lock.json', 'frontend/index.html', 'frontend/vite.config.js', 'frontend/src', 'frontend/public')
    if (-not (Test-Stamp $buildStamp $sources)) {
        $built = $false
        if ((Get-Command node -ErrorAction SilentlyContinue) -and (Get-Command npm -ErrorAction SilentlyContinue)) {
            Write-Host "`nBaue die Oberflaeche ..."
            Push-Location (Join-Path $root 'frontend')
            try {
                $ok = $true
                if (-not (Test-Stamp $modulesStamp $lock)) {
                    npm ci --ignore-scripts --no-audit --no-fund
                    $ok = $LASTEXITCODE -eq 0
                    if ($ok) { Set-Content -Path $modulesStamp -Value $lock -NoNewline -Encoding ascii }
                }
                if ($ok) {
                    npm run build
                    if ($LASTEXITCODE -eq 0) { Set-Content -Path $buildStamp -Value $sources -NoNewline -Encoding ascii; $built = $true }
                }
            }
            finally { Pop-Location }
        }
        if (-not $built) {
            if (Test-Path (Join-Path $root 'frontend\dist\index.html')) { Write-Warning 'Die Oberflaeche konnte nicht neu gebaut werden. Starte mit dem vorhandenen Build.' }
            else { throw 'Die Oberflaeche fehlt und konnte nicht gebaut werden. Node.js 24 mit npm und einmal Internet sind noetig.' }
        }
    }
}
if (-not (Test-Path $venvPython)) { throw 'backend\.venv fehlt. Ohne DKHUB_SKIP_INSTALL=1 starten.' }

# Daten einmalig aus dem Projektordner verschieben. Bei einem Fehler bleiben die alten Ordner in Gebrauch.
& $venvPython -m director.migrate_data
if ($LASTEXITCODE -ne 0) { Write-Warning 'Daten bleiben vorerst in backend\.local und director\.local.' }
if ($env:DKHUB_INSTALL_ONLY -eq '1') { Write-Host 'Installation abgeschlossen.'; return }

# Nur eigene, frueher gestartete DKHub-Prozesse beenden. Fremde Programme bleiben unangetastet.
function Stop-OwnListeners {
    param([int]$LocalPort, [string]$Module)
    $listeners = Get-NetTCPConnection -LocalPort $LocalPort -State Listen -ErrorAction SilentlyContinue
    foreach ($procId in ($listeners | Select-Object -ExpandProperty OwningProcess -Unique)) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue
        $commandLine = if ($proc) { [string]$proc.CommandLine } else { '' }
        if ($commandLine -match 'uvicorn' -and $commandLine -match [regex]::Escape($Module)) {
            Write-Host "Beende frueheren DKHub-Prozess auf Port ${LocalPort} (PID $procId)"
            Stop-Process -Id $procId -Force
        } else {
            $name = if ($proc) { $proc.Name } else { "PID $procId" }
            throw "Port $LocalPort ist von einem anderen Programm belegt ($name). Beende es oder waehle mit DKHUB_PORT/DKDIRECTOR_PORT einen anderen Port."
        }
    }
}

# Docker fehlt: Docker Desktop mit winget installieren. Nur bei einem Start von Hand, weil Windows nach
# Administratorrechten fragt und der Autostart-Ueberwacher einen Fehlschlag sonst alle 10 Sekunden wiederholt.
function Install-DockerDesktop {
    $command = 'winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements'
    if ($env:DKHUB_SUPERVISED -eq '1' -or $env:DKHUB_SKIP_DOCKER_INSTALL -eq '1') { throw "Docker fehlt. Einmal von Hand installieren: $command" }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw 'Docker fehlt und winget ist nicht verfuegbar. Docker Desktop installieren: https://docs.docker.com/desktop/setup/install/windows-install/'
    }
    Write-Host "`nDocker fehlt. Installiere Docker Desktop (Windows fragt nach Administratorrechten) ..."
    winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "Docker Desktop konnte nicht installiert werden (Code $LASTEXITCODE). Von Hand: $command" }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker Desktop ist installiert. Melde dich einmal ab und wieder an (bei WSL-Erstinstallation: Neustart) und starte start.ps1 erneut.'
    }
}

# Docker laeuft nicht: Docker Desktop starten, ohne zu warten. DKDirector meldet, sobald Docker antwortet.
function Start-DockerIfStopped {
    docker version --format '{{.Server.Version}}' *> $null
    if ($LASTEXITCODE -eq 0) { return }
    Write-Host 'Docker laeuft nicht. Starte Docker Desktop ...'
    docker desktop start --detach *> $null
    if ($LASTEXITCODE -ne 0) {
        $exe = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (Test-Path $exe) { Start-Process -FilePath $exe } else { Write-Warning 'Docker Desktop konnte nicht gestartet werden. Bitte von Hand starten.' }
    }
}

$enableDirector = $env:DKHUB_ENABLE_DIRECTOR -eq '1'
$directorProc = $null

try {
    Stop-OwnListeners -LocalPort ([int]$port) -Module 'main:app'

    if ($enableDirector) {
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Install-DockerDesktop }
        Start-DockerIfStopped
        if (-not $env:DKHUB_ADMIN_PASSWORD -or -not $env:DKDIRECTOR_BIND_IP) {
            throw 'Fuer DKDirector bitte DKDIRECTOR_BIND_IP und DKHUB_ADMIN_PASSWORD setzen. Dienste verlangen immer das Passwort.'
        }
        # Ein Dienststart (Aufgabenplanung) kann ein festes Token in der .env setzen; sonst eines pro Start.
        if (-not $env:DKDIRECTOR_TOKEN) { $env:DKDIRECTOR_TOKEN = (& $venvPython -c 'import secrets; print(secrets.token_urlsafe(32))').Trim() }
        $env:DKDIRECTOR_PORT = if ($env:DKDIRECTOR_PORT) { $env:DKDIRECTOR_PORT } else { '8765' }
        Stop-OwnListeners -LocalPort ([int]$env:DKDIRECTOR_PORT) -Module 'director.main:app'

        Write-Host "`nStarte DKDirector auf 127.0.0.1:$($env:DKDIRECTOR_PORT) ..."
        $directorProc = Start-Process -FilePath $venvPython -PassThru -NoNewWindow `
            -WorkingDirectory $root `
            -ArgumentList '-m', 'uvicorn', 'director.main:app', '--app-dir', $root, '--host', '127.0.0.1', '--port', $env:DKDIRECTOR_PORT

        $ready = $false
        for ($i = 0; $i -lt 30 -and -not $directorProc.HasExited; $i++) {
            try {
                Invoke-WebRequest "http://127.0.0.1:$($env:DKDIRECTOR_PORT)/health" -UseBasicParsing -TimeoutSec 1 `
                    -Headers @{ 'X-Director-Token' = $env:DKDIRECTOR_TOKEN } | Out-Null
                $ready = $true; break
            } catch { Start-Sleep -Seconds 1 }
        }
        if (-not $ready) { throw 'DKDirector konnte nicht gestartet werden.' }
    }

    # The address people open: the public name or the server's LAN address, so links, sign-in cookies of the apps
    # and shared links all use the same host. localhost only without either.
    $shownHost = if ($env:DKHUB_PUBLIC_HOST) { $env:DKHUB_PUBLIC_HOST } elseif ($env:DKDIRECTOR_BIND_IP) { $env:DKDIRECTOR_BIND_IP } else { 'localhost' }
    $shownPort = if ($port -ne '80') { ":$port" } else { '' }
    Write-Host "`nDKHub startet auf http://$shownHost$shownPort/ - Beenden mit Strg+C.`n"
    Set-Location (Join-Path $root 'backend')
    & $venvPython -m uvicorn main:app --host $hostAddress --port $port
    $exitCode = $LASTEXITCODE
}
finally {
    if ($directorProc) {
        # backend\.venv\Scripts\python.exe is only a launcher that starts the real interpreter as a child.
        # Stopping the launcher alone would leave DKDirector running, so end the whole process tree.
        if (-not $directorProc.HasExited) { taskkill.exe /PID $directorProc.Id /T /F 2>&1 | Out-Null }
        try { Stop-OwnListeners -LocalPort ([int]$env:DKDIRECTOR_PORT) -Module 'director.main:app' } catch { }
    }
}
# A crash must reach the supervisor (deploy/windows/run-dkhub.ps1) as a failure.
exit $(if ($null -ne $exitCode) { $exitCode } else { 1 })

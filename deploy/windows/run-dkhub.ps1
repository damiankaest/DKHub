# Haelt DKHub ohne Konsole am Laufen und schreibt die Ausgabe in eine Logdatei. Wird von der Aufgabenplanung
# aufgerufen (siehe install-autostart.ps1). Endet DKHub, startet es nach 10 Sekunden erneut.
# Anhalten: .\deploy\windows\install-autostart.ps1 -Stop (legt die Datei 'stop' im Log-Ordner an).
$ErrorActionPreference = 'Continue'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')

# Das Datenverzeichnis kann in der Umgebung oder in der .env stehen; hier nur fuer den Ort der Logdatei.
$dataDir = if ($env:DKHUB_DATA_DIR) { $env:DKHUB_DATA_DIR } else { Join-Path $env:LOCALAPPDATA 'DKHub' }
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile -Encoding UTF8) {
        if ($line -match '^\s*DKHUB_DATA_DIR\s*=\s*(.*?)\s*$' -and $Matches[1]) { $dataDir = $Matches[1] -replace '^(["''])(.*)\1$', '$2' }
    }
}
$logs = Join-Path $dataDir 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$log = Join-Path $logs 'dkhub.log'
$stop = Join-Path $logs 'stop'
Remove-Item $stop -ErrorAction SilentlyContinue
$start = Join-Path $root 'start.ps1'
# Tells start.ps1 that nobody can answer an installer prompt here.
$env:DKHUB_SUPERVISED = '1'

while (-not (Test-Path $stop)) {
    # Einfache Rotation: ab 10 MB wird die Datei zu dkhub.1.log, hoechstens fuenf alte Dateien.
    if ((Test-Path $log) -and (Get-Item $log).Length -gt 10MB) {
        for ($i = 4; $i -ge 1; $i--) {
            $old = Join-Path $logs "dkhub.$i.log"
            if (Test-Path $old) { Move-Item $old (Join-Path $logs "dkhub.$($i + 1).log") -Force }
        }
        Move-Item $log (Join-Path $logs 'dkhub.1.log') -Force
    }
    Add-Content -Path $log -Value "`n===== $(Get-Date -Format s) DKHub-Start =====" -Encoding utf8
    # Umleitung auf Prozessebene: Das Kind sieht normale stdout/stderr-Handles und macht aus
    # stderr-Zeilen von pip, npm oder uvicorn keine PowerShell-Fehler.
    cmd.exe /d /c "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$start`" >> `"$log`" 2>&1"
    Add-Content -Path $log -Value "===== $(Get-Date -Format s) DKHub beendet (Code $LASTEXITCODE) =====" -Encoding utf8
    if (Test-Path $stop) { break }
    Start-Sleep -Seconds 10
}
Remove-Item $stop -ErrorAction SilentlyContinue

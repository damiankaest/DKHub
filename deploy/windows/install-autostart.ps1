# Richtet den automatischen Start von DKHub (mit DKDirector, falls in der .env aktiviert) unter Windows ein.
#   .\deploy\windows\install-autostart.ps1            Aufgabe anlegen oder aktualisieren
#   .\deploy\windows\install-autostart.ps1 -Stop      laufendes DKHub anhalten (startet bei der naechsten Anmeldung wieder)
#   .\deploy\windows\install-autostart.ps1 -Remove    anhalten und Aufgabe entfernen
#   .\deploy\windows\install-autostart.ps1 -Unregister nur die Aufgabe entfernen, DKHub laeuft weiter (Schalter in DKHub)
# Die Aufgabe startet bei der Anmeldung des aktuellen Benutzers, weil Docker Desktop ebenfalls erst nach
# der Anmeldung laeuft. Fuer einen Neustart ohne Eingriff: automatische Anmeldung einrichten oder auf Linux
# mit Docker Engine und systemd wechseln (deploy/linux).
param([switch]$Stop, [switch]$Remove, [switch]$Unregister)
$ErrorActionPreference = 'Stop'
$taskName = 'DKHub'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')

function Stop-DKHub {
    $dataDir = if ($env:DKHUB_DATA_DIR) { $env:DKHUB_DATA_DIR } else { Join-Path $env:LOCALAPPDATA 'DKHub' }
    $envFile = Join-Path $root '.env'
    if (Test-Path $envFile) {
        foreach ($line in Get-Content $envFile -Encoding UTF8) {
            if ($line -match '^\s*DKHUB_DATA_DIR\s*=\s*(.*?)\s*$' -and $Matches[1]) { $dataDir = $Matches[1] -replace '^(["''])(.*)\1$', '$2' }
        }
    }
    $logs = Join-Path $dataDir 'logs'
    New-Item -ItemType Directory -Force -Path $logs | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $logs 'stop') | Out-Null
    # Nur die uvicorn-Prozesse dieses Projektordners; der Ueberwacher endet dann von selbst.
    # backend\.venv\Scripts\python.exe ist nur ein Starter: Der eigentliche Server ist sein Kindprozess und
    # traegt den venv-Pfad nicht in der Befehlszeile. Deshalb den ganzen Baum ab dem Starter beenden.
    $venv = [regex]::Escape((Join-Path $root 'backend\.venv'))
    $python = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'")
    $servers = $python | Where-Object { $_.CommandLine -match 'uvicorn' -and $_.CommandLine -match '(director\.)?main:app' }
    $own = $servers | Where-Object {
        $parentId = $_.ParentProcessId
        $parent = $python | Where-Object ProcessId -eq $parentId
        $_.CommandLine -match $venv -or ($parent -and $parent.CommandLine -match $venv)
    }
    foreach ($proc in $own) {
        # Over cmd, so a process that already ended with its parent is no PowerShell error under 'Stop'.
        cmd.exe /d /c "taskkill /PID $($proc.ProcessId) /T /F >nul 2>&1"
        Write-Host "Beendet: PID $($proc.ProcessId)"
    }
}

if ($Unregister) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Aufgabe '$taskName' entfernt. DKHub laeuft bis zum naechsten Beenden weiter."
    return
}

if ($Stop -or $Remove) {
    Stop-DKHub
    if ($Remove) {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
        Write-Host "Aufgabe '$taskName' entfernt."
    }
    return
}

$runner = Join-Path $PSScriptRoot 'run-dkhub.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`"" `
    -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
# Docker Desktop braucht nach der Anmeldung einen Moment; DKHub selbst wartet nicht auf Docker.
$trigger.Delay = 'PT30S'
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description 'Startet DKHub und DKDirector nach der Anmeldung und nach einem Absturz.' -Force | Out-Null
Write-Host "Aufgabe '$taskName' eingerichtet. Log: %LOCALAPPDATA%\DKHub\logs\dkhub.log (oder DKHUB_DATA_DIR\logs)."

# Docker Desktop muss nicht selbst automatisch starten: start.ps1 startet es, wenn DKDirector aktiviert ist.
$winlogon = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon' -ErrorAction SilentlyContinue
if ($winlogon.AutoAdminLogon -ne '1') {
    Write-Warning 'Ohne automatische Anmeldung starten Docker und DKHub erst, wenn sich jemand anmeldet.'
}

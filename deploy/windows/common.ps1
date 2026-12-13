# Gemeinsame Funktionen fuer das Taskleisten-Symbol (dkhub-control.ps1) und den Installer (Install-DKHub.ps1).
# Wird mit ". common.ps1" eingebunden. Nichts hier startet oder beendet etwas von selbst.

if (-not $script:Root) { $script:Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path }

function Read-DotEnv {
    $map = @{}
    $file = Join-Path $script:Root '.env'
    if (Test-Path $file) {
        foreach ($line in Get-Content $file -Encoding UTF8) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
                $map[$Matches[1]] = $Matches[2] -replace '^(["''])(.*)\1$', '$2'
            }
        }
    }
    return $map
}

function Get-DataDir {
    $envMap = Read-DotEnv
    if ($env:DKHUB_DATA_DIR) { return $env:DKHUB_DATA_DIR }
    if ($envMap['DKHUB_DATA_DIR']) { return $envMap['DKHUB_DATA_DIR'] }
    return (Join-Path $env:LOCALAPPDATA 'DKHub')
}

function Get-HubPort {
    $envMap = Read-DotEnv
    if ($env:DKHUB_PORT) { return [int]$env:DKHUB_PORT }
    if ($envMap['DKHUB_PORT']) { return [int]$envMap['DKHUB_PORT'] }
    return 8000
}

# The address DKHub is reached under: the name from DKHUB_PUBLIC_HOST, else the server's LAN address
# (DKDIRECTOR_BIND_IP). Same as the links of the apps; localhost only if neither is set.
function Get-HubUrl {
    $envMap = Read-DotEnv
    $name = if ($env:DKHUB_PUBLIC_HOST) { $env:DKHUB_PUBLIC_HOST } elseif ($envMap['DKHUB_PUBLIC_HOST']) { $envMap['DKHUB_PUBLIC_HOST'] } elseif ($envMap['DKDIRECTOR_BIND_IP']) { $envMap['DKDIRECTOR_BIND_IP'] } else { 'localhost' }
    $port = Get-HubPort
    return "http://$name$(if ($port -ne 80) { ":$port" })/"
}

function Test-Port([int]$Port, [string]$Address = '127.0.0.1') {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $attempt = $client.BeginConnect($Address, $Port, $null, $null)
        return ($attempt.AsyncWaitHandle.WaitOne(400) -and $client.Connected)
    } catch { return $false }
    finally { $client.Close() }
}

function Get-Supervisor {
    $escaped = [regex]::Escape($script:Root)
    return @(Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'run-dkhub' -and $_.CommandLine -match $escaped })
}

function Get-DKHubStatus {
    $envMap = Read-DotEnv
    $directorOn = ($envMap['DKHUB_ENABLE_DIRECTOR'] -eq '1')
    $port = Get-HubPort
    $hub = Test-Port $port
    $director = if ($directorOn) { Test-Port 8765 } else { $true }
    $state = if ($hub -and $director) { 'running' } elseif ($hub -or $director) { 'partial' } else { 'stopped' }
    return [pscustomobject]@{
        State = $state; Hub = $hub; Director = $director; DirectorEnabled = $directorOn
        Port = $port; Supervisor = @(Get-Supervisor).Count -gt 0
    }
}

function Start-DKHub {
    if (@(Get-Supervisor).Count -gt 0) { return 'DKHub wird bereits ueberwacht.' }
    Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -WorkingDirectory $script:Root -ArgumentList @(
        '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass',
        '-File', (Join-Path $script:Root 'deploy\windows\run-dkhub.ps1'))
    return 'DKHub wird gestartet.'
}

function Wait-PortsFree([int]$Seconds = 25) {
    $port = Get-HubPort
    for ($i = 0; $i -lt $Seconds; $i++) {
        if (-not (Test-Port $port) -and -not (Test-Port 8765)) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Stop-DKHub {
    # Der Stopp-Befehl endet nur Prozesse dieses Projektordners (siehe install-autostart.ps1).
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $script:Root 'deploy\windows\install-autostart.ps1') -Stop | Out-Null
    if (Wait-PortsFree) { return 'DKHub wurde beendet.' }
    return 'DKHub wurde angehalten, ein Port ist noch belegt.'
}

function Restart-DKHub {
    Stop-DKHub | Out-Null
    Start-DKHub
}

function Find-Git {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git) { return $git.Source }
    foreach ($path in "$env:ProgramFiles\Git\cmd\git.exe", "${env:ProgramFiles(x86)}\Git\cmd\git.exe") { if (Test-Path $path) { return $path } }
    return $null
}

function Invoke-Git {
    $git = Find-Git
    if (-not $git) { throw 'Git ist nicht installiert.' }
    $output = & $git -C $script:Root @args 2>&1
    return [pscustomobject]@{ Code = $LASTEXITCODE; Text = (($output | ForEach-Object { "$_" }) -join "`n").Trim() }
}

function Get-DKHubVersion {
    if (-not (Find-Git) -or -not (Test-Path (Join-Path $script:Root '.git'))) { return 'unbekannt (kein Git)' }
    $describe = Invoke-Git describe --tags --always --dirty
    $date = Invoke-Git log -1 --format=%cd --date=format:%d.%m.%Y
    return "$($describe.Text) ($($date.Text))"
}

function Get-UpdateInfo {
    # state: current | behind | dirty | diverged | nogit | error
    if (-not (Find-Git) -or -not (Test-Path (Join-Path $script:Root '.git'))) { return @{ state = 'nogit'; message = 'Dieser Ordner ist kein Git-Projekt. Updates gibt es nur mit Git.' } }
    $branch = (Invoke-Git rev-parse --abbrev-ref HEAD).Text
    $upstream = Invoke-Git rev-parse --abbrev-ref '@{u}'
    if ($upstream.Code -ne 0) { return @{ state = 'error'; message = "Der Zweig $branch hat keinen Ursprung auf GitHub." } }
    $fetch = Invoke-Git fetch --quiet
    if ($fetch.Code -ne 0) { return @{ state = 'error'; message = "Abruf fehlgeschlagen (kein Internet?): $($fetch.Text)" } }
    $behind = [int](Invoke-Git rev-list --count 'HEAD..@{u}').Text
    $ahead = [int](Invoke-Git rev-list --count '@{u}..HEAD').Text
    $dirty = (Invoke-Git status --porcelain).Text
    if ($behind -eq 0) { return @{ state = 'current'; behind = 0; ahead = $ahead; message = 'DKHub ist aktuell.' } }
    if ($ahead -gt 0) { return @{ state = 'diverged'; behind = $behind; ahead = $ahead; message = "$behind neue und $ahead eigene Aenderungen: Das laesst sich nicht automatisch zusammenfuehren. Fuehre es mit git von Hand zusammen." } }
    if ($dirty) { return @{ state = 'dirty'; behind = $behind; ahead = 0; message = "$behind neue Version(en) vorhanden, aber du hast nicht gespeicherte Aenderungen. Committe sie zuerst." } }
    return @{ state = 'behind'; behind = $behind; ahead = 0; message = "$behind neue Version(en) vorhanden." }
}

function Invoke-Update {
    $info = Get-UpdateInfo
    if ($info.state -ne 'behind') { return $info.message }
    $before = (Invoke-Git rev-parse --short HEAD).Text
    $merge = Invoke-Git merge --ff-only '@{u}'
    if ($merge.Code -ne 0) { return "Update abgebrochen: $($merge.Text)" }
    $after = (Invoke-Git rev-parse --short HEAD).Text
    $wasRunning = (Get-DKHubStatus).State -ne 'stopped'
    $log = Join-Path (Get-DataDir) 'logs\update.log'
    New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null
    Add-Content -Path $log -Encoding utf8 -Value "`n== $(Get-Date -Format s) Update $before -> $after"
    # Neue Pakete und die Oberflaeche installiert start.ps1 selbst, wenn sich Anforderungen oder Quellen geaendert haben.
    $env:DKHUB_INSTALL_ONLY = '1'
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $script:Root 'start.ps1') *>> $log
    $code = $LASTEXITCODE
    Remove-Item Env:DKHUB_INSTALL_ONLY -ErrorAction SilentlyContinue
    if ($code -ne 0) { return "Version $after ist geladen, die Installation der Pakete schlug aber fehl (siehe $log). DKHub wurde nicht neu gestartet. Zurueck zu $before mit: git reset --hard $before" }
    if ($wasRunning) { Restart-DKHub | Out-Null }
    return "Aktualisiert von $before auf $after$(if ($wasRunning) { ' und neu gestartet' }). Zurueck zu $before mit: git reset --hard $before"
}

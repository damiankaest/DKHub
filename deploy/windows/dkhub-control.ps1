# DKHub in der Taskleiste: Symbol neben der Uhr mit Status, Starten, Stoppen, Neu starten und Updates.
#   dkhub-control.ps1                 Symbol starten (Standard, ohne Fenster)
#   dkhub-control.ps1 -Action status | start | stop | restart | version | check-update | update
param([ValidateSet('tray', 'status', 'start', 'stop', 'restart', 'version', 'check-update', 'update')][string]$Action = 'tray')
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'common.ps1')

switch ($Action) {
    'status' {
        $s = Get-DKHubStatus
        "state=$($s.State)"; "hub=$($s.Hub)"; "director=$($s.Director)"; "port=$($s.Port)"; "supervisor=$($s.Supervisor)"
        return
    }
    'start' { Start-DKHub; return }
    'stop' { Stop-DKHub; return }
    'restart' { Restart-DKHub; return }
    'version' { Get-DKHubVersion; return }
    'check-update' { $i = Get-UpdateInfo; "state=$($i.state)"; "behind=$($i.behind)"; "message=$($i.message)"; return }
    'update' { Invoke-Update; return }
}

# ---- Symbol in der Taskleiste ----
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace DKHub -Name Native -MemberDefinition '[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool DestroyIcon(System.IntPtr handle);'
[System.Windows.Forms.Application]::EnableVisualStyles()

$created = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\DKHubTray', [ref]$created)
if (-not $created) { return }  # Das Symbol laeuft schon.

$logo = [System.Drawing.Image]::FromFile((Join-Path $script:Root 'frontend\public\icon-192.png'))
$handles = @{}
function Get-StatusIcon([string]$State) {
    if ($handles[$State]) { return $handles[$State].Icon }
    $bitmap = New-Object System.Drawing.Bitmap 32, 32
    $g = [System.Drawing.Graphics]::FromImage($bitmap)
    $g.SmoothingMode = 'AntiAlias'; $g.InterpolationMode = 'HighQualityBicubic'
    $g.DrawImage($logo, 0, 0, 32, 32)
    $color = switch ($State) { 'running' { '#2fbf71' } 'partial' { '#e6a23c' } default { '#d64545' } }
    $brush = New-Object System.Drawing.SolidBrush ([System.Drawing.ColorTranslator]::FromHtml($color))
    $ring = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::White)
    $g.FillEllipse($ring, 17, 17, 15, 15); $g.FillEllipse($brush, 19, 19, 11, 11)
    $g.Dispose()
    $handle = $bitmap.GetHicon()
    $handles[$State] = @{ Handle = $handle; Icon = [System.Drawing.Icon]::FromHandle($handle) }
    return $handles[$State].Icon
}

$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Visible = $true
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$tray.ContextMenuStrip = $menu

function Add-Item([string]$Text, [scriptblock]$Click) {
    $item = New-Object System.Windows.Forms.ToolStripMenuItem $Text
    if ($Click) { $item.Add_Click($Click) }
    [void]$menu.Items.Add($item)
    return $item
}

$header = Add-Item 'DKHub' $null; $header.Enabled = $false; $header.Font = New-Object System.Drawing.Font($header.Font, [System.Drawing.FontStyle]::Bold)
$versionItem = Add-Item ('Version ' + (Get-DKHubVersion)) $null; $versionItem.Enabled = $false
[void]$menu.Items.Add('-')
$openItem = Add-Item 'DKHub öffnen' { Start-Process "http://localhost:$((Get-HubPort))/" }
[void]$menu.Items.Add('-')
$jobs = New-Object System.Collections.ArrayList
$script:updateBehind = 0

function Start-Background([string]$Title, [string]$Arguments, [bool]$Silent = $false) {
    $out = [System.IO.Path]::GetTempFileName()
    $process = Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -PassThru -RedirectStandardOutput $out -ArgumentList (
        "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$PSCommandPath`" $Arguments")
    [void]$jobs.Add(@{ Process = $process; Out = $out; Title = $Title; Kind = $Arguments; Silent = $Silent })
    if (-not $Silent) { $tray.ShowBalloonTip(2500, 'DKHub', $Title, 'Info') }
}

$startItem = Add-Item 'Starten' { Start-Background 'DKHub wird gestartet ...' '-Action start' }
$stopItem = Add-Item 'Stoppen' { Start-Background 'DKHub wird beendet ...' '-Action stop' }
$restartItem = Add-Item 'Neu starten' { Start-Background 'DKHub wird neu gestartet ...' '-Action restart' }
[void]$menu.Items.Add('-')
$updateItem = Add-Item 'Nach Updates suchen ...' { Start-Background 'Suche nach Updates ...' '-Action check-update' }
Add-Item 'Protokoll öffnen' {
    $log = Join-Path (Get-DataDir) 'logs\dkhub.log'
    if (Test-Path $log) { Start-Process notepad.exe $log } else { Start-Process explorer.exe (Get-DataDir) }
} | Out-Null
Add-Item 'Datenordner öffnen' { New-Item -ItemType Directory -Force -Path (Get-DataDir) | Out-Null; Start-Process explorer.exe (Get-DataDir) } | Out-Null
Add-Item 'Projektordner öffnen' { Start-Process explorer.exe $script:Root } | Out-Null
[void]$menu.Items.Add('-')
Add-Item 'Symbol beenden (DKHub läuft weiter)' {
    $timer.Stop(); $tray.Visible = $false; [System.Windows.Forms.Application]::Exit()
} | Out-Null

$tray.Add_DoubleClick({ Start-Process "http://localhost:$((Get-HubPort))/" })

function Update-Status {
    $s = Get-DKHubStatus
    $label = switch ($s.State) { 'running' { 'läuft' } 'partial' { 'läuft teilweise' } default { 'gestoppt' } }
    $header.Text = "DKHub $label"
    $tray.Icon = Get-StatusIcon $s.State
    $tray.Text = "DKHub $label" + $(if ($script:updateBehind -gt 0) { " - Update da" } else { '' })
    $startItem.Enabled = $s.State -ne 'running' -and -not $s.Supervisor
    $stopItem.Enabled = $s.State -ne 'stopped' -or $s.Supervisor
    $restartItem.Enabled = $true
    $updateItem.Text = if ($script:updateBehind -gt 0) { "Update installieren ($($script:updateBehind) neu) ..." } else { 'Nach Updates suchen ...' }
}

function Read-Result($Job) {
    $text = ''
    try { $text = (Get-Content $Job.Out -Raw -ErrorAction Stop) } catch { }
    Remove-Item $Job.Out -ErrorAction SilentlyContinue
    return "$text".Trim()
}

function Complete-Job($Job) {
    $text = Read-Result $Job
    switch -Wildcard ($Job.Kind) {
        '-Action check-update' {
            $fields = @{}; foreach ($line in $text -split "`r?`n") { if ($line -match '^(\w+)=(.*)$') { $fields[$Matches[1]] = $Matches[2] } }
            $script:updateBehind = if ($fields['state'] -eq 'behind') { [int]$fields['behind'] } else { 0 }
            if ($Job.Silent) {
                if ($script:updateBehind -gt 0) { $tray.ShowBalloonTip(6000, 'DKHub Update', "$($fields['message']) Rechtsklick auf das Symbol zum Installieren.", 'Info') }
            } elseif ($fields['state'] -eq 'behind') {
                $answer = [System.Windows.Forms.MessageBox]::Show("$($fields['message'])`n`nJetzt installieren? DKHub startet dabei kurz neu.", 'DKHub Update', 'YesNo', 'Question')
                if ($answer -eq 'Yes') { Start-Background 'Update wird installiert ...' '-Action update' }
            } else {
                [System.Windows.Forms.MessageBox]::Show($fields['message'], 'DKHub Update', 'OK', $(if ($fields['state'] -eq 'current') { 'Information' } else { 'Warning' })) | Out-Null
            }
        }
        '-Action update' {
            $script:updateBehind = 0
            $versionItem.Text = 'Version ' + (Get-DKHubVersion)
            [System.Windows.Forms.MessageBox]::Show($text, 'DKHub Update', 'OK', 'Information') | Out-Null
        }
        default { if ($text) { $tray.ShowBalloonTip(3000, 'DKHub', $text, 'Info') } }
    }
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 4000
$ticks = 0
$timer.Add_Tick({
    $script:ticks++
    for ($i = $jobs.Count - 1; $i -ge 0; $i--) {
        if ($jobs[$i].Process.HasExited) { $job = $jobs[$i]; $jobs.RemoveAt($i); Complete-Job $job }
    }
    Update-Status
    # Alle sechs Stunden still nach Updates sehen; gemeldet wird nur, wenn eines da ist.
    if ($script:ticks % 5400 -eq 2 -and $jobs.Count -eq 0) { Start-Background 'Suche nach Updates ...' '-Action check-update' $true }
})
Update-Status
$timer.Start()
[System.Windows.Forms.Application]::Run()

$tray.Dispose()
foreach ($entry in $handles.Values) { [void][DKHub.Native]::DestroyIcon($entry.Handle) }
$mutex.ReleaseMutex()

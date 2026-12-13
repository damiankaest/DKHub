# DKHub installieren: Assistent mit Fenster (Doppelklick auf Install-DKHub.cmd im Projektordner).
#   Install-DKHub.ps1                 Assistent
#   Install-DKHub.ps1 -Check          nur pruefen, was fehlt
#   Install-DKHub.ps1 -Silent         ohne Fenster mit den Standardwerten
# Optionen: -NoWinget (fehlende Programme nicht installieren), -NoAutostart, -NoShortcuts, -NoLaunch,
#           -AdminPassword <text>, -StartMenuDir/-StartupDir <Ordner> (zum Testen), -ScreenshotDir <Ordner>.
# Mehrfach ausfuehrbar: Es werden nur fehlende Dinge ergaenzt, bestehende Einstellungen bleiben unberuehrt.
param(
    [switch]$Check, [switch]$Silent, [switch]$NoWinget, [switch]$NoAutostart, [switch]$NoShortcuts, [switch]$NoLaunch,
    [string]$AdminPassword = '', [string]$StartMenuDir = '', [string]$StartupDir = '', [string]$ScreenshotDir = ''
)
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'common.ps1')
$gui = -not ($Silent -or $Check)
if ($gui -or $ScreenshotDir) { Add-Type -AssemblyName System.Windows.Forms, System.Drawing; [System.Windows.Forms.Application]::EnableVisualStyles() }

# ---------- Ausgabe ----------
$script:logBox = $null
function Pump { if ($script:logBox) { [System.Windows.Forms.Application]::DoEvents() } }
function Write-Log([string]$Text) {
    if ($script:logBox) { $script:logBox.AppendText($Text + "`r`n"); Pump } else { Write-Host $Text }
}

function Read-New([string]$Path, [ref]$Position) {
    try {
        $stream = [System.IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
        try {
            [void]$stream.Seek($Position.Value, 'Begin')
            $buffer = New-Object byte[] ($stream.Length - $Position.Value)
            $count = $stream.Read($buffer, 0, $buffer.Length)
            $Position.Value += $count
            return [System.Text.Encoding]::UTF8.GetString($buffer, 0, $count)
        } finally { $stream.Close() }
    } catch { return '' }
}

# Fuehrt ein Programm ohne Fenster aus und zeigt seine Ausgabe laufend an.
function Invoke-Step([string]$Title, [string]$File, [string]$Arguments, [hashtable]$Environment = @{}) {
    Write-Log "== $Title"
    $out = [System.IO.Path]::GetTempFileName(); $err = [System.IO.Path]::GetTempFileName()
    foreach ($key in $Environment.Keys) { Set-Item "Env:$key" $Environment[$key] }
    try {
        $process = Start-Process -FilePath $File -ArgumentList $Arguments -WindowStyle Hidden -PassThru -WorkingDirectory $script:Root `
            -RedirectStandardOutput $out -RedirectStandardError $err
        $outPos = 0; $errPos = 0
        do {
            $done = $process.HasExited
            foreach ($text in (Read-New $out ([ref]$outPos)), (Read-New $err ([ref]$errPos))) {
                foreach ($line in ($text -split "`r?`n")) { if ($line.Trim()) { Write-Log ('   ' + $line.TrimEnd()) } }
            }
            Pump; if (-not $done) { Start-Sleep -Milliseconds 250 }
        } while (-not $done)
        # Ohne WaitForExit bleibt ExitCode leer, wenn zuvor nur HasExited abgefragt wurde.
        $process.WaitForExit()
        return [int]$process.ExitCode
    } finally {
        foreach ($key in $Environment.Keys) { Remove-Item "Env:$key" -ErrorAction SilentlyContinue }
        Remove-Item $out, $err -ErrorAction SilentlyContinue
    }
}

# ---------- Voraussetzungen ----------
function Invoke-Quiet([scriptblock]$Command) { try { $r = & $Command 2>$null; if ($LASTEXITCODE -eq 0) { return ("$r").Trim() } } catch { } return $null }

function Get-Prerequisites {
    $python = Invoke-Quiet { py -3.12 --version }
    $node = Invoke-Quiet { node --version }
    $npm = Invoke-Quiet { npm --version }
    $git = if (Find-Git) { Invoke-Quiet { & (Find-Git) --version } } else { $null }
    $docker = Invoke-Quiet { docker --version }
    $winget = [bool](Get-Command winget -ErrorAction SilentlyContinue)
    $nodeOk = $node -and ($node -match '^v24\.')
    return @(
        [pscustomobject]@{ Name = 'Python 3.12'; Ok = [bool]$python; Detail = $(if ($python) { $python } else { 'fehlt' }); Winget = 'Python.Python.3.12'; Needed = $true }
        [pscustomobject]@{ Name = 'Node.js 24'; Ok = [bool]$node; Detail = $(if (-not $node) { 'fehlt' } elseif ($nodeOk) { $node } else { "$node (getestet mit v24)" }); Winget = 'OpenJS.NodeJS.LTS'; Needed = $true }
        [pscustomobject]@{ Name = 'npm'; Ok = [bool]$npm; Detail = $(if ($npm) { $npm } else { 'kommt mit Node.js' }); Winget = $null; Needed = $true }
        [pscustomobject]@{ Name = 'Git'; Ok = [bool]$git; Detail = $(if ($git) { $git } else { 'fehlt (fuer Updates)' }); Winget = 'Git.Git'; Needed = $false }
        [pscustomobject]@{ Name = 'Docker Desktop'; Ok = [bool]$docker; Detail = $(if ($docker) { $docker } else { 'fehlt (fuer Dienste)' }); Winget = 'Docker.DockerDesktop'; Needed = $false }
        [pscustomobject]@{ Name = 'winget'; Ok = $winget; Detail = $(if ($winget) { 'vorhanden' } else { 'fehlt (Installation von Hand)' }); Winget = $null; Needed = $false }
    )
}

function Update-SessionPath {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Install-Missing($Prerequisites) {
    foreach ($item in $Prerequisites | Where-Object { -not $_.Ok -and $_.Winget }) {
        $code = Invoke-Step "$($item.Name) installieren (Windows fragt nach Administratorrechten)" 'cmd.exe' "/c winget install -e --id $($item.Winget) --accept-package-agreements --accept-source-agreements"
        if ($code -ne 0) { Write-Log "   $($item.Name) konnte nicht installiert werden (Code $code). Bitte von Hand installieren." }
        Update-SessionPath
    }
}

# ---------- .env ----------
function Get-LanAddress {
    try { return (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.IPv4Address } | Select-Object -First 1).IPv4Address.IPAddress } catch { return $null }
}

function New-Password {
    $bytes = New-Object byte[] 15
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ([Convert]::ToBase64String($bytes) -replace '[+/=]', 'x')
}

# Ergaenzt nur fehlende Schluessel. Gibt ein neu erzeugtes Passwort zurueck, sonst nichts.
function Initialize-Env([string]$Password) {
    $file = Join-Path $script:Root '.env'
    $have = Read-DotEnv
    $add = @(); $generated = $null
    if (-not $have['DKHUB_ADMIN_PASSWORD']) {
        if (-not $Password) { $Password = New-Password; $generated = $Password }
        $add += "DKHUB_ADMIN_PASSWORD=$Password"
    } elseif ($Password -and $Password -ne $have['DKHUB_ADMIN_PASSWORD']) {
        Write-Log '   Das Admin-Passwort in der .env bleibt bestehen (zum Aendern die Datei bearbeiten).'
    }
    if (-not $have.ContainsKey('DKHUB_NO_AUTH')) { $add += 'DKHUB_NO_AUTH=0' }
    if (-not $have.ContainsKey('DKHUB_ENABLE_DIRECTOR')) { $add += 'DKHUB_ENABLE_DIRECTOR=1' }
    if (-not $have['DKDIRECTOR_BIND_IP']) {
        $ip = Get-LanAddress
        if ($ip) { $add += "DKDIRECTOR_BIND_IP=$ip" } else { Write-Log '   Keine LAN-Adresse gefunden: DKDIRECTOR_BIND_IP bitte in der .env eintragen.' }
    }
    if (-not $have['DKHUB_PORT']) { $add += 'DKHUB_PORT=80' }
    if ($add.Count) {
        $prefix = if ((Test-Path $file) -and (Get-Content $file -Raw) -notmatch "\n$") { "`r`n" } else { '' }
        Add-Content -Path $file -Value ($prefix + ($add -join "`r`n")) -Encoding ascii
        Write-Log ("   .env ergaenzt: " + (($add | ForEach-Object { ($_ -split '=')[0] }) -join ', '))
    } else { Write-Log '   .env ist vollstaendig.' }
    return $generated
}

# ---------- Verknuepfungen ----------
function New-IconFile {
    $png = Join-Path $script:Root 'frontend\public\icon-512.png'
    $target = Join-Path (Get-DataDir) 'dkhub.ico'
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    $source = [System.Drawing.Image]::FromFile($png)
    $bitmap = New-Object System.Drawing.Bitmap 256, 256
    $g = [System.Drawing.Graphics]::FromImage($bitmap); $g.InterpolationMode = 'HighQualityBicubic'; $g.DrawImage($source, 0, 0, 256, 256); $g.Dispose()
    $stream = New-Object System.IO.MemoryStream; $bitmap.Save($stream, [System.Drawing.Imaging.ImageFormat]::Png)
    $data = $stream.ToArray(); $bitmap.Dispose(); $source.Dispose()
    # ICO mit einem PNG-Bild (ab Windows Vista); Breite/Hoehe 0 bedeutet 256.
    $ico = New-Object System.IO.MemoryStream; $w = New-Object System.IO.BinaryWriter $ico
    $w.Write([uint16]0); $w.Write([uint16]1); $w.Write([uint16]1)
    $w.Write([byte]0); $w.Write([byte]0); $w.Write([byte]0); $w.Write([byte]0); $w.Write([uint16]1); $w.Write([uint16]32)
    $w.Write([uint32]$data.Length); $w.Write([uint32]22); $w.Write($data); $w.Flush()
    [System.IO.File]::WriteAllBytes($target, $ico.ToArray())
    return $target
}

function New-Shortcut([string]$Path, [string]$Description, [string]$Icon) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Path)
    $link.TargetPath = Join-Path $env:SystemRoot 'System32\wscript.exe'
    $link.Arguments = '"' + (Join-Path $script:Root 'deploy\windows\DKHub.vbs') + '"'
    $link.WorkingDirectory = $script:Root; $link.Description = $Description; $link.IconLocation = $Icon
    $link.Save()
}

function Install-Shortcuts([bool]$StartMenu, [bool]$Startup) {
    $icon = New-IconFile
    if ($StartMenu) {
        $dir = if ($StartMenuDir) { $StartMenuDir } else { Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs' }
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        New-Shortcut (Join-Path $dir 'DKHub.lnk') 'DKHub: Symbol in der Taskleiste' $icon
        Write-Log "   Startmenue: $(Join-Path $dir 'DKHub.lnk')"
    }
    if ($Startup) {
        $dir = if ($StartupDir) { $StartupDir } else { [Environment]::GetFolderPath('Startup') }
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        New-Shortcut (Join-Path $dir 'DKHub.lnk') 'DKHub: Symbol in der Taskleiste' $icon
        Write-Log "   Autostart des Symbols: $(Join-Path $dir 'DKHub.lnk')"
    }
}

# ---------- Ablauf ----------
function Invoke-Setup($Options) {
    $result = @{ Password = $null; Ok = $true }
    Write-Log "Projektordner: $script:Root"
    Write-Log "Datenordner:   $(Get-DataDir)"
    $prereq = Get-Prerequisites
    if ($Options.Winget -and ($prereq | Where-Object { -not $_.Ok -and $_.Winget })) {
        Install-Missing $prereq
        $prereq = Get-Prerequisites
    }
    $missing = $prereq | Where-Object { $_.Needed -and -not $_.Ok }
    if ($missing) { Write-Log ('Es fehlt noch: ' + (($missing | ForEach-Object Name) -join ', ') + '. Installiere es und starte den Assistenten erneut.'); $result.Ok = $false; return $result }

    Write-Log '== Einstellungen (.env)'
    $result.Password = Initialize-Env $Options.Password

    $code = Invoke-Step 'Pakete installieren, Oberflaeche bauen, Daten pruefen (beim ersten Mal einige Minuten)' 'powershell.exe' `
        ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + (Join-Path $script:Root 'start.ps1') + '"') @{ DKHUB_INSTALL_ONLY = '1' }
    if ($code -ne 0) { Write-Log "Die Installation ist mit Code $code fehlgeschlagen (siehe Meldungen oben)."; $result.Ok = $false; return $result }

    if ($Options.StartMenu -or $Options.TrayAtLogon) { Write-Log '== Verknuepfungen'; Install-Shortcuts $Options.StartMenu $Options.TrayAtLogon }
    if ($Options.Autostart) {
        $code = Invoke-Step 'DKHub-Autostart einrichten' 'powershell.exe' ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + (Join-Path $script:Root 'deploy\windows\install-autostart.ps1') + '"')
        if ($code -ne 0) { Write-Log "   Der Autostart konnte nicht eingerichtet werden (Code $code)." }
    }
    if ($Options.Launch) {
        Write-Log '== DKHub starten'
        Write-Log ('   ' + (Start-DKHub))
        if ($Options.TrayAtLogon -or $Options.StartMenu) {
            Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\wscript.exe') -ArgumentList ('"' + (Join-Path $script:Root 'deploy\windows\DKHub.vbs') + '"')
        }
    }
    Write-Log "`r`nFertig."
    return $result
}

# ---------- Pruefmodus und stiller Modus ----------
if ($Check) {
    $prereq = Get-Prerequisites
    $prereq | ForEach-Object { '{0,-16} {1,-8} {2}' -f $_.Name, $(if ($_.Ok) { 'ok' } else { 'FEHLT' }), $_.Detail }
    if ($prereq | Where-Object { $_.Needed -and -not $_.Ok }) { exit 1 } else { exit 0 }
}

$options = @{
    Winget = -not $NoWinget; Autostart = -not $NoAutostart; StartMenu = -not $NoShortcuts; TrayAtLogon = -not $NoShortcuts
    Launch = -not $NoLaunch; Password = $AdminPassword
}
if ($Silent) {
    $result = Invoke-Setup $options
    if ($result.Password) { Write-Host "Neues Admin-Passwort (steht in der .env): $($result.Password)" }
    exit $(if ($result.Ok) { 0 } else { 1 })
}

# ---------- Fenster ----------
$font = New-Object System.Drawing.Font('Segoe UI', 10)
$form = New-Object System.Windows.Forms.Form
$form.Text = 'DKHub installieren'; $form.ClientSize = New-Object System.Drawing.Size(660, 520); $form.StartPosition = 'CenterScreen'
$form.Font = $font; $form.FormBorderStyle = 'FixedDialog'; $form.MaximizeBox = $false; $form.BackColor = [System.Drawing.Color]::White
$icon = Join-Path (Get-DataDir) 'dkhub.ico'; if (Test-Path $icon) { $form.Icon = New-Object System.Drawing.Icon $icon }

$band = New-Object System.Windows.Forms.Panel; $band.Dock = 'Top'; $band.Height = 72; $band.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#1f2c2f')
$logoPic = New-Object System.Windows.Forms.PictureBox; $logoPic.Size = New-Object System.Drawing.Size(44, 44); $logoPic.Location = New-Object System.Drawing.Point(20, 14); $logoPic.SizeMode = 'Zoom'
$logoPic.Image = [System.Drawing.Image]::FromFile((Join-Path $script:Root 'frontend\public\icon-192.png'))
$title = New-Object System.Windows.Forms.Label; $title.ForeColor = [System.Drawing.Color]::White; $title.Location = New-Object System.Drawing.Point(76, 12)
$title.Size = New-Object System.Drawing.Size(560, 26); $title.Font = New-Object System.Drawing.Font('Segoe UI Semibold', 14)
$subtitle = New-Object System.Windows.Forms.Label; $subtitle.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#b8c9c2'); $subtitle.Location = New-Object System.Drawing.Point(78, 42); $subtitle.Size = New-Object System.Drawing.Size(560, 22)
$band.Controls.AddRange(@($logoPic, $title, $subtitle))

$pages = @()
function New-Page { $p = New-Object System.Windows.Forms.Panel; $p.Location = New-Object System.Drawing.Point(0, 72); $p.Size = New-Object System.Drawing.Size(660, 388); $p.Visible = $false; $form.Controls.Add($p); $script:pages += $p; return $p }

# Seite 1: Voraussetzungen
$page1 = New-Page
$intro = New-Object System.Windows.Forms.Label; $intro.Location = New-Object System.Drawing.Point(24, 16); $intro.Size = New-Object System.Drawing.Size(610, 44)
$intro.Text = 'Dieser Assistent richtet DKHub auf diesem Rechner ein. Zuerst prüfe ich, was schon da ist.'
$list = New-Object System.Windows.Forms.ListView; $list.Location = New-Object System.Drawing.Point(24, 64); $list.Size = New-Object System.Drawing.Size(610, 200)
$list.View = 'Details'; $list.FullRowSelect = $true; $list.HeaderStyle = 'Nonclickable'; $list.BorderStyle = 'FixedSingle'
[void]$list.Columns.Add('Programm', 150); [void]$list.Columns.Add('Status', 90); [void]$list.Columns.Add('Details', 350)
$wingetBox = New-Object System.Windows.Forms.CheckBox; $wingetBox.Location = New-Object System.Drawing.Point(24, 276); $wingetBox.Size = New-Object System.Drawing.Size(610, 28)
$wingetBox.Text = 'Fehlendes automatisch mit winget installieren (Windows fragt nach Administratorrechten)'; $wingetBox.Checked = $true
$note1 = New-Object System.Windows.Forms.Label; $note1.Location = New-Object System.Drawing.Point(24, 312); $note1.Size = New-Object System.Drawing.Size(610, 60); $note1.ForeColor = [System.Drawing.Color]::DimGray
$page1.Controls.AddRange(@($intro, $list, $wingetBox, $note1))

function Show-Prerequisites {
    $list.Items.Clear()
    $prereq = Get-Prerequisites
    foreach ($item in $prereq) {
        $row = New-Object System.Windows.Forms.ListViewItem $item.Name
        [void]$row.SubItems.Add($(if ($item.Ok) { 'ok' } elseif ($item.Needed) { 'fehlt' } else { 'optional' })); [void]$row.SubItems.Add($item.Detail)
        $row.ForeColor = if ($item.Ok) { [System.Drawing.Color]::SeaGreen } elseif ($item.Needed) { [System.Drawing.Color]::Firebrick } else { [System.Drawing.Color]::DarkGoldenrod }
        [void]$list.Items.Add($row)
    }
    $missing = @($prereq | Where-Object { -not $_.Ok -and $_.Winget })
    $wingetBox.Enabled = [bool]($missing.Count -and ($prereq | Where-Object { $_.Name -eq 'winget' }).Ok)
    $wingetBox.Checked = $wingetBox.Enabled
    $note1.Text = if ($missing.Count) { 'Fehlendes wird im nächsten Schritt mitinstalliert. Docker Desktop braucht danach eventuell einen Neustart des Rechners.' } else { 'Alles Nötige ist vorhanden.' }
}

# Seite 2: Einstellungen
$page2 = New-Page
$pwLabel = New-Object System.Windows.Forms.Label; $pwLabel.Location = New-Object System.Drawing.Point(24, 16); $pwLabel.Size = New-Object System.Drawing.Size(610, 44)
$existingPw = [bool](Read-DotEnv)['DKHUB_ADMIN_PASSWORD']
$pwLabel.Text = if ($existingPw) { 'Das Admin-Passwort steht schon in der .env und bleibt unverändert.' } else { 'Admin-Passwort für den Notfallzugang (leer lassen: ich erzeuge eines und zeige es am Ende an):' }
$pwBox = New-Object System.Windows.Forms.TextBox; $pwBox.Location = New-Object System.Drawing.Point(24, 64); $pwBox.Size = New-Object System.Drawing.Size(360, 28); $pwBox.UseSystemPasswordChar = $true; $pwBox.Enabled = -not $existingPw
$autostartBox = New-Object System.Windows.Forms.CheckBox; $autostartBox.Location = New-Object System.Drawing.Point(24, 112); $autostartBox.Size = New-Object System.Drawing.Size(610, 28)
$autostartBox.Text = 'DKHub nach der Anmeldung automatisch starten (startet auch Docker)'; $autostartBox.Checked = $true
$trayBox = New-Object System.Windows.Forms.CheckBox; $trayBox.Location = New-Object System.Drawing.Point(24, 146); $trayBox.Size = New-Object System.Drawing.Size(610, 28)
$trayBox.Text = 'Symbol in der Taskleiste (Status, Starten, Stoppen, Updates) beim Anmelden zeigen'; $trayBox.Checked = $true
$menuBox = New-Object System.Windows.Forms.CheckBox; $menuBox.Location = New-Object System.Drawing.Point(24, 180); $menuBox.Size = New-Object System.Drawing.Size(610, 28)
$menuBox.Text = 'DKHub im Startmenü anzeigen (dort kannst du es an die Taskleiste anheften)'; $menuBox.Checked = $true
$launchBox = New-Object System.Windows.Forms.CheckBox; $launchBox.Location = New-Object System.Drawing.Point(24, 214); $launchBox.Size = New-Object System.Drawing.Size(610, 28)
$launchBox.Text = 'DKHub nach der Installation starten'; $launchBox.Checked = $true
$where = New-Object System.Windows.Forms.Label; $where.Location = New-Object System.Drawing.Point(24, 264); $where.Size = New-Object System.Drawing.Size(610, 100); $where.ForeColor = [System.Drawing.Color]::DimGray
$where.Text = "Programm: $script:Root`r`nDaten und Backups: $(Get-DataDir)`r`nEinstellungen: $(Join-Path $script:Root '.env')`r`nDu kannst am Code weiterarbeiten: Änderungen gelten nach `"Neu starten`" im Taskleisten-Symbol."
$page2.Controls.AddRange(@($pwLabel, $pwBox, $autostartBox, $trayBox, $menuBox, $launchBox, $where))

# Seite 3: Installation
$page3 = New-Page
$script:logBox = New-Object System.Windows.Forms.TextBox; $logBox = $script:logBox
$logBox.Location = New-Object System.Drawing.Point(24, 16); $logBox.Size = New-Object System.Drawing.Size(610, 300); $logBox.Multiline = $true; $logBox.ReadOnly = $true
$logBox.ScrollBars = 'Vertical'; $logBox.Font = New-Object System.Drawing.Font('Consolas', 9); $logBox.BackColor = [System.Drawing.Color]::FromArgb(250, 250, 250)
$progress = New-Object System.Windows.Forms.ProgressBar; $progress.Location = New-Object System.Drawing.Point(24, 326); $progress.Size = New-Object System.Drawing.Size(610, 14); $progress.Style = 'Marquee'; $progress.Visible = $false
$openBox = New-Object System.Windows.Forms.CheckBox; $openBox.Location = New-Object System.Drawing.Point(24, 350); $openBox.Size = New-Object System.Drawing.Size(610, 26); $openBox.Text = 'DKHub im Browser öffnen'; $openBox.Checked = $true; $openBox.Visible = $false
$page3.Controls.AddRange(@($logBox, $progress, $openBox))

$back = New-Object System.Windows.Forms.Button; $back.Text = 'Zurück'; $back.Location = New-Object System.Drawing.Point(300, 472); $back.Size = New-Object System.Drawing.Size(100, 32)
$next = New-Object System.Windows.Forms.Button; $next.Location = New-Object System.Drawing.Point(410, 472); $next.Size = New-Object System.Drawing.Size(120, 32); $next.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#a4d8c9'); $next.FlatStyle = 'Flat'
$cancel = New-Object System.Windows.Forms.Button; $cancel.Text = 'Abbrechen'; $cancel.Location = New-Object System.Drawing.Point(540, 472); $cancel.Size = New-Object System.Drawing.Size(100, 32); $cancel.DialogResult = 'Cancel'
$form.CancelButton = $cancel
$form.Controls.AddRange(@($band, $back, $next, $cancel))

$script:index = 0; $script:running = $false; $script:finished = $false
$headings = @(
    @('Willkommen', 'Schritt 1 von 3: Voraussetzungen'),
    @('Einstellungen', 'Schritt 2 von 3: Was soll eingerichtet werden?'),
    @('Installation', 'Schritt 3 von 3: DKHub wird eingerichtet')
)
function Show-Page([int]$Index) {
    $script:index = $Index
    for ($i = 0; $i -lt $pages.Count; $i++) { $pages[$i].Visible = ($i -eq $Index) }
    $title.Text = $headings[$Index][0]; $subtitle.Text = $headings[$Index][1]
    $back.Visible = ($Index -eq 1)
    $next.Text = @('Weiter', 'Installieren', 'Fertig')[$Index]
}

function Start-Installation {
    Show-Page 2
    $script:running = $true; $next.Enabled = $false; $back.Visible = $false; $cancel.Enabled = $false; $progress.Visible = $true
    $options = @{
        Winget = ($wingetBox.Enabled -and $wingetBox.Checked); Autostart = $autostartBox.Checked; StartMenu = $menuBox.Checked
        TrayAtLogon = $trayBox.Checked; Launch = $launchBox.Checked; Password = $pwBox.Text
    }
    $result = Invoke-Setup $options
    $script:running = $false; $script:finished = $true; $progress.Visible = $false; $next.Enabled = $true
    if ($result.Password) {
        Write-Log "`r`nDein Admin-Passwort (steht auch in der .env):`r`n    $($result.Password)"
    }
    if ($result.Ok) { $openBox.Visible = $true; $next.Text = 'Fertig'; $cancel.Visible = $false }
    else { $next.Text = 'Schließen'; $cancel.Visible = $false }
}

$next.Add_Click({
    if ($script:finished) {
        if ($openBox.Visible -and $openBox.Checked) { Start-Process "http://localhost:$((Get-HubPort))/" }
        $form.Close(); return
    }
    if ($script:index -eq 0) { Show-Page 1 } elseif ($script:index -eq 1) { Start-Installation }
})
$back.Add_Click({ Show-Page 0 })
$form.Add_FormClosing({ if ($script:running) { $_.Cancel = $true } })

Show-Prerequisites
Show-Page 0

if ($ScreenshotDir) {
    # Zum Pruefen des Layouts: jede Seite als Bild speichern, ohne das Fenster zu zeigen.
    New-Item -ItemType Directory -Force -Path $ScreenshotDir | Out-Null
    $form.Show()
    foreach ($i in 0, 1, 2) {
        Show-Page $i
        if ($i -eq 2) { $logBox.Text = "Projektordner: $script:Root`r`n== Einstellungen (.env)`r`n   .env ergaenzt: DKHUB_PORT`r`n== Pakete installieren`r`n   Fertig." }
        $form.Refresh()
        $bitmap = New-Object System.Drawing.Bitmap $form.Width, $form.Height
        $form.DrawToBitmap($bitmap, (New-Object System.Drawing.Rectangle 0, 0, $form.Width, $form.Height))
        $bitmap.Save((Join-Path $ScreenshotDir "wizard-$($i + 1).png")); $bitmap.Dispose()
    }
    $form.Close(); return
}

[void]$form.ShowDialog()

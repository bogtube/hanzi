# Hanzi-Popup fuer Windows 11 einrichten
# Aufruf (normale PowerShell, kein Admin noetig):
#   $env:HANZI_URL = "http://<server>:8095"; irm "$env:HANZI_URL/windows/install.ps1" | iex
$ErrorActionPreference = "Stop"
$base = if ($env:HANZI_URL) { $env:HANZI_URL.TrimEnd("/") } else { "http://localhost:8095" }

$url = "$base/"
Write-Host "Server: $url"

# AutoHotkey v2 (fuer Win+M und den Stunden-Timer)
$ahkExe = @("$env:ProgramFiles\AutoHotkey\v2\AutoHotkey64.exe", "$env:LOCALAPPDATA\Programs\AutoHotkey\v2\AutoHotkey64.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $ahkExe) {
    Write-Host "Installiere AutoHotkey v2 ..."
    winget install --id AutoHotkey.AutoHotkey -e --silent --accept-package-agreements --accept-source-agreements
    $ahkExe = @("$env:ProgramFiles\AutoHotkey\v2\AutoHotkey64.exe", "$env:LOCALAPPDATA\Programs\AutoHotkey\v2\AutoHotkey64.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $ahkExe) { throw "AutoHotkey nicht gefunden - bitte manuell von autohotkey.com installieren und neu starten." }

$dir = "$env:LOCALAPPDATA\Hanzi"
New-Item -ItemType Directory -Force $dir | Out-Null
$skript = (Invoke-WebRequest "$base/windows/hanzi.ahk" -UseBasicParsing).Content -replace "__URL__", $url
Set-Content -Path "$dir\hanzi.ahk" -Value $skript -Encoding UTF8

# Autostart-Verknuepfung
$lnkPfad = Join-Path ([Environment]::GetFolderPath("Startup")) "Hanzi-Popup.lnk"
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($lnkPfad)
$lnk.TargetPath = $ahkExe
$lnk.Arguments = "`"$dir\hanzi.ahk`""
$lnk.Save()

# laufende Instanz ersetzen und starten
Get-CimInstance Win32_Process -Filter "Name='AutoHotkey64.exe'" | Where-Object { $_.CommandLine -like "*Hanzi*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process $ahkExe "`"$dir\hanzi.ahk`""
Write-Host "Fertig! Win+M = Vokabel, Win+Shift+M = Quiz, Win+Ctrl+M = Zeichen. Stuendlich 9-22 Uhr automatisch."
Write-Host "Deinstallieren: $lnkPfad und $dir loeschen."

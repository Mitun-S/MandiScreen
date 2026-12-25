# Adds a MandiScreen shortcut that opens the app in its own window. To remove it, delete the two shortcuts and the MandiScreen
# folder in your user folder. -Folder puts one shortcut there instead, for trying it out.
param([string]$Url = "https://mitunsivakumar-mandiscreen.static.hf.space", [string]$Folder = "")
$ErrorActionPreference = "Stop"
$browser = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
             "$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { throw "Microsoft Edge or Google Chrome is needed" }
$places = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))
$keep = Join-Path $env:USERPROFILE "MandiScreen"   # the icon stays here, so this folder can be moved or deleted
if ($Folder) { $places = @($Folder); $keep = $Folder }
New-Item -ItemType Directory -Force $keep | Out-Null
$icon = Join-Path $keep "mandiscreen.ico"
Copy-Item (Join-Path $PSScriptRoot "mandiscreen.ico") $icon -Force
$shell = New-Object -ComObject WScript.Shell
foreach ($p in $places) {
    $s = $shell.CreateShortcut((Join-Path $p "MandiScreen.lnk"))
    $s.TargetPath, $s.Arguments, $s.IconLocation = $browser, "--app=$Url", $icon
    $s.Description = "Is today's market price fair?"
    $s.Save()
}

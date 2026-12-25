<#
.SYNOPSIS
    Creates a Desktop GUI shortcut for SlideCommander.
#>

$ErrorActionPreference = "Stop"

$RepoDir = $PSScriptRoot
$Launcher = Join-Path $RepoDir "start.bat"
$DesktopDir = [Environment]::GetFolderPath("Desktop")

if (-not (Test-Path $Launcher)) {
    throw "Launcher not found at '$Launcher'."
}

$Shell = New-Object -ComObject WScript.Shell
$ShortcutPath = Join-Path $DesktopDir "SlideCommander.lnk"
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Launcher
$Shortcut.WorkingDirectory = $RepoDir
$Shortcut.Description = "Start SlideCommander phone remote and touchpad"
$Shortcut.Save()
Write-Output "Created shortcut: $ShortcutPath"

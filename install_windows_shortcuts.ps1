<#
.SYNOPSIS
    Creates Desktop GUI shortcuts for SlideCommander (Voice and No-Voice modes).
#>

$ErrorActionPreference = "Stop"

$RepoDir = $PSScriptRoot
$Launcher = Join-Path $RepoDir "start.bat"
$DesktopDir = [Environment]::GetFolderPath("Desktop")

if (-not (Test-Path $Launcher)) {
    throw "Launcher not found at '$Launcher'."
}

$Shell = New-Object -ComObject WScript.Shell

$Shortcuts = @(
    @{
        Name        = "SlideCommander (Voice).lnk"
        Arguments   = "--voice"
        Description = "Start SlideCommander with voice control and phone remote"
    },
    @{
        Name        = "SlideCommander (No Voice).lnk"
        Arguments   = "--no-voice"
        Description = "Start SlideCommander with phone remote only (voice disabled)"
    }
)

foreach ($Item in $Shortcuts) {
    $ShortcutPath = Join-Path $DesktopDir $Item.Name
    $Shortcut = $Shell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $Launcher
    $Shortcut.Arguments = $Item.Arguments
    $Shortcut.WorkingDirectory = $RepoDir
    $Shortcut.Description = $Item.Description
    $Shortcut.Save()
    Write-Output "Created shortcut: $ShortcutPath"
}

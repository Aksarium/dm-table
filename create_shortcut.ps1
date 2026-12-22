$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
# The real Desktop folder (also correct when OneDrive redirects it)
$desktop = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktop "Aksarium DM Table.lnk"
$iconPath = Join-Path $projectDir "assets\aksarium_icon.ico"

if (-not (Test-Path $iconPath)) {
    Write-Host "  Icon not found, generating it (python make_icon.py)..." -ForegroundColor Yellow
    Push-Location $projectDir
    python make_icon.py
    Pop-Location
}

$WshShell = New-Object -ComObject WScript.Shell

# Replace the shortcut from the older version of this script, but only if it points at this project.
$oldPath = Join-Path $desktop "Aksarium DND Master App.lnk"
if (Test-Path $oldPath) {
    $old = $WshShell.CreateShortcut($oldPath)
    if ($old.TargetPath -eq (Join-Path $projectDir "start.bat")) {
        Remove-Item $oldPath
        Write-Host "  Replaced the old 'Aksarium DND Master App' shortcut." -ForegroundColor DarkGray
    }
}

$Shortcut = $WshShell.CreateShortcut($shortcutPath)
$Shortcut.TargetPath = Join-Path $projectDir "start.bat"
$Shortcut.WorkingDirectory = $projectDir
$Shortcut.Description = "Aksarium DM Table - D&D table with projector, camera and magnet-moved miniatures"
$Shortcut.WindowStyle = 1   # keep the console visible: install progress and any startup errors show there
if (Test-Path $iconPath) {
    $Shortcut.IconLocation = "$iconPath,0"
} else {
    $Shortcut.IconLocation = "shell32.dll,176"
}
$Shortcut.Save()

Write-Host ""
Write-Host "  Desktop shortcut created: 'Aksarium DM Table'" -ForegroundColor Green
Write-Host "  Location: $shortcutPath" -ForegroundColor Cyan
Write-Host "  To change the icon design, edit make_icon.py, run 'python make_icon.py', then this script again." -ForegroundColor DarkGray
Write-Host ""

# One-time setup on a Windows computer. Start it by double-clicking setup.bat.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location -LiteralPath $root

if (-not (Test-Path ".env")) { throw "Copy your .env file into $root first, then run setup again." }

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv..."
    winget install --id=astral-sh.uv -e
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}
$uv = (Get-Command uv).Source

Write-Host "Setting up Python and the project..."
& $uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed. Read the message above." }

$shell = New-Object -ComObject WScript.Shell
function New-DashboardShortcut($folder) {
    $link = $shell.CreateShortcut((Join-Path $folder "GST Dashboard.lnk"))
    # Pointing at cmd.exe (not the .bat itself) is what lets Windows pin it to the taskbar.
    $link.TargetPath = "$env:SystemRoot\System32\cmd.exe"
    $link.Arguments = "/c `"$root\start-dashboard.bat`""
    $link.WorkingDirectory = $root
    $link.Save()
}
New-DashboardShortcut ([Environment]::GetFolderPath("Desktop"))

# Only one computer may send, or clients get reminders from two separate client lists.
$answer = Read-Host "Is this the MAIN computer that sends reminders? (y/n)"
if ($answer -eq "y") {
    $action = New-ScheduledTaskAction -Execute $uv -Argument "run gst-reminder run" -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -Daily -At "11:00"
    $options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName "GST Reminder" -Action $action -Trigger $trigger -Settings $options -Force | Out-Null
    New-DashboardShortcut ([Environment]::GetFolderPath("Startup"))
    Write-Host "Daily 11:00 task created. The dashboard will open when you sign in."
} else {
    Write-Host "No task created on this computer."
}
Write-Host "Done. Right-click 'GST Dashboard' on the desktop and choose Pin to taskbar."

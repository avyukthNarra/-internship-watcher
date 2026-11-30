param(
    [string]$WatcherDir = (Split-Path $PSScriptRoot -Parent),
    [string]$ResultsDir = (Join-Path (Split-Path $PSScriptRoot -Parent) '..\internship-watcher-workday'),
    [string]$TaskName = 'InternshipWatcherWorkday',
    [ValidateRange(10, 60)][int]$IntervalMinutes = 30,
    # Run whether or not you are signed in, without storing a password (S4U logon).
    # Needs an elevated PowerShell (Run as administrator). Internet access works; Windows
    # file shares do not, which this job does not use.
    [switch]$NoPassword,
    # Run only while you are signed in (an RDP session closed with Disconnect stays signed in).
    # Needs neither admin rights nor a password; after a reboot it waits until you sign in.
    [switch]$LoggedOnOnly,
    # Register the task disabled, for example before the database login exists.
    [switch]$Disabled
)
$ErrorActionPreference = 'Stop'
$script = Join-Path $WatcherDir 'laptop\run_workday.ps1'
$arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`" -WatcherDir `"$WatcherDir`" -ResultsDir `"$ResultsDir`""
# An interactive-logon task flashes a console window that steals focus (for example from a
# full-screen game). conhost --headless (Windows 10 21H2+/11) starts PowerShell with no window.
$build = [Environment]::OSVersion.Version.Build
$action = if ($build -ge 19044) {
    New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless powershell.exe $arguments"
} else {
    New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments
}
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -MultipleInstances IgnoreNew
if ($Disabled) { $settings.Enabled = $false }
# Remove the finite repetition duration so the trigger repeats indefinitely.
$trigger.Repetition.Duration = $null
$user = "$env:USERDOMAIN\$env:USERNAME"
if ($LoggedOnOnly) {
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
} elseif ($NoPassword) {
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
} else {
    $credential = Get-Credential -UserName $user -Message 'Enter the Windows account password for the scheduled task'
    Register-ScheduledTask -Password $credential.GetNetworkCredential().Password -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -User $credential.UserName -RunLevel Limited -Force | Out-Null
}
$state = (Get-ScheduledTask -TaskName $TaskName).State
"Registered '$TaskName' every $IntervalMinutes minutes ($state)."

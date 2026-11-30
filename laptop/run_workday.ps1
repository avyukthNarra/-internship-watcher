param(
    [string]$WatcherDir = (Split-Path $PSScriptRoot -Parent),
    [string]$ResultsDir = (Join-Path (Split-Path $PSScriptRoot -Parent) '..\internship-watcher-workday')
)
$ErrorActionPreference = 'Stop'
# Gaming mode: while VALORANT (or another listed game) runs, fetch one company at a
# time at idle priority; otherwise fetch 3 companies in parallel at below-normal priority.
$games = @('VALORANT-Win64-Shipping', 'VALORANT')
$gaming = [bool](Get-Process -Name $games -ErrorAction SilentlyContinue)
$workers = if ($gaming) { 1 } else { 3 }
(Get-Process -Id $PID).PriorityClass = if ($gaming) { 'Idle' } else { 'BelowNormal' }
$log = Join-Path $PSScriptRoot 'workday.log'
if ((Test-Path $log) -and (Get-Item $log).Length -ge 1MB) {
    for ($i = 4; $i -ge 1; $i--) {
        $old = "$log.$i"
        if (Test-Path $old) { Move-Item -Force $old "$log.$($i + 1)" }
    }
    Move-Item -Force $log "$log.1"
}
# Optional dead-man's switch: a healthchecks.io ping URL in the user environment variable
# WORKDAY_HEALTHCHECK_URL. It alerts when pings stop (laptop off, signed out, task broken)
# or a run reports failure. A ping that cannot be sent never fails the run.
$healthcheck = $env:WORKDAY_HEALTHCHECK_URL
if (-not $healthcheck) { $healthcheck = [Environment]::GetEnvironmentVariable('WORKDAY_HEALTHCHECK_URL', 'User') }
function Send-Healthcheck([string]$Suffix) {
    if (-not $healthcheck) { return }
    try { Invoke-WebRequest -UseBasicParsing -Method Post -TimeoutSec 10 -Uri ($healthcheck.TrimEnd('/') + $Suffix) | Out-Null }
    catch { "$(Get-Date -Format o) Healthcheck ping failed: $($_.Exception.Message)" | Out-File -Append $log }
}
try {
    "$(Get-Date -Format o) Starting" | Out-File -Append $log
    Send-Healthcheck '/start'
    # Windows PowerShell 5.1 turns a native command's stderr into error records, which
    # 'Stop' would treat as fatal (git pull prints "From ..." there). Judge by exit code.
    $ErrorActionPreference = 'Continue'
    & git -C $WatcherDir pull --ff-only *>> $log
    $pullExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($pullExit -ne 0) { throw 'Watcher git pull failed' }
    "$(Get-Date -Format o) Gaming mode: $gaming (workers $workers)" | Out-File -Append $log
    # Supabase mode when WORKDAY_DATABASE_URL is set (user environment variable); otherwise git results repo.
    # Read the saved user variable directly in case the task's environment was not refreshed.
    if (-not $env:WORKDAY_DATABASE_URL) { $env:WORKDAY_DATABASE_URL = [Environment]::GetEnvironmentVariable('WORKDAY_DATABASE_URL', 'User') }
    # [string[]] keeps a single '--db' an array; a bare string would splat as characters.
    [string[]]$target = if ($env:WORKDAY_DATABASE_URL) { '--db' } else { '--push', $ResultsDir }
    $ErrorActionPreference = 'Continue'
    & py -3.12 (Join-Path $WatcherDir 'workday_fetch.py') @target --workers $workers *>> $log
    $fetchExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($fetchExit -ne 0) { throw 'Workday fetch or push failed' }
    "$(Get-Date -Format o) Finished" | Out-File -Append $log
    Send-Healthcheck ''
} catch {
    "$(Get-Date -Format o) ERROR: $_" | Out-File -Append $log
    Send-Healthcheck '/fail'
    exit 1
}

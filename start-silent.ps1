param(
    [ValidateRange(1, 65535)][int]$Port = 8770,
    [switch]$DebugMode,
    [switch]$AutoPort
)

$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$runtimeFile = Join-Path $projectDir 'data\server-windows.json'
$automaticPort = $AutoPort.IsPresent -or -not $PSBoundParameters.ContainsKey('Port')
$preferredPort = $Port
$logDir = Join-Path $projectDir 'data\logs'

New-Item -ItemType Directory -Path $logDir -Force | Out-Null

function Get-LaunchRecord {
    try {
        $record = Get-Content -LiteralPath $runtimeFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($record.project_root -eq $projectDir -and [int]$record.port -gt 0 -and [int]$record.port -le 65535) { return $record }
    } catch {}
    return $null
}

function Save-LaunchRecord([int]$ProcessId) {
    $record = @{ project_root = $projectDir; process_id = $ProcessId; port = $Port; url = "http://127.0.0.1:$Port" }
    $record | ConvertTo-Json | Set-Content -LiteralPath $runtimeFile -Encoding UTF8
    Set-Content -LiteralPath (Join-Path $projectDir "data\server-windows-$Port.pid") -Value $ProcessId -Encoding ascii
}

function Show-AlternatePortNotice {
    if ($Port -eq $preferredPort) { return }
    Write-Host ''
    Write-Host "Using alternate port $Port (preferred: $preferredPort)." -ForegroundColor Yellow
    Write-Host "Open http://127.0.0.1:$Port/" -ForegroundColor Cyan
    Write-Host 'This window will close in 5 seconds; the server will keep running.'
    Start-Sleep -Seconds 5
}
$pidFile = Join-Path $projectDir "data\server-windows-$Port.pid"

function Get-ScoreboardIdentity([int]$TargetPort = $Port) {
    $response = $null
    $reader = $null
    try {
        $request = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$TargetPort/api/host-info?identity=1")
        $request.Proxy = $null
        $request.Timeout = 1000
        $request.ReadWriteTimeout = 1000
        $response = $request.GetResponse()
        $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
        return ($reader.ReadToEnd() | ConvertFrom-Json)
    } catch {
        return $null
    } finally {
        if ($reader) { $reader.Dispose() }
        if ($response) { $response.Dispose() }
    }
}

function Test-ScoreboardProcess([int]$ProcessId) {
    if (-not (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)) { return $false }
    $identity = Get-ScoreboardIdentity
    if ($identity -and $identity.process_id) {
        return $identity.process_id -eq $ProcessId -and $identity.project_root -eq $projectDir
    }
    # Older services do not expose their process identity.
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if (-not $processInfo) { return $false }

    $commandLine = [string]$processInfo.CommandLine
    if ($processInfo.Name -notmatch '^python(?:w)?(?:\.exe)?$' -or $commandLine -notmatch '(^|[\\/\s"])server\.py([\s"]|$)') {
        return $false
    }

    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.OwningProcess -eq $ProcessId } |
        Select-Object -First 1
    return [bool]$listener
}

# A Git update or a copied folder can lose the PID file while the service lives.
$existing = Get-ScoreboardIdentity
if ($existing -and $existing.project_root -eq $projectDir -and $existing.process_id -and (Get-Process -Id $existing.process_id -ErrorAction SilentlyContinue)) {
    Save-LaunchRecord ([int]$existing.process_id)
    Write-Host "Scoreboard server is already running: http://127.0.0.1:$Port (PID $($existing.process_id))"
    Show-AlternatePortNotice
    exit 0
}

# Reuse a live server without creating a second writer. A stopped server's
# previous port never overrides the preferred port on a fresh launch.
if (-not $PSBoundParameters.ContainsKey('Port')) {
    $lastLaunch = Get-LaunchRecord
    if ($lastLaunch -and [int]$lastLaunch.port -ne $Port) {
        $existing = Get-ScoreboardIdentity ([int]$lastLaunch.port)
        if ($existing -and $existing.project_root -eq $projectDir -and $existing.process_id -and (Get-Process -Id $existing.process_id -ErrorAction SilentlyContinue)) {
            $Port = [int]$lastLaunch.port
            Save-LaunchRecord ([int]$existing.process_id)
            Write-Host "Scoreboard server is already running: http://127.0.0.1:$Port (PID $($existing.process_id))"
            Show-AlternatePortNotice
            exit 0
        }
    }
}

if (Test-Path -LiteralPath $pidFile) {
    $savedPid = (Get-Content -LiteralPath $pidFile -Raw).Trim()
    if ($savedPid -match '^\d+$' -and (Test-ScoreboardProcess ([int]$savedPid))) {
        Save-LaunchRecord ([int]$savedPid)
        Write-Host "Scoreboard server is already running (PID $savedPid, port $Port)."
        Show-AlternatePortNotice
        exit 0
    }
    Remove-Item -LiteralPath $pidFile -Force
}

$python = Get-Command python.exe -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command python -ErrorAction SilentlyContinue }
if (-not $python) { throw 'Python was not found. Verify that python --version works.' }

# Resolve install-manager aliases to the interpreter that actually owns the server.
$interpreter = (& $python.Source -c 'import sys; print(sys.executable)' | Select-Object -Last 1)
if ($LASTEXITCODE -ne 0 -or -not $interpreter -or -not (Test-Path -LiteralPath $interpreter.Trim())) {
    throw 'Could not locate the Python interpreter. Verify that python --version works.'
}
$interpreter = $interpreter.Trim()
# Probe before creating the background process. Auto mode skips Windows port
# exclusions as well as listeners; an explicit -Port remains strict by default.
$probeArgs = @((Join-Path $projectDir 'server_runtime.py'), '--port', [string]$Port)
if ($automaticPort) { $probeArgs += '--auto' }
$selected = & $interpreter @probeArgs
if ($LASTEXITCODE -ne 0 -or -not $selected -or $selected -notmatch '^\d+$') {
    throw "Could not use port $Port. Use -AutoPort to select another available port."
}
if ($Port -ne [int]$selected) { Write-Host "Port $Port is occupied or reserved. Using port $selected." }
$Port = [int]$selected
$pidFile = Join-Path $projectDir "data\server-windows-$Port.pid"
$stdoutLog = Join-Path $logDir "server-windows-$Port.log"
$stderrLog = Join-Path $logDir "server-windows-$Port.error.log"
$windowless = Join-Path (Split-Path -Parent $interpreter) 'pythonw.exe'
if (Test-Path -LiteralPath $windowless) { $interpreter = $windowless }

$serverScript = Join-Path $projectDir 'server.py'
$arguments = @('-u', ('"{0}"' -f $serverScript), '--lan', '--port', [string]$Port, '--log-dir', ('"{0}"' -f $logDir))
if ($DebugMode) { $arguments += '--debug' }

$process = Start-Process -FilePath $interpreter `
    -ArgumentList $arguments `
    -WorkingDirectory $projectDir `
    -WindowStyle Hidden `
    -PassThru

$ready = $false
$deadline = [DateTime]::UtcNow.AddSeconds(20)
while ([DateTime]::UtcNow -lt $deadline) {
    Start-Sleep -Milliseconds 100
    $process.Refresh()
    if ($process.HasExited) { break }
    $identity = Get-ScoreboardIdentity
    if ($identity -and $identity.process_id -eq $process.Id -and $identity.project_root -eq $projectDir) {
        $ready = $true
        break
    }
}
if (-not $ready) {
    $details = if (Test-Path -LiteralPath $stderrLog) { (Get-Content -LiteralPath $stderrLog -Encoding UTF8 -Tail 30) -join [Environment]::NewLine } else { '' }
    if (-not $process.HasExited) { Stop-Process -Id $process.Id -ErrorAction SilentlyContinue }
    throw "Scoreboard server failed to start. $details"
}

Save-LaunchRecord $process.Id
Write-Host "Scoreboard server started silently: http://127.0.0.1:$Port (PID $($process.Id))"
Write-Host "Log: $stdoutLog"
Show-AlternatePortNotice

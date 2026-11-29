param([ValidateRange(1, 65535)][int]$Port = 8770)

$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$runtimeFile = Join-Path $projectDir 'data\server-windows.json'
$launchRecord = $null
try {
    $value = Get-Content -LiteralPath $runtimeFile -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($value.project_root -eq $projectDir -and [int]$value.port -gt 0 -and [int]$value.port -le 65535) { $launchRecord = $value }
} catch {}
if (-not $PSBoundParameters.ContainsKey('Port') -and $launchRecord) { $Port = [int]$launchRecord.port }
$pidFile = Join-Path $projectDir "data\server-windows-$Port.pid"

function Get-ScoreboardIdentity {
    $response = $null
    $reader = $null
    try {
        $request = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$Port/api/host-info?identity=1")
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

if (-not (Test-Path -LiteralPath $pidFile) -and -not ($launchRecord -and [int]$launchRecord.port -eq $Port)) {
    Write-Host "No silent scoreboard process was recorded for port $Port."
    exit 0
}

$savedPid = if (Test-Path -LiteralPath $pidFile) { (Get-Content -LiteralPath $pidFile -Raw).Trim() } else { [string]$launchRecord.process_id }
$isScoreboard = $false
if ($savedPid -match '^\d+$') {
    $savedProcessId = [int]$savedPid
    $process = Get-Process -Id $savedProcessId -ErrorAction SilentlyContinue
    $isScoreboard = $false
    if ($process) {
        $identity = Get-ScoreboardIdentity
        if ($identity -and $identity.process_id) {
            $isScoreboard = $identity.process_id -eq $savedProcessId -and $identity.project_root -eq $projectDir
        } else {
            # Retain support for a server started before the identity endpoint existed.
            $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $savedProcessId" -ErrorAction SilentlyContinue
            $commandLine = if ($processInfo) { [string]$processInfo.CommandLine } else { '' }
            $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
                Where-Object { $_.OwningProcess -eq $savedProcessId } |
                Select-Object -First 1
            $isScoreboard = $process.Name -match '^python(?:w)?$' -and
                $commandLine -match '(^|[\\/\s"])server\.py([\s"]|$)' -and [bool]$listener
        }
    }
    if ($isScoreboard) {
        Stop-Process -Id $process.Id
        $process.WaitForExit()
    } elseif ($process) {
        Write-Host "Removed a stale scoreboard PID record; PID $savedPid belongs to another process."
    }
}
if (Test-Path -LiteralPath $pidFile) { Remove-Item -LiteralPath $pidFile -Force }
if ($isScoreboard) { Write-Host "Scoreboard server on port $Port has stopped." }

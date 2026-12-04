[CmdletBinding()]
param(
    [Parameter(Mandatory, Position=0)][ValidateSet('start','status','stop')][string]$Action,
    [string]$Repo = 'C:\Users\ioan\Documents\Codex\SpiceRush',
    [ValidateRange(1,65535)][int]$Port = 18084
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $Repo).FullName
if (-not (Test-Path -LiteralPath (Join-Path $root 'game-server/pom.xml'))) { throw "Repo SpiceRush invalid: $root" }
$identity = [Text.Encoding]::UTF8.GetBytes($root.ToUpperInvariant())
$tag = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($identity)).Substring(0,16)
$marker = "-Dspicerush.skill.instance=$tag-$Port"
$url = "http://127.0.0.1:$Port"
function Test-Health {
    try { (Invoke-RestMethod "$url/health" -NoProxy -TimeoutSec 2).status -eq 'UP' }
    catch { $false }
}
function Test-PortOccupied {
    $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    return $Port -in $listeners.Port
}
$guard = [Threading.Mutex]::new($false,"Local\SpiceRush-server-$Port")
try {
    try { $locked = $guard.WaitOne(65000) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw "Server operation still in progress on $Port" }
    $instances = @(Get-CimInstance Win32_Process -Filter "Name='java.exe'" | Where-Object {
        $_.CommandLine -and ($_.CommandLine -split '\s+') -contains $marker
    })
    if ($instances.Count -gt 1) { throw "Multiple Java processes have marker $marker" }
    $instance = $instances | Select-Object -First 1
    $logDir = Join-Path $root "runs/ioan-server-$Port"
    if ($Action -eq 'status') {
        $state = if ($instance) { if (Test-Health) { 'UP' } else { 'STARTING/UNHEALTHY' } }
                 elseif (Test-PortOccupied) { 'OCCUPIED' } else { 'STOPPED' }
        [pscustomobject]@{ State=$state; URL=$url; ProcessId=$instance.ProcessId; Logs=$logDir }
        return
    }
    if ($Action -eq 'stop') {
        if ($instance) {
            $process = Get-Process -Id $instance.ProcessId
            if ([Math]::Abs(($process.StartTime - $instance.CreationDate).TotalMilliseconds) -gt 10) { throw 'PID changed' }
            $process.Kill()
            if (-not $process.WaitForExit(10000)) { throw "Java did not stop on $Port" }
        } elseif (Test-PortOccupied) { throw "Port $Port belongs to another instance" }
        "STOPPED $url"
        return
    }
    if ($instance) {
        $process = Get-Process -Id $instance.ProcessId
    } else {
        if (Test-PortOccupied) { throw "Port $Port is occupied. Select a dedicated -Port." }
        $java = Get-ChildItem (Join-Path $root '.tools/jdk-25*/bin/java.exe') | Select-Object -First 1
        $jar = Get-Item -LiteralPath (Join-Path $root 'game-server/target/retail-sim-0.0.1-SNAPSHOT.jar')
        if (-not $java) { throw 'Portable JDK missing. See the cold setup in SKILL.md.' }
        $null = New-Item -ItemType Directory -Force $logDir
        $argsJava = @($marker,'-jar',('"{0}"' -f $jar.FullName),'--spring.profiles.active=local',
            '--server.address=127.0.0.1',"--server.port=$Port","--management.server.port=$Port",
            '--spring.devtools.livereload.enabled=false')
        $process = Start-Process $java.FullName -ArgumentList $argsJava -WorkingDirectory $logDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir 'server.out') -RedirectStandardError (Join-Path $logDir 'server.err')
    }
    $deadline = [DateTime]::UtcNow.AddSeconds(55)
    do {
        if ($process.HasExited) { throw "Java exited with $($process.ExitCode). See $logDir" }
        if (Test-Health) { "UP $url PID=$($process.Id) logs=$logDir"; return }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Readiness timed out. Check $logDir then use status or stop."
} finally {
    if ($locked) { $guard.ReleaseMutex() }
    $guard.Dispose()
}

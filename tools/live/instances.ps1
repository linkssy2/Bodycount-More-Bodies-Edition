#requires -Version 7.4
param(
    [ValidateSet('Start', 'Stage', 'Directory', 'Status', 'Stop')]
    [string]$Action = 'Start',
    [ValidatePattern('^[a-f0-9]{12}$')]
    [string]$Run
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$project = (Resolve-Path "$PSScriptRoot/../..").Path
$base = "$project/out/instances"
$release = "$project/out/build/release"

function New-TestClients {
    # The SDK finds the nearest assets directory within five ancestors.
    if ((Test-Path "$project/out/assets") -or (Test-Path "$base/assets")) {
        throw 'Unexpected assets override between the instance and the project.'
    }
    if ((Get-FileHash "$project/assets/update/default.xex").Hash -ne '00E05D787D0D41034A23EAF3ECBC898BB8C669ABA6CF313FB1387743691A0273') {
        throw 'Expected the normalized Bodycount TU1 image.'
    }
    $files = 'Bodycount.exe', 'Bodycount.dll', 'avcodec-62.dll', 'avutil-60.dll', 'swresample-6.dll', 'dxil.dll', 'dxcompiler.dll'
    $game = Get-Item -LiteralPath "$release/Bodycount.exe", "$release/Bodycount.dll"
    if ($game[1].LastWriteTimeUtc -le $game[0].LastWriteTimeUtc) {
        throw 'Build the matching release Bodycount.dll before launching test clients.'
    }
    $hashes = $game | Get-FileHash
    foreach ($slot in 2, 3) {
        $dir = "$root/p$slot"
        foreach ($path in "hdd$slot/rexliveless", 'logs', 'cache', 'compiler/work/Bodycount') {
            New-Item -ItemType Directory -Path "$dir/$path" | Out-Null
        }
        foreach ($file in $files) {
            Copy-Item -LiteralPath "$release/$file" -Destination $dir
        }
        foreach ($hash in $hashes) {
            $path = Join-Path $dir (Split-Path $hash.Path -Leaf)
            if ((Get-FileHash -LiteralPath $path).Hash -ne $hash.Hash) {
                throw 'Release changed during staging. Wait for the build to finish and start a fresh run.'
            }
        }
        @"
display_mode = "windowed"
width = 960
height = 540
fps_cap = 30
pause_on_focus_loss = false
push_to_talk = true
player1 = "keyboard+controller$($slot - 1)"
player2 = "none"
player3 = "none"
player4 = "none"
"@ | Set-Content -LiteralPath "$dir/settings.toml" -Encoding utf8NoBOM
    }
}

function Save-TestChild($process, $name, $executable) {
    # Process.Path may still be empty immediately after CreateProcess.
    @{ id = $process.Id; started = $process.StartTime.ToFileTimeUtc(); path = [IO.Path]::GetFullPath($executable) } |
        ConvertTo-Json | Set-Content -LiteralPath "$root/$name.json"
}

function Get-TestChild($name) {
    if (!(Test-Path -LiteralPath "$root/$name.json")) { return }
    $child = Get-Content -Raw -LiteralPath "$root/$name.json" | ConvertFrom-Json
    $expected = if ($name -eq 'directory') { $child.path } else { [IO.Path]::GetFullPath("$root/$name/Bodycount.exe") }
    if (!$expected -or ($child.path -and $child.path -ne $expected)) { throw "Invalid $name executable path." }
    for ($i = 0; $i -lt 20; $i++) {
        $process = Get-Process -Id $child.id -ErrorAction SilentlyContinue
        if (!$process -or $process.HasExited -or $process.StartTime.ToFileTimeUtc() -ne $child.started) { return }
        $actual = $process.Path
        if ($actual -eq $expected) { return $process }
        if ($actual) { throw "Unexpected executable for $name (PID $($child.id))." }
        Start-Sleep -Milliseconds 50
    }
    throw "Unable to verify $name (PID $($child.id)). Retry $Action."
}

function Start-TestDirectory {
    $python = (Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
    if (!$python -or !(Test-Path -LiteralPath $python)) { throw 'Python 3 is required for the loopback directory.' }
    $arguments = '-I', '-B', ('"' + $PSScriptRoot + '\test_directory.py"'), '--server-only', '--stop-file', 'directory.stop'
    $process = Start-Process -FilePath $python -WorkingDirectory $root -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput "$root/directory.log" -RedirectStandardError "$root/directory.err"
    Save-TestChild $process 'directory' $python
    for ($i = 0; $i -lt 100 -and !$process.HasExited; $i++) {
        if ((Get-Content -LiteralPath "$root/directory.log" -First 1) -eq 'synthetic directory ready http://127.0.0.1:1396') {
            Set-Content -LiteralPath "$base/current.txt" -Value $Run
            return
        }
        Start-Sleep -Milliseconds 100
    }
    throw "The loopback directory did not start. Check $root/directory.err and whether port 1396 is occupied."
}

function Start-TestClient($slot, $windowStyle = 'Normal') {
    $dir = "$root/p$slot"
    $exe = "$dir/Bodycount.exe"
    # Keep overrides child-local and discard inherited capture / service settings.
    $environment = @{}
    foreach ($key in Get-ChildItem Env: -Name) {
        if ($key -match '^(BODYCOUNT_|REXLIVELESS_|REXGLUE_GUIDE_)') { $environment[$key] = $null }
    }
    $environment['BODYCOUNT_REXLIVELESS'] = '1'
    $environment['BODYCOUNT_SKIP_INTRO'] = '1'
    $environment['REXLIVELESS_SERVER'] = 'http://127.0.0.1:1396'
    $environment['REXLIVELESS_LOOPBACK_SLOT'] = [string]$slot
    $process = Start-Process -FilePath $exe -ArgumentList '--instance', $slot -WorkingDirectory $dir `
        -Environment $environment -WindowStyle $windowStyle -PassThru `
        -RedirectStandardOutput "$dir/logs/stdout.log" -RedirectStandardError "$dir/logs/stderr.log"
    Save-TestChild $process "p$slot" $exe
    if (!(Get-TestChild "p$slot")) { throw "Test client $slot exited during launch. Check $dir/logs." }
}

function Stop-TestRun {
    $clients = foreach ($slot in 2, 3) {
        $process = Get-TestChild "p$slot"
        if ($process) {
            [void]$process.CloseMainWindow()
            $process
        }
    }
    foreach ($process in $clients) {
        if (!$process.WaitForExit(15000)) {
            throw "Close the test game normally (PID $($process.Id)), then run Stop again."
        }
    }
    $directory = Get-TestChild 'directory'
    if ($directory) {
        Set-Content -LiteralPath "$root/directory.stop" -Value 'stop'
        if (!$directory.WaitForExit(5000)) { throw 'The loopback directory has not stopped.' }
    }
}

if ($Action -in 'Stop', 'Status') {
    if (!$Run) { $Run = (Get-Content -LiteralPath "$base/current.txt" -First 1) }
    if ($Run -notmatch '^[a-f0-9]{12}$') { throw 'Invalid test run ID.' }
    $root = (Resolve-Path -LiteralPath "$base/$Run").Path
    if ($Action -eq 'Stop') { Stop-TestRun }
} else {
    if ($Run) {
        if ($Action -ne 'Directory') { throw 'Stage and Start always use fresh test directories.' }
        $root = (Resolve-Path -LiteralPath "$base/$Run").Path
        if (!(Test-Path "$root/p3/settings.toml") -or (Test-Path "$root/directory.log")) {
            throw 'Expected a freshly staged run.'
        }
    } else {
        $Run = [guid]::NewGuid().ToString('N').Substring(0, 12)
        $root = (New-Item -ItemType Directory -Path "$base/$Run").FullName
        if ($Action -ne 'Directory') { New-TestClients }
    }
    if ($Action -ne 'Stage') {
        try {
            Start-TestDirectory
            if ($Action -eq 'Start') {
                Start-TestClient 2
                Start-TestClient 3
            }
        } catch {
            Stop-TestRun
            throw
        }
    }
}

Write-Output "Run $Run in $root"
foreach ($name in 'directory', 'p2', 'p3') {
    $process = Get-TestChild $name
    if ($process) { Write-Output "$name running (PID $($process.Id))" }
    else { Write-Output "$name stopped" }
}

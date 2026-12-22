# Bodycount TU1. No game launch, networking, UI, login or real profile.
param([switch]$SourceBackend)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..\..')
try {
    $out = 'evidence/rex-local'
    [void](New-Item -ItemType Directory -Force -Path $out)
    if ((Get-FileHash 'assets/update/default.xex').Hash -ne '00E05D787D0D41034A23EAF3ECBC898BB8C669ABA6CF313FB1387743691A0273') {
        throw 'Expected the normalized Bodycount title update 1 image.'
    }
    # Only local build output contains the game's actual PPC code.
    function Get-GeneratedBody([string]$Address, [int]$Unit) {
        $code = Get-Content -Raw -LiteralPath "generated/game/ppc_recomp.$Unit.cpp"
        $entry = $code.IndexOf("PPC_FUNC(__imp__sub_$Address) {")
        if ($entry -lt 0) { throw "No generated TU1 function $Address in unit $Unit." }
        $start = $code.LastIndexOf('#define PPC_SPILL', $entry)
        $end = $code.IndexOf("PPC_WEAK_FUNC(sub_$Address,", $entry)
        $code.Substring($start, $end - $start)
    }
    @(
        Get-GeneratedBody '82306618' 14
        Get-GeneratedBody '82303780' 14
        Get-GeneratedBody '82474A48' 27
    ) | Set-Content -LiteralPath "$out/achievement_wrappers.inc" -Encoding utf8
    $build = 'out/build/release/CMakeFiles'
    $sdk = "$build/Bodycount.dir/sdk/runtime"
    $guide = "$build/bodycount_guide.dir/third_party/rexliveless/src"
    $backend = if ($SourceBackend) { 'third_party/rexliveless/src/server_backend.cpp' } else { "$guide/server_backend.cpp.obj" }
    $objects = @("$sdk/xam/achievements.cpp.obj", "$sdk/xam/xam.cpp.obj",
        "$guide/guest.cpp.obj", "$guide/live_sessions.cpp.obj", $backend, "$guide/platform.cpp.obj")
    $objects += (Get-ChildItem "$sdk/xex/*.cpp.obj").FullName
    $clang = "${env:ProgramFiles(x86)}/Microsoft Visual Studio/2022/BuildTools/VC/Tools/Llvm/x64/bin/clang++.exe"
    & $clang -std=c++20 -fms-runtime-lib=dll -O1 -march=x86-64-v2 -fuse-ld=lld -DUNICODE -D_UNICODE -D_CRT_SECURE_NO_WARNINGS `
        -Isdk/runtime -Ithird_party/rexliveless/src -Ithird_party/rexliveless/third_party "-I$out" tools/live/test_achievements.cpp @objects -o "$out/check.exe" *> "$out/build.log"
    $LASTEXITCODE | Set-Content "$out/build.exit"
    if ($LASTEXITCODE) { Get-Content "$out/build.log"; exit $LASTEXITCODE }
    $dir = "$out/fixture-$([guid]::NewGuid().ToString('N'))"
    [void](New-Item -ItemType Directory -Path $dir)
    foreach ($phase in 'write', 'restart', 'other') {
        & "$out/check.exe" $phase $dir *> "$out/$phase.log"
        $LASTEXITCODE | Set-Content "$out/$phase.exit"
        Get-Content "$out/$phase.log"
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
} finally { Pop-Location }

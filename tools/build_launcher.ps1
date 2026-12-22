param([switch]$Testing, [switch]$StageOnly, [switch]$SetupOnly, [switch]$Portable)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$source = Join-Path $root 'launcher'
$stage = Join-Path $root 'out\launcher'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $framework 'csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw 'Install the .NET Framework 4.8 Windows compiler.' }
[void][IO.Directory]::CreateDirectory($stage)
$dest = if ($Portable) { Join-Path $stage 'portable' } elseif ($StageOnly -or $Testing) { $stage } else { $root }
[void][IO.Directory]::CreateDirectory($dest)
$defines = if ($Portable) { '/define:LAUNCHER_PORTABLE' }
$hashes = "/resource:$source\files.sha256,MoreBodies.Hashes"
$icon = Join-Path $stage 'Bodycount.ico'
$png = Join-Path $stage 'Bodycount.png'
& "$PSScriptRoot\build_icon.ps1" -OutputPath $icon -PngPath $png
if (!$Testing) {
    $helper = Join-Path $dest 'bodycount.exe'
    & $compiler /nologo /platform:x64 /optimize+ /warnaserror+ /target:winexe /reference:System.Windows.Forms.dll $defines $hashes "/win32icon:$icon" "/out:$helper" "$source\RecompLauncher.cs" "$source\Runtime.cs"
    if ($LASTEXITCODE) { throw "RecompLauncher helper compilation failed with exit code $LASTEXITCODE." }
    $helper
    if ($SetupOnly) { return }
}

$argsList = @('/nologo','/platform:x64','/optimize+','/warnaserror+','/codepage:65001',
    "/win32manifest:$source\app.manifest", "/resource:$source\MainWindow.xaml,MoreBodies.MainWindow",
    $hashes, "/win32icon:$icon", "/resource:$png,MoreBodies.Icon")
if ($Portable) { $argsList += $defines }
foreach ($assembly in 'System','System.Core','System.Xaml','System.Windows.Forms','WPF\PresentationFramework','WPF\PresentationCore','WPF\WindowsBase') {
    $argsList += "/reference:$framework\$assembly.dll"
}
$files = @("$source\Launcher.cs","$source\Runtime.cs","$source\Setup.cs","$source\Controller.cs","$source\Title.cs")
$output = Join-Path $dest 'Bodycount Launcher.exe'
if ($Testing) {
    $output = Join-Path $stage $(if ($Portable) { 'PortableLauncherTests.exe' } else { 'LauncherTests.exe' })
    $argsList += @('/target:exe','/define:LAUNCHER_TESTING','/main:MoreBodies.LauncherTests')
    $files += @("$root\tools\test_launcher_runtime.cs","$root\tools\test_launcher.cs")
} else { $argsList += '/target:winexe' }
& $compiler @argsList "/out:$output" @files
if ($LASTEXITCODE) { throw "Launcher compilation failed with exit code $LASTEXITCODE." }
$output

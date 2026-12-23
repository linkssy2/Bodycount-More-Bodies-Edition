# Stage an isolated Windows x64 Python 3.12 runtime for both setup entry points.
param([string]$PythonHome)
$ErrorActionPreference = 'Stop'
if (!$PythonHome) {
    $PythonHome = Split-Path (Get-Command python.exe -CommandType Application).Source
}
$target = Join-Path (Split-Path $PSScriptRoot -Parent) 'out\launcher\python'
if (!(Test-Path -LiteralPath "$PythonHome\python312.dll")) { throw 'Supply the Python 3.12 x64 installation folder with -PythonHome.' }
[void][IO.Directory]::CreateDirectory("$target\DLLs")
[void][IO.Directory]::CreateDirectory("$target\Lib")
foreach ($name in 'LICENSE.txt','python.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll') {
    Copy-Item -LiteralPath "$PythonHome\$name" -Destination $target -Force
}
foreach ($name in '_bz2.pyd','_ctypes.pyd','_hashlib.pyd','_lzma.pyd','_socket.pyd','_ssl.pyd',
    'libcrypto-3.dll','libffi-8.dll','libssl-3.dll','zlib1.dll','pyexpat.pyd','select.pyd','unicodedata.pyd') {
    Copy-Item -LiteralPath "$PythonHome\DLLs\$name" -Destination "$target\DLLs" -Force
}
Get-ChildItem -LiteralPath "$PythonHome\Lib" -Filter '*.py' -File | Copy-Item -Destination "$target\Lib" -Force
foreach ($package in 'collections','concurrent','ctypes','email','encodings','html','http',
    'importlib','json','logging','re','tomllib','urllib','xml','zipfile') {
    foreach ($file in Get-ChildItem -LiteralPath "$PythonHome\Lib\$package" -Recurse -Filter '*.py' -File) {
        $path = Join-Path $target $file.FullName.Substring($PythonHome.TrimEnd('\').Length + 1)
        [void][IO.Directory]::CreateDirectory((Split-Path $path))
        Copy-Item -LiteralPath $file.FullName -Destination $path -Force
    }
}
Set-Content -LiteralPath "$target\python312._pth" -Encoding ascii -Value @('DLLs','Lib','.')
& "$target\python.exe" -I -B -c 'import hashlib, ssl, zipfile, xml.etree.ElementTree as ET; ET.fromstring("<menu/>"); ssl.create_default_context()'
if ($LASTEXITCODE) { throw 'The staged Python failed its setup dependency check.' }

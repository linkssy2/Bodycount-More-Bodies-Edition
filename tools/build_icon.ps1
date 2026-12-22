param([Parameter(Mandatory)][string]$OutputPath, [string]$PngPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

# Match the menu pointer's amber target, ice-blue facets and broken ring.
# Render each size directly so the gaps and the center stay visible at 16px.
function New-TargetImage([int]$Size) {
    $bitmap = [Drawing.Bitmap]::new($Size, $Size)
    $canvas = [Drawing.Graphics]::FromImage($bitmap)
    $data = [IO.MemoryStream]::new()
    $ink = [Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(4,20,47))
    $ice = [Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(73,217,255))
    $blue = [Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(13,141,219))
    $gold = [Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(255,186,18))
    $white = [Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(242,252,255))
    try {
        $canvas.SmoothingMode = 'AntiAlias'
        $canvas.ScaleTransform($Size/256.0,$Size/256.0)
        $canvas.FillEllipse($ink,0,0,256,256)
        $canvas.FillPie($white,12,12,232,232,188,164)
        $canvas.FillPie($ice,12,12,232,232,8,164)
        $canvas.FillEllipse($ink,26,26,204,204)
        $canvas.FillPie($gold,40,40,176,176,136,268)
        $canvas.FillEllipse($ink,73,73,110,110)
        $top = [Drawing.Point]::new(128,146)
        $tip = [Drawing.Point]::new(128,236)
        $canvas.FillPolygon($ice,[Drawing.Point[]]@($top,[Drawing.Point]::new(163,199),$tip))
        $canvas.FillPolygon($blue,[Drawing.Point[]]@($top,[Drawing.Point]::new(93,199),$tip))
        $canvas.FillEllipse($ink,80,80,96,96)
        $canvas.FillEllipse($ice,94,94,68,68)
        $canvas.FillPie($blue,94,94,68,68,315,180)
        $bitmap.Save($data,[Drawing.Imaging.ImageFormat]::Png)
        return ,$data.ToArray()
    } finally {
        foreach ($object in $canvas,$bitmap,$ink,$ice,$blue,$gold,$white,$data) { $object.Dispose() }
    }
}

$sizes = 256,128,64,48,32,24,16
$images = foreach ($size in $sizes) { New-TargetImage $size }
if ($PngPath) { [IO.File]::WriteAllBytes($PngPath, $images[0]) }
$writer = [IO.BinaryWriter]::new([IO.File]::Create($OutputPath))
try {
    $writer.Write([byte[]](0,0,1,0,$sizes.Count,0))
    $offset = 6 + 16 * $sizes.Count
    for ($i = 0; $i -lt $sizes.Count; $i++) {
        $dimension = $sizes[$i] % 256
        $writer.Write([byte[]]($dimension,$dimension,0,0,1,0,32,0))
        $writer.Write([int]$images[$i].Length)
        $writer.Write([int]$offset)
        $offset += $images[$i].Length
    }
    foreach ($image in $images) { $writer.Write([byte[]]$image) }
} finally { $writer.Dispose() }

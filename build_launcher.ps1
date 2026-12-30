$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$compiler=Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$python=(Get-Command python.exe).Source
New-Item .cache -ItemType Directory -Force | Out-Null
"static class BuildPaths { public const string Home = @`"$PSScriptRoot`"; public const string Python = @`"$python`"; }" | Set-Content .cache/BuildPaths.cs -Encoding utf8
# Reuse the CarLab track logo at the icon sizes used by Windows Explorer.
Add-Type -AssemblyName System.Drawing
$sizeList=16,24,32,48,64,128,256
$stream=[IO.MemoryStream]::new()
$writer=[IO.BinaryWriter]::new($stream)
$writer.Write([uint16]0)
$writer.Write([uint16]1)
$writer.Write([uint16]$sizeList.Count)
$offset=6+16*$sizeList.Count
$images=@()
foreach ($s in $sizeList) {
    $img=[Drawing.Bitmap]::new($s,$s)
    $g=[Drawing.Graphics]::FromImage($img)
    $g.SmoothingMode='AntiAlias'
    $g.ScaleTransform(($s/36),($s/36))
    $background=[Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#007a67'))
    $outline=[Drawing.Drawing2D.GraphicsPath]::new()
    $outline.AddArc(0,0,20,20,180,90)
    $outline.AddArc(16,0,20,20,270,90)
    $outline.AddArc(16,16,20,20,0,90)
    $outline.AddArc(0,16,20,20,90,90)
    $outline.CloseFigure()
    $g.FillPath($background,$outline)
    $pen=[Drawing.Pen]::new([Drawing.ColorTranslator]::FromHtml('#b6f8d9'),3.2)
    $pen.StartCap=$pen.EndCap='Round'
    $g.DrawLine($pen,9,25,9,14)
    $g.DrawArc($pen,9,8,12,12,180,90)
    $g.DrawLine($pen,15,8,27,8)
    $g.DrawLine($pen,16,26,16,16)
    $g.DrawLine($pen,16,16,27,16)
    $pen.Color=[Drawing.Color]::White
    $g.DrawLine($pen,23,26,23,23)
    $g.DrawLine($pen,23,23,27,23)
    $png=[IO.MemoryStream]::new()
    $img.Save($png,[Drawing.Imaging.ImageFormat]::Png)
    $images+=,($png.ToArray())
    $writer.Write([byte]($s%256))
    $writer.Write([byte]($s%256))
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]32)
    $writer.Write([uint32]$png.Length)
    $writer.Write([uint32]$offset)
    $offset+=$png.Length
    $png.Dispose()
    $pen.Dispose()
    $outline.Dispose()
    $background.Dispose()
    $g.Dispose()
    $img.Dispose()
}
foreach ($imageBytes in $images) { $writer.Write([byte[]]$imageBytes) }
[IO.File]::WriteAllBytes("$PSScriptRoot\.cache\CarLab.ico",$stream.ToArray())
$writer.Dispose()
$stream.Dispose()
& $compiler /nologo /target:winexe /optimize+ /win32icon:.cache\CarLab.ico /out:CarLab.exe /reference:Microsoft.CSharp.dll /reference:System.Windows.Forms.dll launcher.cs .cache\BuildPaths.cs
if ($LASTEXITCODE) { throw 'Build failed' }

# 把 pptx 逐页渲染成 PNG（视觉查看用），可选同时导出 PDF
# 用法：
#   powershell -File render_pages.ps1 -Pptx <成品.pptx> -OutDir <项目>\renders
#   powershell -File render_pages.ps1 -Pptx <成品.pptx> -OutDir <项目>\renders -Pdf
param(
    [Parameter(Mandatory = $true)][string]$Pptx,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [int]$Width = 1600,
    [int]$Height = 900,
    [switch]$Pdf
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path $Pptx)) { Write-Error "找不到 pptx：$Pptx"; exit 1 }
$Pptx = (Resolve-Path $Pptx).Path
if (-not (Get-Command New-Object)) { Write-Error "需要 Windows PowerShell"; exit 1 }

# 清空旧图，避免上次残留混进本次复核
if (Test-Path $OutDir) { Remove-Item $OutDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$ppt = $null
$pres = $null
try {
    $ppt = New-Object -ComObject PowerPoint.Application
    # Open(Filename, ReadOnly, Untitled, WithWindow)
    $pres = $ppt.Presentations.Open($Pptx, $true, $false, $false)
    $pres.Export($OutDir, 'PNG', $Width, $Height)
    $pages = $pres.Slides.Count
    if ($Pdf) {
        $pdfPath = Join-Path $OutDir ((Split-Path $Pptx -LeafBase) + '.pdf')
        # SaveAs 32 = ppSaveAsPDF
        $pres.SaveAs($pdfPath, 32)
        Write-Host "PDF: $pdfPath"
    }
    $pres.Close()
}
catch {
    Write-Error ("渲染失败：" + $_.Exception.Message + "（先确认本机装有 PowerPoint 且没弹对话框）")
    exit 2
}
finally {
    if ($ppt) {
        $ppt.Quit()
        [System.Runtime.InteropServices.Marshal]::ReleaseComObject($ppt) | Out-Null
    }
}

# 统一改名 p01.png / p02.png，避免"幻灯片10"排在"幻灯片2"前面
$i = 0
Get-ChildItem $OutDir -Filter *.PNG | Sort-Object { [int](($_.BaseName -replace '\D', '')) } | ForEach-Object {
    $i++
    $new = Join-Path $OutDir ("p{0:D2}.png" -f $i)
    if ($_.FullName -ne $new) { Move-Item $_.FullName $new -Force }
}
Write-Host ("渲染完成：{0} 页 -> {1}（{2}x{3}）" -f $pages, $OutDir, $Width, $Height)
Write-Host "下一步：用 read_image 逐页看，别只看参数。"

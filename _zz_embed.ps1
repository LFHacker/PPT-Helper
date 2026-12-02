param(
    [string]$Src,
    [string]$Dst
)
$ErrorActionPreference = 'Stop'
if (Test-Path $Dst) { Remove-Item $Dst -Force }
$ppt = New-Object -ComObject PowerPoint.Application
$pres = $ppt.Presentations.Open($Src, $false, $false, $false)
# 24 = ppSaveAsOpenXMLPresentation, 3rd arg = EmbedTrueTypeFonts
$pres.SaveAs($Dst, 24, $true)
$pres.Close()
$ppt.Quit()
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($pres) | Out-Null
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($ppt) | Out-Null
[GC]::Collect()
Write-Output ("embedded -> " + $Dst + "  " + [math]::Round((Get-Item $Dst).Length/1MB,1) + " MB")

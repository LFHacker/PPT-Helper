param([string]$Deck)
$ErrorActionPreference = 'Stop'
$ppt = $null
try {
    $ppt = New-Object -ComObject PowerPoint.Application
    $pres = $ppt.Presentations.Open($Deck, $true, $false, $false)
    $n = $pres.Slides.Count
    $pres.Close()
    $ppt.Quit()
    [System.Runtime.Interopservices.Marshal]::ReleaseComObject($pres) | Out-Null
    [System.Runtime.Interopservices.Marshal]::ReleaseComObject($ppt) | Out-Null
    [GC]::Collect()
    Write-Output "OK $n"
    exit 0
}
catch {
    Write-Output ("FAIL " + $_.Exception.Message)
    try { $ppt.Quit() } catch {}
    exit 1
}

# ensure_pwsh.ps1 —— 安装 PowerShell 7（新机只有 5.1 时用）
#   优先级：winget 静默安装 → 官方 MSI 下载安装 → 提示手工安装
#   需要管理员权限时，请用提权的 PowerShell 7/5.1 运行本脚本；本脚本会自检并说明。
param([switch]$Quiet)
$ErrorActionPreference = 'Stop'

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (Get-Command pwsh -ErrorAction SilentlyContinue) {
    $v = & pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'
    Write-Host "已安装 PowerShell $v" -ForegroundColor Green
    exit 0
}

Write-Host "未检测到 PowerShell 7，开始安装…" -ForegroundColor Yellow

# 1) winget
if (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host "  用 winget 安装 Microsoft.PowerShell"
    & winget install --id Microsoft.PowerShell --source winget --accept-source-agreements --accept-package-agreements --silent
    if ($LASTEXITCODE -eq 0 -and (Get-Command pwsh -ErrorAction SilentlyContinue)) {
        Write-Host "  安装完成：pwsh $(& pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()')" -ForegroundColor Green
        exit 0
    }
    Write-Host "  winget 未成功（$LASTEXITCODE），改用官方 MSI" -ForegroundColor Yellow
}

# 2) 官方 MSI（x64；ARM64 请改用 GitHub 上的 arm64 包）
$arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x64' }
$url  = "https://github.com/PowerShell/PowerShell/releases/latest/download/PowerShell-7-win-$arch.msi"
$msi  = Join-Path $env:TEMP "PowerShell-7-win-$arch.msi"
Write-Host "  下载 $url"
try {
    Invoke-WebRequest -Uri $url -OutFile $msi -UseBasicParsing
} catch {
    Write-Host "  下载失败：$($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  手工安装：https://aka.ms/powershell-release?tag=stable" -ForegroundColor Yellow
    exit 1
}
Write-Host "  静默安装…"
$p = Start-Process msiexec.exe -ArgumentList @('/i', "`"$msi`"", '/quiet', '/norestart') -Wait -PassThru
if ($p.ExitCode -ne 0) {
    Write-Host "  MSI 退出码 $($p.ExitCode)；若为 1603/1625 请用管理员身份重试" -ForegroundColor Red
    exit 1
}
if (Get-Command pwsh -ErrorAction SilentlyContinue) {
    Write-Host "  安装完成：pwsh $(& pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()')" -ForegroundColor Green
    exit 0
}
Write-Host "  已安装但当前会话 PATH 未刷新：请重开终端后再跑一次环境自检" -ForegroundColor Yellow
exit 0

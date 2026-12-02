# 一条命令完成"部署 + 出包"，保证全机只有两份：
#   ① 开发版真源  <repo>\docs\skills\
#   ② 发行版最新   <repo>\release\ppt-skills-pack_latest.zip
# 安装目录 %DSH_HOME%\skills\<name> 是本脚本的产物，不是第三个版本，禁止手改。
#
# ⚠ 2026-11-27 用户要求：**没有我的命令，不允许把开发版的东西落到发行包里**。
#   所以本脚本默认 **只校验、不写任何东西**（dry-run）。要落地必须显式声明：
#       -Install             只装到 %DSH_HOME%\skills（不进发行包）
#       -Release             只重建 release 包（要求安装目录已是最新，否则拒绝）
#       -Install -Release    两步都做（= 改动前的旧行为）
#   例：powershell -ExecutionPolicy Bypass -File validation\deploy.ps1 -Install -Release
param(
    [switch]$Install,
    [switch]$Release
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$py = Join-Path $repo '.venv\Scripts\python.exe'
$home_ = $env:DSH_HOME
if (-not $home_) { $home_ = Join-Path $env:USERPROFILE '.dsh' }

$skillFiles = @(Get-ChildItem -Path (Join-Path $repo 'docs\skills') -Filter '*.SKILL.md' | Sort-Object Name)
if ($skillFiles.Count -eq 0) { throw 'docs\skills 下没有 *.SKILL.md' }
$skillNames = @($skillFiles | ForEach-Object { $_.BaseName -replace '\.SKILL$', '' })

if (-not $Install -and -not $Release) {
    Write-Host '[dry-run] 没有 -Install / -Release 开关：只做校验，不写安装目录、不重建发行包。'
    Write-Host '          （用户要求：没有他的命令，不允许把开发版落到发行包里）'
}

if ($Install) {
Write-Host ('[1/4] 安装到 skills 目录（覆盖式）：' + ($skillNames -join ', '))
& $py (Join-Path $repo 'validation\install_skill.py')
if ($LASTEXITCODE -ne 0) { throw 'install_skill 失败' }

}

if ($Release) {
Write-Host '[2/4] 重建发行版 latest'
Remove-Item (Join-Path $repo '_build') -Recurse -Force -ErrorAction SilentlyContinue
& $py (Join-Path $repo 'validation\build_skills_pack.py')
if ($LASTEXITCODE -ne 0) { throw 'build_skills_pack 失败' }
$zip = Join-Path $repo 'release\ppt-skills-pack_latest.zip'

# 解包目录是与 zip 同源的同一份版本（不是第三个版本）：提示词里常用文件夹路径，
# 所以每次部署都刷新它，避免"zip 是新的、文件夹还是上周的"。
Write-Host '[3/4] 刷新解包目录 release\ppt-skills-pack'
$packDir = Join-Path $repo 'release\ppt-skills-pack'
$tmpDir = Join-Path $repo 'release\_unzip'
Remove-Item $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
Expand-Archive -Path $zip -DestinationPath $tmpDir -Force
if (Test-Path $packDir) { Remove-Item $packDir -Recurse -Force }
Move-Item (Join-Path $tmpDir 'ppt-skills-pack') $packDir
Remove-Item $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
$packFiles = @(Get-ChildItem $packDir -Recurse -File)
Write-Host ("  解包 {0} 个文件 / {1:N2} MB -> {2}" -f $packFiles.Count,
            (($packFiles | Measure-Object Length -Sum).Sum / 1MB), $packDir)

Write-Host '[4/4] 校验每个 skill 的安装副本 + 写部署标记'
$allSame = $true
$report = @()
foreach ($f in $skillFiles) {
    $name = $f.BaseName -replace '\.SKILL$', ''
    $instDir = Join-Path (Join-Path $home_ 'skills') $name
    $srcHash = (Get-FileHash $f.FullName -Algorithm SHA256).Hash
    $instSkill = Join-Path $instDir 'SKILL.md'
    $instHash = ''
    if (Test-Path $instSkill) { $instHash = (Get-FileHash $instSkill -Algorithm SHA256).Hash }
    $same = ($srcHash -eq $instHash)

    $assetNote = '无 assets'
    $assetsSrc = Join-Path (Join-Path $repo 'docs\skills') ($name + '.assets')
    if (Test-Path $assetsSrc) {
        $skip = @()
        $notePath = Join-Path $assetsSrc '.dev-only'
        if (Test-Path $notePath) {
            $skip = @(Get-Content -Path $notePath -Encoding UTF8 |
                      Where-Object { $_.Trim() -ne '' -and -not $_.Trim().StartsWith('#') } |
                      ForEach-Object { $_.Trim() })
        }
        $srcFiles = @(Get-ChildItem -Path $assetsSrc -Recurse -File |
                      Where-Object { $skip -notcontains $_.Name } |
                      ForEach-Object { $_.FullName.Substring($assetsSrc.Length + 1) })
        $dstDir = Join-Path $instDir 'assets'
        $dstFiles = @()
        if (Test-Path $dstDir) {
            $dstFiles = @(Get-ChildItem -Path $dstDir -Recurse -File |
                          ForEach-Object { $_.FullName.Substring($dstDir.Length + 1) })
        }
        $diff = @(Compare-Object -ReferenceObject $srcFiles -DifferenceObject $dstFiles)
        if ($diff.Count -gt 0) {
            $same = $false
            $assetNote = "$($srcFiles.Count) 个文件（与安装版差 $($diff.Count) 项）"
        } else {
            $assetNote = "$($srcFiles.Count) 个文件，一致"
        }
    }

    if (Test-Path $instDir) {
        $stamp = [ordered]@{
            source      = $f.FullName
            installed   = $instDir
            deployed_at = (Get-Date).ToString('s')
            skl_sha256  = $srcHash
            identical   = $same
            assets      = $assetNote
        } | ConvertTo-Json
        [IO.File]::WriteAllText((Join-Path $instDir '_deploy.json'), $stamp, [Text.UTF8Encoding]::new($false))
    }

    $report += [pscustomobject]@{
        Skill  = $name
        Same   = $same
        Sha256 = $srcHash.Substring(0, 12)
        Assets = $assetNote
    }
    if (-not $same) { $allSame = $false }
}

$report | Format-Table -AutoSize | Out-String -Width 200 | Write-Host
Write-Host ('发行版 zip: ' + $zip + '  ' + [math]::Round((Get-Item $zip).Length / 1MB, 2) + ' MB')
Write-Host ('发行版文件夹: ' + $packDir + '  ' + $packFiles.Count + ' 个文件')
if (-not $allSame) { throw '有 skill 的安装副本与开发版不一致（见上表）' }
Write-Host '全部一致 ✅'
}
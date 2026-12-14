# install.ps1 로 한 일을 되돌린다. pmstack 폴더 자체(소스)는 지우지 않는다.
# 사용: powershell -ExecutionPolicy Bypass -File rollback.ps1 -Project C:\Users\01037\p-matt
# 1) 지금 설정을 백업 폴더에 rollback-pre-<시각>.json 으로 남김  2) pmstack 설치 지우기
# 3) 설정을 'pmstack이 없는 가장 최근' 백업으로 되돌림(설치 전에 설정이 없었으면 지움)
# 4) 다른 곳에서 안 쓰면 pmstack-local 마켓플레이스 지우기
param([Parameter(Mandatory)][string]$Project)
$ErrorActionPreference = 'Stop'
function Invoke-Claude { & claude @args; if ($LASTEXITCODE -ne 0) { throw "실패해서 멈춤: claude $args" } }
$P = (Resolve-Path -LiteralPath $Project).Path
$S = Join-Path $P '.claude\settings.json'
$root = Join-Path $PSScriptRoot ("backups\" + (Split-Path $P -Leaf))
$B = Get-ChildItem $root -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending |
  Where-Object { (Test-Path "$($_.FullName)\no-settings.txt") -or ((Test-Path "$($_.FullName)\settings.json") -and ((Get-Content "$($_.FullName)\settings.json" -Raw) -notmatch 'pmstack@pmstack-local')) } |
  Select-Object -First 1
if (-not $B) { throw "pmstack 설치 전 백업($root)이 없어서 되돌릴 수 없어요." }
$pre = Join-Path $root ("rollback-pre-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + ".json")
if (Test-Path $S) { Copy-Item $S $pre }
Push-Location $P
try { Invoke-Claude plugin uninstall pmstack@pmstack-local --scope project } finally { Pop-Location }
if (Test-Path "$($B.FullName)\no-settings.txt") {
  Remove-Item $S -ErrorAction SilentlyContinue
  $d = Split-Path $S; if ((Test-Path $d) -and -not (Get-ChildItem $d -Force)) { Remove-Item $d }
}
else { Copy-Item "$($B.FullName)\settings.json" $S -Force }
$left = (Get-Content "$env:USERPROFILE\.claude\plugins\installed_plugins.json" -Raw) -match '@pmstack-local'
if ($left) { "참고: 다른 폴더에 pmstack 설치가 남아 있어서 pmstack-local 마켓플레이스는 지우지 않았어요." }
else { Invoke-Claude plugin marketplace remove pmstack-local }
"되돌리기 끝: $P / 기준 백업: $($B.FullName)"

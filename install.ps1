# pmstack을 한 프로젝트 폴더에만(project 범위) 설치하고, 그 폴더에서 원래 pstack·mattpocock 플러그인을 끈다.
# 사용: powershell -ExecutionPolicy Bypass -File install.ps1 -Project C:\Users\01037\p-matt
# 먼저 그 폴더 설정을 backups\<폴더 이름>\<시각>\ 에 남긴다. 되돌리기: rollback.ps1 -Project <같은 폴더>
param([Parameter(Mandatory)][string]$Project)
$ErrorActionPreference = 'Stop'
function Invoke-Claude { & claude @args; if ($LASTEXITCODE -ne 0) { throw "실패해서 멈춤: claude $args" } }
$P = (Resolve-Path -LiteralPath $Project).Path
$S = Join-Path $P '.claude\settings.json'
if ((Test-Path $S) -and ((Get-Content $S -Raw) -match '"pmstack@pmstack-local"\s*:\s*true')) {
  "이미 설치돼 있어요. 다시 설치하려면 먼저 rollback.ps1을 돌리세요."; exit 0
}
$B = Join-Path $PSScriptRoot ("backups\" + (Split-Path $P -Leaf) + "\" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory $B | Out-Null
if (Test-Path $S) { Copy-Item $S "$B\settings.json" } else { New-Item "$B\no-settings.txt" -ItemType File | Out-Null }
Copy-Item "$env:USERPROFILE\.claude\plugins\installed_plugins.json" $B
Copy-Item "$env:USERPROFILE\.claude\plugins\known_marketplaces.json" $B
Push-Location $P
try {
  Invoke-Claude plugin marketplace add $PSScriptRoot --scope project
  Invoke-Claude plugin install pmstack@pmstack-local --scope project
  foreach ($plugin in 'mattpocock-skills@mattpocock', 'pstack@pstack-claude', 'pstack@synced') {
    & claude plugin disable $plugin --scope project
    if ($LASTEXITCODE -ne 0) { "주의: $plugin 끄기 실패(설치 안 됐거나 이미 꺼짐). 나머지는 계속." }
  }
} finally { Pop-Location }
"설치 끝: $P / 백업: $B"

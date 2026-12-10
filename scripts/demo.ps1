# 체험 모드로 앱 실행 (Supabase·구글 로그인 없이 가상 학교로)
#   powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
# 하는 일: 가상 학교가 없으면 만들고 -> 이 창에서만 운영 Supabase 변수를 빼고 -> DEMO=on 으로 서버 실행
# (운영 변수를 빼는 것은 이 PowerShell 창 안에서만입니다. Windows 설정·다른 창·운영 Space 에는 영향 없음)
param([int]$Port = 7860)

$here = Split-Path -Parent $PSScriptRoot
Set-Location $here

if (-not (Test-Path "practice_data\demo_school\db.json")) {
    Write-Host "가상 학교를 만듭니다 (처음 한 번, 몇 초)..."
    python scripts\make_demo_school.py
    if ($LASTEXITCODE -ne 0) { Write-Host "가상 학교 만들기 실패. 위 메시지를 확인하세요."; exit 1 }
}

foreach ($n in "SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_PUBLISHABLE_KEY") {
    Remove-Item "Env:$n" -ErrorAction SilentlyContinue
}
$env:DEMO = "on"
$env:PORT = "$Port"
Write-Host "체험 모드: http://localhost:$Port  (끝내려면 Ctrl+C)"
try {
    python -m app.server
} finally {
    Remove-Item Env:DEMO -ErrorAction SilentlyContinue      # 끝나면 이 창의 체험 표시도 지움
    Write-Host "체험 모드를 끝냈습니다. 운영 작업(06 적재 등)은 새 PowerShell 창에서 하세요."
}

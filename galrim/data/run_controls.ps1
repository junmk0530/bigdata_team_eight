# 음성 대조군(같은 기사를 두 매체로 복제)을 Gemini와 Cursor로 차례로 측정한다. 갈림이 나오면 모두 오탐이다.
$env:PYTHONIOENCODING = "utf-8"
$py = "..\issue-jongmok\.venv\Scripts\python.exe"
Set-Location (Split-Path $PSScriptRoot)

$env:LLM_PROVIDER = "openai"
"== gemini =="
& $py -u -m galrim control 10 2>&1 | ForEach-Object { "$_" }

$env:LLM_PROVIDER = "cursor"
"== cursor =="
& $py -u -m galrim control 10 2>&1 | ForEach-Object { "$_" }
"== done =="

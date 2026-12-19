# 같은 이슈를 Gemini와 Cursor로 차례로 분석해 실행 기록에 따로 저장한다. 화면용 저장분은 건드리지 않는다.
$env:PYTHONIOENCODING = "utf-8"
$py = "..\issue-jongmok\.venv\Scripts\python.exe"
Set-Location (Split-Path $PSScriptRoot)

$env:LLM_PROVIDER = "openai"
"== gemini ==" 
& $py -u -m galrim analyze 50 --run gemini-3.5-flash-lite 2>&1 | ForEach-Object { "$_" }

$env:LLM_PROVIDER = "cursor"
"== cursor ==" 
& $py -u -m galrim analyze 50 --run cursor-composer-2.5 2>&1 | ForEach-Object { "$_" }
"== done =="

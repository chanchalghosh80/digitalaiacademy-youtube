$ErrorActionPreference = "Continue"
$ProjectDir = "F:\youtube-automation"
Set-Location $ProjectDir

$LogDir = Join-Path $ProjectDir "logs"
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir | Out-Null
}
$LogFile = Join-Path $LogDir "auto_publish.log"
$Timestamp = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') IST"

"===== [$Timestamp] Starting automated Short build & public upload =====" | Out-File -FilePath $LogFile -Append -Encoding utf8

# Resolve python explicitly for Task Scheduler environments
$PythonExe = "C:\Users\Srabanti Ghosh\AppData\Local\Programs\Python\Python310\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = (Get-Command python -ErrorAction SilentlyContinue).Source
}
if (-not $PythonExe) {
    $PythonExe = "python"
}

& $PythonExe "$ProjectDir\cli.py" run --format short --backend auto --privacy public *>> $LogFile
$ExitCode = $LASTEXITCODE

$EndTime = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
"===== [$EndTime] Finished (exit code: $ExitCode) =====" | Out-File -FilePath $LogFile -Append -Encoding utf8
exit $ExitCode

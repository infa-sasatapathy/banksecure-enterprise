$ErrorActionPreference='Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$env:APP_ENV='local'; $env:AUTH_MODE='local'; $env:SQLITE_PATH=(Join-Path (Get-Location) 'local-banksecure.db')
foreach ($role in @('INGEST','ANALYST','SUPERVISOR','AUDITOR')) {
  $token=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')
  [Environment]::SetEnvironmentVariable("LOCAL_${role}_TOKEN",$token,'Process')
  Write-Host "$role : $token"
}
Set-Location backend
& ..\.venv312\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log

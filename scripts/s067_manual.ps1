param([ValidateSet('start','stop','status','text','unavailable','reset')][string]$Action='start',[int]$Port=61739)
$ErrorActionPreference='Stop'
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtimeFolder=if($Port -eq 61739){'manual'}else{'manual-'+$Port}
$runtimeRoot=Join-Path (Split-Path $repoRoot) ('s06-s07-runtime/'+$runtimeFolder)
$manifestPath=Join-Path $runtimeRoot 'server.json'
$baseUrl='http://127.0.0.1:'+$Port
if($Port -lt 1024 -or $Port -gt 65535){throw 'Invalid loopback port'}
if($Action -eq 'start'){
  New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null
  if(Test-Path -LiteralPath $manifestPath){throw 'Manifest already exists. Use status/stop first.'}
  $env:PYTHON_DOTENV_DISABLED='1';$env:PYTHONUTF8='1'
  # Reuse the existing public tokenizer cache; do not install or fetch models.
  $cache=Join-Path (Split-Path $repoRoot) 'runtime/tiktoken'
  if(Test-Path -LiteralPath $cache){$env:TIKTOKEN_CACHE_DIR=$cache}
  $pythonPath=(Get-Command python -CommandType Application | Select-Object -First 1).Source
  $process=Start-Process -FilePath $pythonPath -ArgumentList @('-m','tests.s067_manual_server',[string]$Port) -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimeRoot 'stdout.log') -RedirectStandardError (Join-Path $runtimeRoot 'stderr.log')
  $record=@{pid=$process.Id;start_ticks=$process.StartTime.ToUniversalTime().Ticks;repo=$repoRoot;port=$Port;module='tests.s067_manual_server'}
  $record | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding utf8
  for($attempt=0;$attempt -lt 100;$attempt++){
    if($process.HasExited){throw 'Owned manual server failed; inspect private stderr.log'}
    try {if((Invoke-WebRequest -Uri ($baseUrl+'/__s067') -TimeoutSec 1).StatusCode -eq 200){Write-Output ('READY '+$baseUrl+'/__s067');exit 0}}catch{}
    Start-Sleep -Milliseconds 250
  }
  throw 'Startup timeout; manifest retained for safe stop'
}
if($Action -eq 'stop'){
  if(!(Test-Path -LiteralPath $manifestPath)){throw 'No owned server manifest'}
  $record=Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
  if($record.repo -ne $repoRoot -or $record.module -ne 'tests.s067_manual_server' -or $record.port -ne $Port){throw 'Unexpected manifest scope'}
  $ownedProcess=Get-Process -Id $record.pid -ErrorAction SilentlyContinue
  if($ownedProcess){
    if($ownedProcess.StartTime.ToUniversalTime().Ticks -ne $record.start_ticks){throw 'PID reused; refusing stop'}
    $expectedPython=(Get-Command python -CommandType Application | Select-Object -First 1).Source
    if($ownedProcess.Path -ne $expectedPython){throw 'Unexpected owned executable'}
    Stop-Process -Id $record.pid
  }
  Remove-Item -LiteralPath $manifestPath
  Write-Output 'STOPPED owned manual server only';exit 0
}
if($Action -eq 'status'){Invoke-RestMethod -Uri ($baseUrl+'/__s07/state') | ConvertTo-Json -Depth 8;exit 0}
if($Action -eq 'reset'){$path='/__s067/reset';$body='{}'}else{$path='/__s07/change';$body=@{mode=$Action}|ConvertTo-Json}
Invoke-RestMethod -Method Post -Uri ($baseUrl+$path) -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 8

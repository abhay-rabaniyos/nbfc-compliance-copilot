$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Local = Join-Path $Root '.local'
$Ollama = Join-Path $Local 'runtime/ollama.exe'
$env:OLLAMA_HOST = '127.0.0.1:11435'
$env:OLLAMA_MODELS = Join-Path $Local 'models'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:TEMP = Join-Path $Local 'tmp'
$env:TMP = $env:TEMP
$HealthUrl = 'http://127.0.0.1:11435/api/version'
New-Item -ItemType Directory -Force $env:TEMP, $env:OLLAMA_MODELS | Out-Null

if (-not (Test-Path -LiteralPath $Ollama)) {
    throw 'Portable Ollama is missing. Run scripts/setup-local.ps1 first.'
}

try {
    Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 1 -ErrorAction Stop | Out-Null
    return
} catch {
    $Server = Start-Process -FilePath $Ollama -ArgumentList 'serve' -PassThru -WindowStyle Hidden `
        -WorkingDirectory $Local -RedirectStandardOutput (Join-Path $Local 'ollama.stdout.log') `
        -RedirectStandardError (Join-Path $Local 'ollama.stderr.log')
}

for ($Attempt = 0; $Attempt -lt 20; $Attempt++) {
    if ($Server.HasExited) { throw 'Ollama exited. See .local/ollama.stderr.log.' }
    try {
        Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 1 -ErrorAction Stop | Out-Null
        return
    } catch {
        Start-Sleep -Milliseconds 500
    }
}
throw 'Local Ollama did not respond on port 11435. See .local/ollama.stderr.log.'

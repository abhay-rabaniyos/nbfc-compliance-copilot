param([string]$ModelPath, [string]$ModelAlias = 'granite-3.3-2b', [switch]$Cpu,
      [ValidateRange(1, 65535)][int]$Port = 11436)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Local = Join-Path $Root '.local'
$Runtime = Join-Path $Local 'llama-cpp'
$env:TEMP = Join-Path $Local 'tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$ServerPath = Get-ChildItem -LiteralPath $Runtime -Filter 'llama-server.exe' -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
if (-not $ServerPath) { throw 'llama-server.exe was not found under .local/llama-cpp.' }
if (-not $ModelPath) {
    $ModelPath = Join-Path $Local 'models/ibm-granite_granite-3.3-2b-instruct-Q4_K_M.gguf'
}
$Model = (Get-Item -LiteralPath $ModelPath -ErrorAction Stop).FullName
$Health = "http://127.0.0.1:$Port/health"
try {
    Invoke-RestMethod -Uri $Health -TimeoutSec 1 -ErrorAction Stop | Out-Null
    return
} catch {
    $Layers = if ($Cpu) { 0 } else { 99 }
    $Arguments = @('--host', '127.0.0.1', '--port', $Port, '--model', ('"{0}"' -f $Model),
        '--alias', $ModelAlias, '--ctx-size', '4096', '--threads', '6',
        '--n-gpu-layers', $Layers, '--parallel', '1', '--cors-origins', 'localhost', '--jinja')
    if (-not $Cpu) {
        $Devices = & $ServerPath --list-devices 2>&1
        $Discrete = $Devices | Select-String '^\s*(Vulkan\d+):\s+NVIDIA' | Select-Object -First 1
        if ($Discrete) { $Arguments += @('--device', $Discrete.Matches[0].Groups[1].Value) }
    }
    $Server = Start-Process -FilePath $ServerPath -ArgumentList $Arguments -PassThru -WindowStyle Hidden `
        -WorkingDirectory $Local -RedirectStandardOutput (Join-Path $Local 'llama.stdout.log') `
        -RedirectStandardError (Join-Path $Local 'llama.stderr.log')
}
for ($Attempt = 0; $Attempt -lt 40; $Attempt++) {
    if ($Server.HasExited) { throw 'llama.cpp exited. See .local/llama.stderr.log.' }
    try {
        Invoke-RestMethod -Uri $Health -TimeoutSec 1 -ErrorAction Stop | Out-Null
        return
    } catch {
        Start-Sleep -Milliseconds 500
    }
}
throw 'llama.cpp is still loading or failed to respond. See .local/llama.stderr.log.'

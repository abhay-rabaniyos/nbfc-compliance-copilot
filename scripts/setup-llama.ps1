param([switch]$ModelOnly)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Local = Join-Path $Root '.local'
$Runtime = Join-Path $Local 'llama-cpp'
$Downloads = Join-Path $Local 'downloads'
$Models = Join-Path $Local 'models'
$env:TEMP = Join-Path $Local 'tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $Runtime, $Downloads, $Models, $env:TEMP | Out-Null

$Server = Get-ChildItem -LiteralPath $Runtime -Filter 'llama-server.exe' -Recurse | Select-Object -First 1
if (-not $ModelOnly -and -not $Server) {
    $Archive = Join-Path $Downloads 'llama-vulkan.zip'
    if (-not (Test-Path -LiteralPath $Archive) -or (Get-Item -LiteralPath $Archive).Length -ne 39145625) {
        curl.exe -fsSL --continue-at - --connect-timeout 15 --max-time 300 --output $Archive https://github.com/ggml-org/llama.cpp/releases/download/b12758/llama-b12758-bin-win-vulkan-x64.zip
        if ($LASTEXITCODE) { throw 'llama.cpp download interrupted. Re-run to resume.' }
    }
    if ((Get-Item -LiteralPath $Archive).Length -ne 39145625) { throw 'llama.cpp archive size mismatch.' }
    Expand-Archive -LiteralPath $Archive -DestinationPath $Runtime -Force
}

$Digest = '555b91485955bc96eb445b57dd4bbf8809aa7d8cce7c313f4f8bc5b2340896b4'
$Model = Join-Path $Models 'ibm-granite_granite-3.3-2b-instruct-Q4_K_M.gguf'
if (-not (Test-Path -LiteralPath $Model)) {
    $Python = Join-Path $Local 'venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $Python)) {
        throw 'Provision Python and the CPU models with setup-local.ps1 and setup-reranker.ps1 first.'
    }
    $env:HF_HOME = Join-Path $Local 'huggingface'
    $env:HF_HUB_DISABLE_TELEMETRY = '1'
    & $Python -c "from huggingface_hub import hf_hub_download; hf_hub_download('bartowski/ibm-granite_granite-3.3-2b-instruct-GGUF', 'ibm-granite_granite-3.3-2b-instruct-Q4_K_M.gguf', revision='4e06dce39d4c5fcf65ca1cc69b92962e411d38e1', local_dir='.local/models')"
    if ($LASTEXITCODE) { throw 'Granite download interrupted. Re-run to resume.' }
}
if ((Get-FileHash -LiteralPath $Model -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Digest) {
    throw 'Granite checksum mismatch.'
}
if (-not $ModelOnly) { & (Join-Path $PSScriptRoot 'start-llama.ps1') }

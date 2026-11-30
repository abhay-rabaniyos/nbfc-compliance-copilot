param([switch]$SkipModels, [switch]$WithOcr, [string]$PythonExecutable)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Local = Join-Path $Root '.local'
$env:UV_CACHE_DIR = Join-Path $Local 'uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Local 'python'
$env:UV_PYTHON_BIN_DIR = Join-Path $Local 'bin'
$env:UV_NO_MODIFY_PATH = '1'
$env:TEMP = Join-Path $Local 'tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP, '.local/downloads', '.local/runtime', '.local/models' | Out-Null

if (-not (Test-Path -LiteralPath '.local/venv/Scripts/python.exe')) {
    if (-not $PythonExecutable) { $PythonExecutable = '3.11' }
    uv venv --python $PythonExecutable .local/venv
    if ($LASTEXITCODE) { throw 'Unable to create the local Python environment.' }
}
uv pip install --python .local/venv/Scripts/python.exe -c constraints.txt -r requirements.txt
if ($LASTEXITCODE) { throw 'Unable to install the local Python dependencies.' }
if ($WithOcr) {
    uv pip install --python .local/venv/Scripts/python.exe -c constraints.txt -r requirements-ocr.txt
    if ($LASTEXITCODE) { throw 'Unable to install the local OCR dependencies.' }
    $OcrDirectory = Join-Path $Local 'ocr'
    $English = Join-Path $OcrDirectory 'english.onnx'
    $OcrDigest = 'e8770c967605983d1570cdf5352041dfb68fa0c21664f49f47b155abd3e0e318'
    New-Item -ItemType Directory -Force $OcrDirectory | Out-Null
    if (-not (Test-Path -LiteralPath $English)) {
        $Partial = "$English.partial"
        curl.exe -fsSL --continue-at - --connect-timeout 15 --max-time 300 --output $Partial https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/rec/en_PP-OCRv4_rec_mobile.onnx
        if ($LASTEXITCODE) { throw 'English OCR download interrupted. Re-run setup to resume.' }
        if ((Get-FileHash -LiteralPath $Partial -Algorithm SHA256).Hash.ToLowerInvariant() -ne $OcrDigest) {
            throw 'English OCR checksum mismatch.'
        }
        Move-Item -LiteralPath $Partial -Destination $English
    }
    if ((Get-FileHash -LiteralPath $English -Algorithm SHA256).Hash.ToLowerInvariant() -ne $OcrDigest) {
        throw 'English OCR checksum mismatch.'
    }
}
if ($SkipModels) { exit 0 }

$Ollama = Join-Path $Local 'runtime/ollama.exe'
if (-not (Test-Path -LiteralPath $Ollama)) {
    $Archive = Join-Path $Local 'downloads/ollama.zip'
    $ExpectedSize = 1718318809
    if (-not (Test-Path -LiteralPath $Archive) -or (Get-Item -LiteralPath $Archive).Length -ne $ExpectedSize) {
        curl.exe -fsSL --continue-at - --connect-timeout 15 --max-time 900 --output $Archive https://github.com/ollama/ollama/releases/download/v0.40.19/ollama-windows-amd64.zip
        if ($LASTEXITCODE) { throw 'Unable to finish downloading portable Ollama. Re-run setup to resume.' }
    }
    if ((Get-Item -LiteralPath $Archive).Length -ne $ExpectedSize) { throw 'Ollama archive size mismatch.' }
    Expand-Archive -LiteralPath $Archive -DestinationPath (Split-Path -Parent $Ollama) -Force
    if (-not (Test-Path -LiteralPath $Ollama)) { throw 'Ollama executable is missing from the extracted archive.' }
}

& (Join-Path $PSScriptRoot 'start-ollama.ps1')
foreach ($Model in @('granite3.3:2b', 'all-minilm')) {
    & $Ollama pull $Model
    if ($LASTEXITCODE) { throw "Unable to download $Model." }
}

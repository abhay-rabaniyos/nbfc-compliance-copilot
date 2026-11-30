$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$env:UV_CACHE_DIR = Join-Path $Root '.local/uv-cache'
$env:TEMP = Join-Path $Root '.local/tmp'
$env:TMP = $env:TEMP
if (-not (Test-Path -LiteralPath '.local/venv/Scripts/python.exe')) {
    throw 'Run scripts/setup-local.ps1 -SkipModels first.'
}
uv pip install --python .local/venv/Scripts/python.exe -c constraints.txt -r requirements-reranker.txt
if ($LASTEXITCODE) { throw 'Unable to install cross-encoder dependencies.' }

New-Item -ItemType Directory -Force $env:TEMP, '.local/reranker', '.local/encoder' | Out-Null
$ModelSources = @{
    'reranker' = 'https://huggingface.co/cross-encoder/ms-marco-MiniLM-L2-v2/resolve/2e4ad43'
    'encoder' = 'https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/d83dd37'
}
$Files = @{
    'tokenizer.json' = 'tokenizer.json'
    'model.onnx' = 'onnx/model_quint8_avx2.onnx'
}
foreach ($Model in $ModelSources.Keys) {
    foreach ($Name in $Files.Keys) {
        $Output = Join-Path ".local/$Model" $Name
        if (Test-Path -LiteralPath $Output) { continue }
        $Partial = "$Output.partial"
        curl.exe -fsSL --connect-timeout 15 --max-time 300 --continue-at - --output $Partial "$($ModelSources[$Model])/$($Files[$Name])"
        if ($LASTEXITCODE) { throw "Download failed for $Model/$Name. The partial file can be resumed." }
        Move-Item -LiteralPath $Partial -Destination $Output
    }
}

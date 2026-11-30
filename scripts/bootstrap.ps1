param([switch]$WithOcr, [switch]$ContainerAssets, [string]$PythonExecutable)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Setup = @{ SkipModels = $true; WithOcr = $WithOcr }
if ($PythonExecutable) { $Setup.PythonExecutable = $PythonExecutable }
& (Join-Path $PSScriptRoot 'setup-local.ps1') @Setup
& (Join-Path $PSScriptRoot 'setup-reranker.ps1')
& (Join-Path $PSScriptRoot 'setup-llama.ps1') -ModelOnly:$ContainerAssets
if ($ContainerAssets) {
    New-Item -ItemType Directory -Force '.local/compose-state' | Out-Null
}

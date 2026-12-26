# SPDX-License-Identifier: MPL-2.0
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot "python\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Bundled Python was not found: $python"
}

$env:PATH = (Join-Path $PSScriptRoot "bin") + ";" + $env:PATH
$env:PYTHONNOUSERSITE = "1"
$env:KERAS_HOME = Join-Path $PSScriptRoot "python\.keras"

& $python -m src.flatten_bilisegment_output @args
exit $LASTEXITCODE

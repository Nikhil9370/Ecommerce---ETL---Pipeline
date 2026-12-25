# Local Windows scheduling script (use with Windows Task Scheduler)
param(
    [ValidateSet("csv", "api")]
    [string]$Source = "csv"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Output "Running ETL pipeline (source=$Source) from $ProjectRoot"
python -m src.pipeline --source $Source
exit $LASTEXITCODE

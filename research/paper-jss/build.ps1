# Build the journal manuscript (MiKTeX).
#   .\build.ps1           main.pdf, the anonymised review copy
#   .\build.ps1 -Author   also author-copy.pdf, with the names, the repository and the DOIs
param([switch]$Author)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Checked([scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "failed with exit code ${LASTEXITCODE}: $Command" }
}

Invoke-Checked { python make_tables.py }
Invoke-Checked { python journal_assets.py }
$latex = "-interaction=nonstopmode", "-enable-installer", "-halt-on-error"
1..3 | ForEach-Object { Invoke-Checked { pdflatex @latex main.tex } }
Write-Host "Built main.pdf"
if ($Author) {
    1..3 | ForEach-Object { Invoke-Checked { pdflatex @latex -jobname=author-copy "\def\authorcopy{}\input{main.tex}" } }
    Write-Host "Built author-copy.pdf"
}

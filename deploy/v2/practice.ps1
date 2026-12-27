# Local practice only. Store the development environment outside Git.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Resolve-Path "$PSScriptRoot\..\..")
$Root = Join-Path $HOME '.trimlight-v2'
$Python = Join-Path $Root 'env\Scripts\python.exe'
$env:TRIMLIGHT_OFFLINE = '1'
if (!(Test-Path -LiteralPath $Python)) {
    py -3.14 -m venv "$Root\env"
    if ($LASTEXITCODE) { throw 'Install Python 3.14 and retry.' }
}
& $Python -m pip install -r requirements-companion.txt
if ($LASTEXITCODE) { throw 'Install failed.' }
if (!(Test-Path -LiteralPath "$Root\practice\household.sqlite") -or
    (Read-Host 'First administrator still needed? Type YES only for initial setup') -eq 'YES') {
    & $Python -B -m v2 admin
    if ($LASTEXITCODE) { throw 'Administrator setup stopped.' }
}
Write-Host 'Open http://127.0.0.1:8765 in this browser. Press Ctrl+C to stop.'
& $Python -B -m v2 serve

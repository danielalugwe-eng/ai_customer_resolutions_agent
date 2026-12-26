param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('backend', 'frontend')]
    [string]$Component
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path

if ($Component -eq 'backend') {
    $pythonPath = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
    $privateConfig = Join-Path $projectRoot '.local/m1-runtime.env'
    if (-not (Test-Path -LiteralPath $pythonPath)) {
        throw 'Install the locked backend dependencies first; see M1_README.md.'
    }
    if (-not (Test-Path -LiteralPath $privateConfig)) {
        throw 'Run scripts/m1/local_postgres.py setup first; no system database will be used.'
    }
    $env:M1_ENV_FILE = $privateConfig
    Push-Location (Join-Path $projectRoot 'backend')
    try {
        & $pythonPath -m uvicorn retail.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
        if ($LASTEXITCODE -ne 0) { throw "Backend exited with code $LASTEXITCODE." }
    }
    finally { Pop-Location }
}
else {
    Push-Location (Join-Path $projectRoot 'frontend')
    try {
        & npm.cmd run dev
        if ($LASTEXITCODE -ne 0) { throw "Frontend exited with code $LASTEXITCODE." }
    }
    finally { Pop-Location }
}

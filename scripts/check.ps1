# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.
$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$VenvRuff = Join-Path $RepoRoot ".venv\Scripts\ruff.exe"
$VenvMypy = Join-Path $RepoRoot ".venv\Scripts\mypy.exe"
$VenvPytest = Join-Path $RepoRoot ".venv\Scripts\pytest.exe"

if (-not (Test-Path $VenvPython)) {
    $VenvPython = "python"
    $VenvRuff = "ruff"
    $VenvMypy = "mypy"
    $VenvPytest = "pytest"
}

function Assert-ExitZero([string]$StepName) {
    if ($LASTEXITCODE -ne 0) {
        Write-Error "FAILED: $StepName (exit code $LASTEXITCODE)"
        exit $LASTEXITCODE
    }
}

Push-Location $RepoRoot
try {
    Write-Host "==> [1/6] Python Ruff lint..." -ForegroundColor Cyan
    & $VenvRuff check packages apps tests
    Assert-ExitZero "ruff check"

    Write-Host "==> [2/6] Python Mypy typecheck..." -ForegroundColor Cyan
    & $VenvMypy packages/loamgrid_core/src apps/api/src apps/worker/src
    Assert-ExitZero "mypy"

    Write-Host "==> [3/6] Python Unit Pytest..." -ForegroundColor Cyan
    & $VenvPytest tests/unit apps/api/tests apps/worker/tests -v
    Assert-ExitZero "pytest tests/unit apps/api/tests apps/worker/tests"

    Write-Host "==> [4/6] OpenAPI export & TypeScript codegen drift check..." -ForegroundColor Cyan
    $OpenApiPath = Join-Path $RepoRoot "packages\contracts\openapi.json"
    $GeneratedTsPath = Join-Path $RepoRoot "apps\web\src\lib\api\generated.ts"
    $BeforeOpenApi = if (Test-Path $OpenApiPath) { (Get-FileHash $OpenApiPath -Algorithm SHA256).Hash } else { "" }
    $BeforeGenTs = if (Test-Path $GeneratedTsPath) { (Get-FileHash $GeneratedTsPath -Algorithm SHA256).Hash } else { "" }

    & $VenvPython "apps/api/scripts/export_openapi.py"
    Assert-ExitZero "export_openapi.py"

    Push-Location (Join-Path $RepoRoot "apps/web")
    try {
        npm run generate:api
        Assert-ExitZero "npm run generate:api"
    }
    finally {
        Pop-Location
    }

    $AfterOpenApi = (Get-FileHash $OpenApiPath -Algorithm SHA256).Hash
    $AfterGenTs = (Get-FileHash $GeneratedTsPath -Algorithm SHA256).Hash
    if ($BeforeOpenApi -ne $AfterOpenApi -or $BeforeGenTs -ne $AfterGenTs) {
        Write-Error "FAILED: Contract drift detected in openapi.json or generated.ts. Commit updated artifacts."
        exit 1
    }

    Write-Host "==> [5/7] Web Unit Tests (Vitest)..." -ForegroundColor Cyan
    Push-Location (Join-Path $RepoRoot "apps/web")
    try {
        npm run test
        Assert-ExitZero "npm run test"

        Write-Host "==> [6/7] Web TypeScript & ESLint..." -ForegroundColor Cyan
        npm run typecheck
        Assert-ExitZero "npm run typecheck"
        npm run lint
        Assert-ExitZero "npm run lint"

        Write-Host "==> [7/7] Web Production Build..." -ForegroundColor Cyan
        npm run build
        Assert-ExitZero "npm run build"
    }
    finally {
        Pop-Location
    }

    Write-Host "ALL CHECKS PASSED." -ForegroundColor Green
}
finally {
    Pop-Location
}

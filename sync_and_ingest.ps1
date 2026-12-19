# Dong bo du lieu tau moi gio: git pull (neu thu muc la repo) roi nap vao database.
# Chay tay:  powershell -ExecutionPolicy Bypass -File .\sync_and_ingest.ps1
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

if (Test-Path ".git") {
    git pull --ff-only
} else {
    Write-Host "Chua phai git repo - bo qua git pull, chi nap data/inbox hien co."
}

python app.py ingest

# Cai dat token useapi.net vao bien moi truong USEAPI_TOKEN (chi chay mot lan).
# Lay token tai useapi.net sau khi dang ky subscription va them tai khoan Muse:
#   https://useapi.net/docs/start-here/setup-useapi
#   https://useapi.net/docs/start-here/setup-muse
# Chay: powershell -ExecutionPolicy Bypass -File .\setup_useapi.ps1
$secure = Read-Host "Dan API token useapi.net (dang user:...)" -AsSecureString
$token = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if (-not $token) { Write-Host "Token trong, khong luu gi ca."; exit 1 }
[Environment]::SetEnvironmentVariable("USEAPI_TOKEN", $token, "User")
$env:USEAPI_TOKEN = $token
Write-Host "Da luu USEAPI_TOKEN. Mo cua so terminal moi roi chay: python runner.py --once"

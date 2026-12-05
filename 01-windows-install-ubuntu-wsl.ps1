# Step 01: install Ubuntu 24.04 under WSL2. Run in PowerShell as Administrator.
# Skip this step if Ubuntu 24.04 is already installed on this computer.
$ErrorActionPreference = "Stop"

$installed = (wsl.exe --list --quiet 2>$null | Out-String) -replace "`0", ""
if ($installed -match "Ubuntu-24\.04") {
    Write-Host "Ubuntu 24.04 is already installed. Nothing to do."
    exit 0
}

Write-Host "Installing Ubuntu 24.04 under WSL2. Windows may ask you to restart."
wsl.exe --install -d Ubuntu-24.04
Write-Host ""
Write-Host "When it finishes, open 'Ubuntu 24.04' from the Start menu, create your Linux user,"
Write-Host "then run the ubuntu steps from this folder."

# Last step: show the headline and open the outputs folder in File Explorer.
$outputs = Join-Path $PSScriptRoot "outputs"
if (-not (Test-Path $outputs)) {
    Write-Host "No outputs folder yet. Run the ubuntu steps first."
    exit 1
}

$headline = Join-Path $outputs "headline.txt"
if (Test-Path $headline) {
    Write-Host "Headline for the repo's About box:"
    Get-Content $headline
}

Start-Process explorer.exe $outputs

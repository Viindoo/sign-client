# Make the runner look like a PC without Python, except the Python of the setup-python step (if any).
# Dot-source it at the start of a step: the PATH it sets lasts for that step only.
foreach ($key in 'HKLM:\SOFTWARE\Python', 'HKLM:\SOFTWARE\WOW6432Node\Python', 'HKCU:\SOFTWARE\Python') {
    if (Test-Path $key) { Remove-Item $key -Recurse -Force }
}
$keep = $env:pythonLocation
$env:PATH = (($env:PATH -split ';') | Where-Object {
    $_ -and ((-not (Test-Path (Join-Path $_ 'python.exe'))) -or ($keep -and $_.StartsWith($keep, [StringComparison]::OrdinalIgnoreCase)))
}) -join ';'
if (-not $keep) {
    if (Get-Command python -ErrorAction SilentlyContinue) { throw 'python is still on PATH' }
    py -3 -c 'pass' 2>$null
    if ($LASTEXITCODE -eq 0) { throw 'the py launcher still finds a Python' }
    Write-Host 'No Python on this machine.'
}
$global:LASTEXITCODE = 0

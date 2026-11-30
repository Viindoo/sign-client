# Viindoo Sign Client - Windows installer.
# Finds Python 3.10 - 3.14 or installs Python for the current user only (no administrator
# needed), builds the application environment and creates the shortcuts.
param([switch]$NoShortcuts)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# A parent PowerShell 7 hands over its module path, which Windows PowerShell cannot load.
$env:PSModulePath = "$env:ProgramFiles\WindowsPowerShell\Modules;$env:SystemRoot\System32\WindowsPowerShell\v1.0\Modules"

$AppPath = Split-Path -Parent $PSScriptRoot
$Bootstrap = Join-Path $AppPath 'app\bootstrap.py'
$NoPythonExitCode = 3  # the exit code of bootstrap.py when it finds no supported Python
$PythonVersion = '3.14.10'
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe"

try { Start-Transcript -Path (Join-Path $env:TEMP 'viindoo-sign-client-install.log') -Append | Out-Null } catch { }

function Find-Python {
    # Any working Python will do to run bootstrap.py, which then picks the best one for the application.
    $candidates = @()
    foreach ($name in 'py', 'python', 'python3') {
        $command = Get-Command $name -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike '*\WindowsApps\*' }
        if ($command) { $candidates += $command.Source }
    }
    $candidates += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | ForEach-Object { $_.FullName }
    foreach ($candidate in $candidates) {
        try {
            & $candidate -c 'import sys' 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        } catch { }
    }
    return $null
}

function Install-Python {
    $installer = Join-Path $env:TEMP "python-$PythonVersion-amd64.exe"
    Write-Host "Python is not installed. Downloading Python $PythonVersion from python.org..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $PythonUrl -OutFile $installer -UseBasicParsing

    $signature = Get-AuthenticodeSignature $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notlike '*Python Software Foundation*') {
        Remove-Item $installer -Force
        throw 'The downloaded Python installer is not signed by the Python Software Foundation.'
    }

    Write-Host 'Installing Python for the current user...'
    $process = Start-Process -FilePath $installer -Wait -PassThru -ArgumentList @(
        '/quiet', 'InstallAllUsers=0', 'PrependPath=0', 'Include_tcltk=1', 'Include_launcher=1',
        'Include_pip=1', 'Include_test=0', 'Include_doc=0')
    Remove-Item $installer -Force -ErrorAction SilentlyContinue
    if ($process.ExitCode -ne 0) { throw "The Python installer failed with exit code $($process.ExitCode)." }

    $python = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $python) { throw 'Python was installed but cannot be found.' }
    return $python.FullName
}

function Invoke-Bootstrap($python) {
    $ErrorActionPreference = 'Continue'  # pip warnings on stderr are not failures
    & $python $Bootstrap | Out-Host
    return $LASTEXITCODE
}

Write-Host '=== Viindoo Sign Client - Windows Installer ==='
Write-Host ''

$python = Find-Python
$exitCode = $NoPythonExitCode
if ($python) { $exitCode = Invoke-Bootstrap $python }
if ($exitCode -eq $NoPythonExitCode) {
    $python = Install-Python
    $exitCode = Invoke-Bootstrap $python
}
if ($exitCode -ne 0) {
    Write-Host 'Installation failed. See the messages above.' -ForegroundColor Red
    exit 1
}

if (-not $NoShortcuts) {
    & (Join-Path $PSScriptRoot 'create_shortcuts.ps1')
    if ($LASTEXITCODE -ne 0) { Write-Host 'The shortcuts could not be created, start the client with run_hidden.vbs.' -ForegroundColor Yellow }
}

Write-Host ''
Write-Host 'Viindoo Sign Client is installed.' -ForegroundColor Green

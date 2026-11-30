# Stops the running Viindoo Sign Client of the given application folder, so its files can be replaced or removed.
param([Parameter(Mandatory = $true)][string]$AppPath)

# The client runs as several Python processes, and only some of them show the folder in their command line:
# take those, then every process they started.
$all = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'")
$stop = @{}
foreach ($process in $all) {
    if ($process.CommandLine -and $process.CommandLine.IndexOf($AppPath, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
        $stop[$process.ProcessId] = $true
    }
}
do {
    $added = $false
    foreach ($process in $all) {
        if (-not $stop.ContainsKey($process.ProcessId) -and $stop.ContainsKey($process.ParentProcessId)) {
            $stop[$process.ProcessId] = $true
            $added = $true
        }
    }
} while ($added)
foreach ($id in $stop.Keys) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }

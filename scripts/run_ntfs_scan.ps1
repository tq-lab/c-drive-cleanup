# SPDX-License-Identifier: LicenseRef-MITNC-1.0
<#
.SYNOPSIS
Run the bundled read-only NTFS $MFT scanner (treemap-cli) as Administrator and export a CSV.

.DESCRIPTION
The adapter (treemap_scan.py) uses the treemap-cli Rust/Python extension to read
the NTFS Master File Table directly from a local volume. It does NOT walk directories
through the Win32 file API. Install the pinned requirement first with the same Python
interpreter: python -m pip install -r ..\requirements.txt

Raw volume access requires an Administrator token, so this launcher uses
Start-Process -Verb RunAs. The adapter also refuses to run if its token is not
elevated. There is intentionally no slow non-admin fallback.

The UAC prompt is shown by Windows. Tell the user to expect it and click Yes.
If UAC is declined, stop and report it.

.EXAMPLE
pwsh -NoProfile -File .\run_ntfs_scan.ps1 -Drive "C:" `
  -OutFile "D:\disk-cleanup\C_before.csv"

.EXAMPLE
# Use an explicit Python interpreter when python.exe is not on PATH:
pwsh -NoProfile -File .\run_ntfs_scan.ps1 -Drive "C:" `
  -OutFile "D:\disk-cleanup\C_before.csv" `
  -PythonPath "C:\Users\Alice\AppData\Local\Programs\Python\Python313\python.exe"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$OutFile,

    [Alias('Target')]
    [string]$Drive = 'C:',

    [string]$PythonPath = $env:NTFS_SCAN_PYTHON,

    [string]$SummaryFile,

    [string]$LogFile,

    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$scanner = Join-Path $PSScriptRoot 'treemap_scan.py'
if (-not (Test-Path -LiteralPath $scanner -PathType Leaf)) {
    throw "Scanner script is missing: $scanner"
}

function Resolve-Python {
    param([string]$Explicit)
    if ($Explicit) {
        if (Test-Path -LiteralPath $Explicit -PathType Leaf) {
            return (Resolve-Path -LiteralPath $Explicit).Path
        }
        $cmd = Get-Command $Explicit -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd -and $cmd.Source) { return $cmd.Source }
        throw "Python interpreter not found: $Explicit"
    }
    $cmd = Get-Command 'python.exe' -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -and $_.Source -notmatch '\\WindowsApps\\' } |
        Select-Object -First 1
    if ($cmd -and $cmd.Source) { return $cmd.Source }
    throw 'No Python 3.10+ interpreter found on PATH. Pass -PythonPath (or set NTFS_SCAN_PYTHON) to the interpreter to use.'
}

function Quote-Arg {
    param([string]$Value)
    if ($Value -match '[\s"]') {
        return '"' + ($Value -replace '"', '\"') + '"'
    }
    return $Value
}

$py = Resolve-Python -Explicit $PythonPath
$outFull = [System.IO.Path]::GetFullPath($OutFile)
$summaryFull = if ($SummaryFile) { [System.IO.Path]::GetFullPath($SummaryFile) } else { [System.IO.Path]::ChangeExtension($outFull, '.summary.json') }
$logFull = if ($LogFile) { [System.IO.Path]::GetFullPath($LogFile) } else { [System.IO.Path]::ChangeExtension($outFull, '.log') }

foreach ($path in @($outFull, $summaryFull, $logFull)) {
    if (Test-Path -LiteralPath $path) {
        throw "Output already exists: $path. Choose a new file name instead of overwriting an earlier scan."
    }
    $parent = Split-Path -Parent $path
    if (-not $parent) { throw "Output path has no parent directory: $path" }
}

$pythonArgs = @($scanner, '--drive', $Drive, '--csv', $outFull, '--summary', $summaryFull, '--log', $logFull)
$argLine = ($pythonArgs | ForEach-Object { Quote-Arg ([string]$_) }) -join ' '

if ($DryRun) {
    Write-Output ("WOULD RUN AS ADMIN: `"{0}`" {1}" -f $py, $argLine)
    Write-Output 'No scan was started. UAC is requested only when -DryRun is not supplied.'
    exit 0
}

foreach ($path in @($outFull, $summaryFull, $logFull)) {
    $parent = Split-Path -Parent $path
    if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
}

& $py -c "import treemap_cli"
if ($LASTEXITCODE -ne 0) {
    $requirements = Join-Path (Split-Path -Parent $PSScriptRoot) 'requirements.txt'
    throw "treemap-cli is not installed for this Python interpreter: $py. Run: & '$py' -m pip install -r '$requirements'"
}

Write-Host 'The treemap-cli NTFS $MFT scanner runs as Administrator and only reads the volume. A Windows UAC prompt will appear; click Yes.'
$sw = [System.Diagnostics.Stopwatch]::StartNew()
try {
    $proc = Start-Process -FilePath $py -ArgumentList $argLine -Verb RunAs -PassThru -Wait -ErrorAction Stop
} catch {
    throw "Elevated NTFS scan launch failed (UAC declined or unavailable): $($_.Exception.Message) Non-admin fallback was intentionally not attempted."
}
$sw.Stop()
if ($proc.ExitCode -ne 0) {
    $tail = ''
    if (Test-Path -LiteralPath $logFull) {
        $tail = (Get-Content -LiteralPath $logFull -Tail 12 -ErrorAction SilentlyContinue | Out-String).Trim()
    }
    if ($tail) { Write-Host $tail }
    throw "NTFS scanner exited with code $($proc.ExitCode). Treat the scan as incomplete. Log: $logFull"
}
if (-not (Test-Path -LiteralPath $outFull -PathType Leaf) -or (Get-Item -LiteralPath $outFull).Length -lt 100) {
    throw "NTFS scanner exited but no usable CSV exists at $outFull. Treat the scan as incomplete."
}
if (-not (Test-Path -LiteralPath $summaryFull -PathType Leaf)) {
    throw "NTFS scanner exited but the summary file is missing: $summaryFull"
}
$summary = Get-Content -LiteralPath $summaryFull -Raw -Encoding utf8 | ConvertFrom-Json

[pscustomobject]@{
    Scan = $summary.drive
    Elevated = $true
    ExitCode = $proc.ExitCode
    Seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1)
    Library = "$($summary.library.name) $($summary.library.version)"
    ScanMethod = $summary.stats.method
    ScanErrors = $summary.stats.scan_errors
    Files = $summary.stats.root_tree_files
    Folders = $summary.stats.root_tree_folders
    LogicalBytes = $summary.stats.root_tree_file_bytes
    AllocatedBytes = $summary.stats.root_tree_allocated_bytes
    Csv = $outFull
    Summary = $summaryFull
    Log = $logFull
} | Format-List

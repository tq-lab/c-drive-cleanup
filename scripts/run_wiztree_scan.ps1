# SPDX-License-Identifier: LicenseRef-MITNC-1.0
<#
.SYNOPSIS
Run a WizTree file-tree scan with Administrator rights and export its CSV report.

.DESCRIPTION
WizTree's fast NTFS scan reads the MFT and requires elevation. Every invocation
here uses both Start-Process -Verb RunAs and WizTree's /admin=1 switch. There is
intentionally no non-elevated fallback: a directory-walk scan can be many times
slower and must not be presented as equivalent.

The UAC prompt is shown by Windows. Tell the user to expect it and click Yes.
If UAC is declined, stop and report it.

.EXAMPLE
pwsh -NoProfile -File .\run_wiztree_scan.ps1 `
  -Target "C:" -OutFile "D:\disk-cleanup\C_before.csv" `
  -WizTreePath "D:\Tools\WizTree\WizTree64.exe"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Target,

    [Parameter(Mandatory = $true)]
    [string]$OutFile,

    [string]$WizTreePath = $env:WIZTREE_EXE,

    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Find-WizTree {
    param([string]$Explicit)
    if ($Explicit) {
        if (Test-Path -LiteralPath $Explicit -PathType Leaf) {
            return (Resolve-Path -LiteralPath $Explicit).Path
        }
        throw "WizTree64.exe was not found at the supplied path: $Explicit"
    }
    $cmd = Get-Command 'WizTree64.exe' -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source -PathType Leaf)) {
        return $cmd.Source
    }
    $candidates = @()
    foreach ($programRoot in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($programRoot) {
            $candidates += (Join-Path $programRoot 'WizTree\WizTree64.exe')
        }
    }
    if ($env:LOCALAPPDATA) {
        $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\WizTree\WizTree64.exe')
        $candidates += (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\WizTree64.exe')
    }
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) { return $c }
    }
    throw 'WizTree64.exe was not found. Pass -WizTreePath (or set WIZTREE_EXE) to the portable/installed 64-bit executable. Do not silently download a replacement.'
}

$wiz = Find-WizTree -Explicit $WizTreePath
$outFull = [System.IO.Path]::GetFullPath($OutFile)
$outDir = Split-Path -Parent $outFull
if (-not $outDir) { throw 'OutFile must be an absolute or resolvable file path.' }
if (Test-Path -LiteralPath $outFull) {
    throw "Output already exists: $outFull. Choose a new file name instead of overwriting a scan."
}
if (-not (Test-Path -LiteralPath $outDir)) {
    if ($DryRun) {
        Write-Host "DRY RUN: would create output directory: $outDir"
    } else {
        New-Item -ItemType Directory -Path $outDir -Force | Out-Null
    }
}

# WizTree's own syntax expects quotes around a packed /export="path" argument.
$arguments = @(
    "`"$Target`"",
    "/export=`"$outFull`"",
    '/admin=1',
    '/exportfolders=1',
    '/exportfiles=1',
    '/sortby=2'
)

if ($DryRun) {
    Write-Output ("WOULD RUN AS ADMIN: `"{0}`" {1}" -f $wiz, ($arguments -join ' '))
    Write-Output 'No scan was started. UAC is requested only when -DryRun is not supplied.'
    exit 0
}

Write-Host 'WizTree will scan as Administrator. A Windows UAC prompt will appear; click Yes to allow the read-only scan.'
$sw = [System.Diagnostics.Stopwatch]::StartNew()
try {
    $proc = Start-Process -FilePath $wiz -ArgumentList $arguments -Verb RunAs -PassThru -Wait -ErrorAction Stop
} catch {
    throw "Elevated WizTree launch failed (UAC declined or unavailable): $($_.Exception.Message) Non-admin fallback was intentionally not attempted."
}
$sw.Stop()
if ($proc.ExitCode -ne 0) {
    throw "WizTree exited with code $($proc.ExitCode). Treat the report as incomplete; do not silently rescan without Administrator rights."
}
if (-not (Test-Path -LiteralPath $outFull -PathType Leaf)) {
    throw "WizTree exited but no CSV was produced at $outFull. Do not fall back to a non-admin scan without telling the user."
}
$file = Get-Item -LiteralPath $outFull
if ($file.Length -lt 100) {
    throw "WizTree CSV is unexpectedly small ($($file.Length) bytes). Treat the scan as incomplete."
}

[pscustomobject]@{
    Scan = $Target
    Elevated = $true
    AdminFlag = '/admin=1'
    ExitCode = $proc.ExitCode
    Seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1)
    Bytes = $file.Length
    Csv = $outFull
} | Format-List

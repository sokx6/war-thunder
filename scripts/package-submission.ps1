param(
    [string]$SourceDir = 'src',
    [string]$Date = (Get-Date -Format 'yyyyMMdd'),
    [string]$Version = 'v1',
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$sourceDir = Join-Path $repoRoot $SourceDir
$distDir = Join-Path $repoRoot 'dist'
$outputPath = Join-Path $distDir "submission_${Date}_${Version}.zip"

if ($Date -notmatch '^\d{8}$') {
    throw 'Date must use YYYYMMDD format.'
}
if ($Version -notmatch '^[A-Za-z0-9._-]+$') {
    throw 'Version may contain only letters, numbers, dots, underscores, and hyphens.'
}

if (-not (Test-Path -LiteralPath $sourceDir -PathType Container)) {
    throw "Source directory not found: $sourceDir"
}

$manifestPath = Join-Path $sourceDir 'submission.json'
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
    throw "Missing submission manifest: $manifestPath"
}

$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$requiredFiles = @($manifest.entrypoint) + @($manifest.sources)
foreach ($relativePath in $requiredFiles) {
    if ([string]::IsNullOrWhiteSpace($relativePath)) {
        throw 'submission.json contains an empty entrypoint or source path.'
    }
    $fullPath = Join-Path $sourceDir $relativePath
    if (-not (Test-Path -LiteralPath $fullPath -PathType Leaf)) {
        throw "A file declared in submission.json is missing: $relativePath"
    }
}

$files = @(Get-ChildItem -LiteralPath $sourceDir -File -Recurse)
$directories = @(Get-ChildItem -LiteralPath $sourceDir -Directory -Recurse)
$entryCount = $files.Count + $directories.Count
$expandedBytes = ($files | Measure-Object -Property Length -Sum).Sum
if ($null -eq $expandedBytes) { $expandedBytes = 0 }

if ($entryCount -gt 128) {
    throw "Submission has $entryCount files/directories; the limit is 128."
}
if ($expandedBytes -gt 32MB) {
    throw "Expanded submission is $expandedBytes bytes; the limit is 32 MiB."
}

if (-not (Test-Path -LiteralPath $distDir -PathType Container)) {
    New-Item -ItemType Directory -Path $distDir | Out-Null
}
if ((Test-Path -LiteralPath $outputPath) -and -not $Force) {
    throw "Output already exists: $outputPath. Choose another version or use -Force to replace it."
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$tempPath = Join-Path $distDir ('.submission-' + [guid]::NewGuid().ToString('N') + '.zip')
try {
    # Archive src contents directly so submission.json and its declared paths are at ZIP root.
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $sourceDir,
        $tempPath,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $false
    )

    $zip = [System.IO.Compression.ZipFile]::OpenRead($tempPath)
    try {
        $entryNames = @($zip.Entries | ForEach-Object { $_.FullName })
        foreach ($relativePath in @('submission.json') + $requiredFiles) {
            $zipPath = $relativePath.Replace('\', '/')
            if ($entryNames -notcontains $zipPath) {
                throw "Packaged ZIP is missing declared file: $zipPath"
            }
        }
    }
    finally {
        $zip.Dispose()
    }

    $zipBytes = (Get-Item -LiteralPath $tempPath).Length
    if ($zipBytes -ge 10000000) {
        throw "ZIP is $zipBytes bytes; it must be smaller than 10,000,000 bytes."
    }

    if (Test-Path -LiteralPath $outputPath) {
        Remove-Item -LiteralPath $outputPath
    }
    Move-Item -LiteralPath $tempPath -Destination $outputPath
    Write-Host "Submission package created: $outputPath"
    Write-Host "ZIP size: $zipBytes bytes; expanded source: $expandedBytes bytes; entries: $entryCount"
}
finally {
    if (Test-Path -LiteralPath $tempPath) {
        Remove-Item -LiteralPath $tempPath
    }
}

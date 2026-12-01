param(
    [int]$Maps = 10,
    [int]$Seed = 1729,
    [double]$AimCancel = 1.2,
    [string]$Opponent = 'baseline'
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$sourceDir = Join-Path $repoRoot 'src'
$evalDir = Join-Path $repoRoot 'dist\local-eval'
$wheel = Join-Path $repoRoot 'docs\seedcup-0.4.5-py3-none-any.whl'
$bridge = Join-Path $PSScriptRoot 'native_bot.py'
$submission = Get-Content -LiteralPath (Join-Path $sourceDir 'submission.json') -Raw -Encoding UTF8 | ConvertFrom-Json

if ($Maps -lt 1) { throw 'Maps must be at least 1.' }
if ($AimCancel -le 0) { throw 'AimCancel must be positive.' }
if (-not (Get-Command g++ -ErrorAction SilentlyContinue)) { throw 'g++ was not found on PATH.' }
if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'python was not found on PATH.' }

New-Item -ItemType Directory -Path $evalDir -Force | Out-Null
$sdkDir = Join-Path $evalDir 'sdk'
if (-not (Test-Path -LiteralPath (Join-Path $sdkDir 'seedcup') -PathType Container)) {
    Write-Host 'Installing the bundled SDK locally without optional network dependencies...'
    & python -m pip install --disable-pip-version-check --no-cache-dir --no-deps --target $sdkDir $wheel
    if ($LASTEXITCODE -ne 0) { throw "Bundled SDK setup failed with exit code $LASTEXITCODE." }
}

$compileSources = @((Join-Path $sourceDir $submission.entrypoint))
$compileSources += @($submission.sources | ForEach-Object { Join-Path $sourceDir $_ })
$commonArgs = @('-O2', '-std=c++17', "-I$sourceDir") + $compileSources
$baselineExe = Join-Path $evalDir 'baseline.exe'
$candidateExe = Join-Path $evalDir ("aim-cancel-{0}.exe" -f $AimCancel.ToString('0.0', [Globalization.CultureInfo]::InvariantCulture))

Write-Host 'Building the current strategy...'
$baselineArgs = $commonArgs + @('-o', $baselineExe)
& g++ @baselineArgs
if ($LASTEXITCODE -ne 0) { throw "Baseline build failed with exit code $LASTEXITCODE." }

Write-Host "Building AIM_CANCEL=$AimCancel..."
$candidateArgs = @(("-DAIM_CANCEL=$($AimCancel.ToString('0.0', [Globalization.CultureInfo]::InvariantCulture))")) + $commonArgs + @('-o', $candidateExe)
& g++ @candidateArgs
if ($LASTEXITCODE -ne 0) { throw "AIM_CANCEL build failed with exit code $LASTEXITCODE." }

$previousBinary = $env:SEEDCUP_NATIVE_BIN
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = if ($previousPythonPath) { "$sdkDir;$previousPythonPath" } else { $sdkDir }
    foreach ($variant in @(
        @{ Label = 'Current AIM_CANCEL=1.0'; Binary = $baselineExe },
        @{ Label = "AIM_CANCEL=$AimCancel"; Binary = $candidateExe }
    )) {
        Write-Host "`n=== $($variant.Label), opponent $Opponent, seed $Seed, $Maps maps (two sides each) ==="
        $env:SEEDCUP_NATIVE_BIN = $variant.Binary
        $botSpec = '{0}:NativeBot' -f $bridge
        & python -m seedcup.client.local $botSpec --opponent $Opponent --seed $Seed --maps $Maps -q
        if ($LASTEXITCODE -ne 0) { throw "$($variant.Label) local evaluation failed with exit code $LASTEXITCODE." }
    }
}
finally {
    $env:SEEDCUP_NATIVE_BIN = $previousBinary
    $env:PYTHONPATH = $previousPythonPath
}

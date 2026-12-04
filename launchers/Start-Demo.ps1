[CmdletBinding()]
param(
    [string]$OutputDirectory
)

$ErrorActionPreference = 'Stop'
$manifestPath = Join-Path $PSScriptRoot 'release-manifest.json'
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
    throw 'Use this launcher from an extracted demo release archive.'
}
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.schema_version -ne 'demo_release.v1' -or
    $manifest.demo_mode -notin @('optimizer', 'ledger', 'combined')) {
    throw 'The release manifest is not supported.'
}

$expectedDistributions = switch ($manifest.demo_mode) {
    'optimizer' { @('asterward-relay') }
    'ledger' { @('diffusionledger') }
    'combined' { @('asterward-relay', 'diffusionledger') }
}
$seen = @()
$wheels = @()
foreach ($record in $manifest.wheels) {
    if ($record.filename -notmatch '^[A-Za-z0-9_.-]+\.whl$' -or
        $record.sha256 -notmatch '^[a-f0-9]{64}$' -or
        $record.distribution -notin $expectedDistributions -or
        $record.distribution -in $seen) {
        throw 'The wheel manifest has invalid or repeated entries.'
    }
    $path = Join-Path $PSScriptRoot $record.filename
    $file = Get-Item -LiteralPath $path -ErrorAction Stop
    if (($file.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw 'Linked release artifacts are not supported.'
    }
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -ne $record.sha256 -or $file.Length -ne $record.size_bytes) {
        throw 'A wheel does not match the release integrity record.'
    }
    $seen += $record.distribution
    $wheels += $path
}
if ($seen.Count -ne $expectedDistributions.Count) {
    throw 'The release is missing a required distribution.'
}

$pythonCommand = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$pythonPrefix = @()
if (-not $pythonCommand) {
    $pythonCommand = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $pythonPrefix = @('-3')
}
if (-not $pythonCommand) {
    throw 'Python 3.11 or newer is required. The launcher does not download Python.'
}
& $pythonCommand.Source @pythonPrefix -I -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
if ($LASTEXITCODE -ne 0) {
    throw 'The selected Python must be version 3.11 or newer.'
}

# The environment is release specific. Never replace an unrelated environment.
$environment = Join-Path $PSScriptRoot '.demo-env'
$marker = Join-Path $environment 'release-binding.txt'
$releaseHash = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash
if (Test-Path -LiteralPath $environment) {
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or
        (Get-Content -LiteralPath $marker -Raw).Trim() -ne $releaseHash) {
        throw 'This folder contains a different demo environment. Extract into a fresh folder.'
    }
} else {
    Write-Host 'Preparing an isolated demo environment. No model or AI assistant is needed.'
    & $pythonCommand.Source @pythonPrefix -I -m venv $environment
    if ($LASTEXITCODE -ne 0) {
        throw 'The isolated environment could not be created.'
    }
    $python = Join-Path $environment 'Scripts\python.exe'
    & $python -I -m pip install --disable-pip-version-check --no-index --no-deps @wheels
    if ($LASTEXITCODE -ne 0) {
        throw 'Offline installation failed. No alternative package feed was attempted.'
    }
    [System.IO.File]::WriteAllText($marker, $releaseHash, [System.Text.Encoding]::ASCII)
}
$python = Join-Path $environment 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'The demo environment is incomplete.'
}
if (-not $OutputDirectory) {
    $suffix = [Guid]::NewGuid().ToString('N').Substring(0, 8)
    $OutputDirectory = Join-Path $PSScriptRoot ("demo-output-" + $suffix)
}
$OutputDirectory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
if (Test-Path -LiteralPath $OutputDirectory) {
    throw 'Choose a new output folder. Existing demo content is not overwritten.'
}
Write-Host 'All demonstration inputs are synthetic. No live model calls will run.'
switch ($manifest.demo_mode) {
    'optimizer' {
        & $python -I -m asterward_relay demo --output $OutputDirectory
        if ($LASTEXITCODE -ne 0) { throw 'The optimizer demonstration failed.' }
    }
    'ledger' {
        & $python -I -m diffusionledger_core demo --output $OutputDirectory
        if ($LASTEXITCODE -ne 0) { throw 'The evidence demonstration failed.' }
    }
    'combined' {
        $bundle = Join-Path $OutputDirectory 'handoff'
        $evidence = Join-Path $OutputDirectory 'evidence'
        & $python -I -m asterward_relay export-demo --output $bundle
        if ($LASTEXITCODE -ne 0) { throw 'The aggregate export failed.' }
        & $python -I -m diffusionledger_core analyse-handoff --bundle $bundle --output $evidence
        if ($LASTEXITCODE -ne 0) { throw 'The combined evidence run failed.' }
        & $python -I -m diffusionledger_core verify --pack (Join-Path $evidence 'evidence_pack.json')
        if ($LASTEXITCODE -ne 0) { throw 'The combined evidence did not verify.' }
    }
}
$output = [System.IO.Path]::GetFullPath($OutputDirectory)
Write-Host 'Demo complete. Open the output artifacts here:'
Write-Host ([System.Uri]::new($output).AbsoluteUri)
Write-Host 'Synthetic costs are not measured savings. Descriptive evidence is not causal impact.'

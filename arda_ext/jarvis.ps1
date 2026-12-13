# Run jarvis with API keys from cloud-keys.env loaded into this process only.
# Upstream CLI does not read that file itself. Values are never printed.
# Usage: .\arda_ext\jarvis.ps1 ask "hello"
$keys = if ($env:ARDA_KEYS_FILE) { $env:ARDA_KEYS_FILE } else { Join-Path $HOME '.openjarvis\cloud-keys.env' }
$loaded = @()
try {
    if (Test-Path $keys) {
        foreach ($line in Get-Content $keys -Encoding UTF8) {
            if ($line -match '^\s*([A-Z0-9_]+_API_KEY)\s*=\s*(.*?)\s*$') {
                $name = $Matches[1]
                $value = $Matches[2].Trim('"', "'")
                if ($value) {
                    $loaded += @{ Name = $name; Old = [Environment]::GetEnvironmentVariable($name) }
                    [Environment]::SetEnvironmentVariable($name, $value)
                }
            }
        }
    }
    $env:PYTHONUTF8 = '1'
    # The "arda" engine exists only through this launcher, so its settings live in
    # a separate file and plain `uv run jarvis` keeps a working local config.
    $oldConfig = $env:OPENJARVIS_CONFIG
    $ardaConfig = Join-Path $HOME '.openjarvis\config.arda.toml'
    if (-not $oldConfig -and (Test-Path $ardaConfig)) { $env:OPENJARVIS_CONFIG = $ardaConfig }
    try {
        uv run --no-sync --project (Split-Path $PSScriptRoot -Parent) python (Join-Path $PSScriptRoot 'run.py') @args
        $code = $LASTEXITCODE
    }
    finally { $env:OPENJARVIS_CONFIG = $oldConfig }
}
finally {
    foreach ($item in $loaded) { [Environment]::SetEnvironmentVariable($item.Name, $item.Old) }
}
exit $code

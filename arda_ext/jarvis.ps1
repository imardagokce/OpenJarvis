# Run jarvis with API keys from cloud-keys.env loaded into this process only.
# Upstream CLI does not read that file itself. Values are never printed.
# Usage: .\arda_ext\jarvis.ps1 gui          the Jarvis window (desktop shortcut)
#        .\arda_ext\jarvis.ps1              talk or type (also: chat, voice)
#        .\arda_ext\jarvis.ps1 ask "hello"  any other upstream command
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
        $root = Split-Path $PSScriptRoot -Parent
        # one assistant: talking and typing are the same session
        if ($args.Count -ge 1 -and $args[0] -eq 'gui') {
            $extra = Join-Path $PSScriptRoot 'requirements.txt'
            uv run --no-sync --project $root --with-requirements $extra python (Join-Path $PSScriptRoot 'gui.py')
        }
        elseif ($args.Count -eq 0 -or $args[0] -in 'voice', 'chat') {
            $extra = Join-Path $PSScriptRoot 'requirements.txt'
            uv run --no-sync --project $root --with-requirements $extra python (Join-Path $PSScriptRoot 'voice\listen.py') @($args | Select-Object -Skip 1)
        }
        else {
            uv run --no-sync --project $root python (Join-Path $PSScriptRoot 'run.py') @args
        }
        $code = $LASTEXITCODE
    }
    finally { $env:OPENJARVIS_CONFIG = $oldConfig }
}
finally {
    foreach ($item in $loaded) { [Environment]::SetEnvironmentVariable($item.Name, $item.Old) }
}
exit $code

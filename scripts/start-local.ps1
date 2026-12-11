$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $root
try {
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) {
            & $py.Source -3.13 --version *> $null
            if ($LASTEXITCODE -eq 0) { $python = $py; $pythonArgs = @('-3.13') }
        }
    }
    if (-not $python) {
        Write-Error 'Python 3.13+ não encontrado. Instale o Python e habilite-o no PATH.'
        exit 1
    }
    if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Write-Error 'Node.js 22.12+ e npm não encontrados. Instale-os e habilite-os no PATH.'
        exit 1
    }
    if (-not $pythonArgs) { $pythonArgs = @() }
    & $python.Source @pythonArgs manage.py setup
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python.Source @pythonArgs manage.py local
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}

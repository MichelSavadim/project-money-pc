param(
    [string]$Python = '',
    [string]$InnoCompiler = '',
    [string]$DistDirectory = 'dist\windows'
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $Python) {
        if (Test-Path -LiteralPath '.venv\Scripts\python.exe') {
            $Python = (Resolve-Path -LiteralPath '.venv\Scripts\python.exe').Path
        } else {
            $Python = (Get-Command python -ErrorAction Stop).Source
        }
    }
    if (-not $InnoCompiler) {
        $locations = @(
            '.venv\inno\compiler\ISCC.exe',
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        )
        $InnoCompiler = $locations | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if (-not $InnoCompiler) {
            $InnoCompiler = (Get-Command ISCC.exe -ErrorAction Stop).Source
        }
    }
    $version = (Get-Content -LiteralPath 'VERSION' -Raw).Trim()
    if ($version -notmatch '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$') {
        throw 'VERSION deve usar o formato MAJOR.MINOR.PATCH.'
    }
    $pythonLicense = & $Python -c "import sys, struct; from pathlib import Path; assert struct.calcsize('P') == 8, 'Use Python x64'; print(Path(sys.base_prefix) / 'LICENSE.txt')"
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $pythonLicense)) {
        throw 'Use uma instalação x64 do Python para Windows com o arquivo LICENSE.txt.'
    }
    $bootloaderLicense = & $Python -c "from pathlib import Path; from importlib.metadata import distribution; d=distribution('pyinstaller'); print(next(d.locate_file(p) for p in d.files if p.name == 'COPYING.txt' and 'dist-info' in str(p)))"
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $bootloaderLicense)) {
        throw 'Instale PyInstaller e verifique se o arquivo COPYING.txt da distribuição está disponível.'
    }

    $build = Join-Path $PSScriptRoot 'build\windows'
    $dist = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($DistDirectory)
    $licenses = Join-Path $build 'licenses'
    New-Item -ItemType Directory -Force -Path $build, $dist, $licenses | Out-Null
    Copy-Item -LiteralPath $pythonLicense -Destination (Join-Path $licenses 'Python-and-libraries.txt') -Force
    Copy-Item -LiteralPath $bootloaderLicense -Destination (Join-Path $licenses 'PyInstaller.txt') -Force
    & $Python -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --name ProjectMoney `
        --distpath (Join-Path $build 'bundle') --workpath (Join-Path $build 'work') --specpath $build `
        --add-data "$PSScriptRoot\VERSION;." --add-data "$PSScriptRoot\assets;assets" --add-data "$PSScriptRoot\LICENSE;." `
        --add-data "$licenses;licenses" app.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller retornou $LASTEXITCODE." }

    $bundle = Join-Path $build 'bundle\ProjectMoney'
    & $InnoCompiler /Q "/DAppVersion=$version" "/DBundleDir=$bundle" "/O$dist" 'packaging\ProjectMoney.iss'
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup retornou $LASTEXITCODE." }

    $installer = Join-Path $dist 'ProjectMoney-Setup-x64.exe'
    $hash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  ProjectMoney-Setup-x64.exe" | Set-Content -LiteralPath "$installer.sha256" -Encoding ASCII
    Get-Item -LiteralPath $installer, "$installer.sha256"
} finally {
    Pop-Location
}

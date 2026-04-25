$ErrorActionPreference = "Stop"

$AppName = "BAA-AM"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppScript = Join-Path $ScriptDir "aaclassic_login_switcher.py"
$IconPath = Join-Path $ScriptDir "assets\baa-am.ico"
$SheepImagePath = Join-Path $ScriptDir "assets\baa-am-sheep-transparent.png"
$VenvDir = Join-Path $ScriptDir ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"

function Find-Python {
    $directPaths = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "${env:ProgramFiles(x86)}\Python312\python.exe"
    )

    foreach ($path in $directPaths) {
        if ($path -and (Test-Path $path)) {
            try {
                & $path --version *> $null
                return @($path)
            } catch {
            }
        }
    }

    $candidates = @(
        "python",
        "py"
    )

    foreach ($candidate in $candidates) {
        $command = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($command) {
            try {
                if ($candidate -eq "py") {
                    & py -3 --version *> $null
                    return @("py", "-3")
                }
                & python --version *> $null
                return @("python")
            } catch {
            }
        }
    }

    return $null
}

$pythonCommand = @(Find-Python)
if (-not $pythonCommand) {
    Write-Host "Python was not found. Installing Python 3.12 with winget..."
    winget install --id Python.Python.3.12 --source winget --accept-package-agreements --accept-source-agreements
    $pythonCommand = @(Find-Python)
}

if (-not $pythonCommand) {
    throw "Python is still not available. Install Python 3.12, reopen PowerShell, then run build.ps1 again."
}

if (-not (Test-Path $VenvDir)) {
    if ($pythonCommand.Count -eq 2) {
        & $pythonCommand[0] $pythonCommand[1] -m venv $VenvDir
    } else {
        & $pythonCommand[0] -m venv $VenvDir
    }
}

& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r (Join-Path $ScriptDir "requirements-dev.txt")
& $PythonExe -m PyInstaller `
    --onefile `
    --windowed `
    --uac-admin `
    --name $AppName `
    --icon $IconPath `
    --add-data "$IconPath;assets" `
    --add-data "$SheepImagePath;assets" `
    --clean `
    $AppScript

Write-Host ""
Write-Host "Built: $(Join-Path $ScriptDir "dist\$AppName.exe")"

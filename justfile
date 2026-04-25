set shell := ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command"]

app := "BAA-AM.exe"
dist_exe := ".\\dist\\" + app
desktop_exe := "$env:USERPROFILE\\Desktop\\" + app

default:
    @just --list

# Build the standalone EXE into .\dist
build:
    @.\\build.ps1

# Capture the currently logged-in AAClassic launcher account into this folder's profiles
capture-current:
    @.\\.venv\\Scripts\\python.exe .\\aaclassic_login_switcher.py --capture-current

# Back up and clear the currently active launcher login
clear-current:
    @.\\.venv\\Scripts\\python.exe .\\aaclassic_login_switcher.py --clear-current --close-running

# List saved profiles in this folder
list-profiles:
    @.\\.venv\\Scripts\\python.exe .\\aaclassic_login_switcher.py --list-profiles

# Refresh the README screenshot in .\images
screenshot:
    @.\\scripts\\update_screenshot.ps1

# Show the persistent data directory used by BAA-AM
data-dir:
    @Write-Host "$env:APPDATA\\BAA-AM"

# Copy the built EXE to the current user's Desktop
deploy:
    @if (!(Test-Path "{{dist_exe}}")) { throw "Missing {{dist_exe}}. Run 'just build' first." }
    @taskkill /IM BAA-AM.exe /F /T 2>$null | Out-Null; exit 0
    @try { Copy-Item -Force "{{dist_exe}}" "{{desktop_exe}}" } catch { throw "Could not overwrite Desktop BAA-AM.exe. Close the running BAA-AM window, then run 'just deploy'." }
    @Write-Host "Deployed {{app}} to Desktop."

# Build, then copy the EXE to Desktop
desktop: build deploy

# Remove PyInstaller output folders
clean:
    @Remove-Item -Recurse -Force .\\build, .\\dist -ErrorAction SilentlyContinue
    @Remove-Item -Force .\\BAA-AM.spec -ErrorAction SilentlyContinue

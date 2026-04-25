# BAA-AM Agent Notes

BAA-AM is a small Windows-only Tkinter app for switching ArcheAge Classic launcher accounts. The app treats the launcher login file, `sfcl`, as the only active account state and swaps saved copies of that file in and out of the game install.

## Project Shape

- Main source file: `aaclassic_login_switcher.py`
- Build entry point: `build.ps1`
- Common commands: `justfile`
- App icon/assets: `assets/baa-am.ico` and `assets/baa-am-sheep-transparent.png`
- Built executable: `dist\BAA-AM.exe`
- Deployed executable: `C:\Users\James_2\Desktop\BAA-AM.exe`

Generated folders such as `build/`, `dist/`, `__pycache__/`, and PyInstaller `.spec` files are build artifacts unless a task explicitly says otherwise. Keep durable changes in the source, assets, scripts, or docs.

## Data Model

Persistent user data belongs in:

```text
%APPDATA%\BAA-AM
```

Expected structure:

```text
%APPDATA%\BAA-AM\config.json
%APPDATA%\BAA-AM\profiles\<account_name>\sfcl
%APPDATA%\BAA-AM\profiles\<account_name>\profile.json
%APPDATA%\BAA-AM\backups\sfcl-YYYYMMDD-HHMMSS
```

The repo-local `profiles/` folder is legacy/dev residue, not the active storage location for the one-file app. The desktop `config.json` is also legacy once AppData storage is in use.

## Safety Rules

- Only touch the launcher login file: `C:\Games\AAClassic\sfcl`.
- Do not modify `game_pak`, `bin32`, patches, shaders, Documents settings, or game content.
- Always preserve the current `sfcl` before clearing, switching, or launching through the app.
- Validate profile `sfcl` JSON before switching. A usable profile should include `token` and `user`.
- Keep timestamped backups in AppData so a bad switch can be recovered.
- If the launcher path is missing, let the user pick the folder instead of guessing aggressively.
- The app requests admin/UAC because closing `ArcheAge Classic Launcher.exe` or `archeage.exe` may require elevation.

## Current Behavior

- On launch, BAA-AM tries to silently capture the currently active login into AppData.
- `Switch Sheep & Launch` backs up/captures current login, closes running launcher/game if approved, swaps the selected profile into `sfcl`, then opens the official launcher.
- `Clear & Launch` backs up/captures current login, clears active credentials, then opens the official launcher.
- Manual capture is no longer a main UI button, but CLI/dev support remains available.
- Email display is best effort: show `name <email>` only when the launcher data or decoded token metadata actually contains an email. Some current tokens appear to contain username but not email.
- Account aliases live in each profile's `profile.json` as `alias` and display before the saved account name, e.g. `Main - jamesw1518`.
- `Sheep Settings` edits the alias or deletes the selected saved profile folder under AppData. Deleting a sheep must not touch the active launcher `sfcl` or backups.
- Update notices compare `APP_VERSION` against the latest GitHub Release tag. Bump `APP_VERSION` before tagging releases.

## UI Lessons

- Keep it Windows-native and simple: pure Tkinter, no webview, no extra runtime dependencies.
- The app is intentionally playful, but critical actions must stay obvious.
- Current visual language is cozy fantasy/pasture: parchment, pasture green, gold trim, sheep portrait, fence-like button details.
- Primary hierarchy matters:
  - Big: `Switch Sheep & Launch`
  - Big side action: `Clear & Launch`
  - Small utility: launcher folder settings gear
- Watch DPI and scaling. Use fixed minimum dimensions, wrapping status text, and smaller helper/subtitle fonts inside buttons.
- Bundle image assets through PyInstaller and load them through the app's resource path helper so the one-file EXE can find them after extraction.

## Build And Deploy Mentality

Prefer the shortest loop that proves the thing you changed:

```powershell
python -m py_compile .\aaclassic_login_switcher.py
python .\aaclassic_login_switcher.py --list-profiles
just build
just deploy
```

Use `just desktop` when you want the full build plus deploy flow.

If deploy fails because `C:\Users\James_2\Desktop\BAA-AM.exe` is locked, close the running BAA-AM window. If it was launched elevated, the normal taskkill path may not be able to stop it from a non-elevated shell; close it manually, then rerun `just deploy`.

For docs-only changes, a build is usually unnecessary. For Python, asset, PyInstaller, or UI changes, build the EXE before calling the task done.

## Test Checklist

- `python -m py_compile .\aaclassic_login_switcher.py`
- `python .\aaclassic_login_switcher.py --list-profiles`
- `just build`
- `just deploy` or `just desktop`
- Open the deployed desktop EXE on a machine without relying on repo files.
- Verify the app requests admin access.
- Verify the window fits without clipped text at normal Windows scaling.
- Verify the account dropdown shows saved profiles.
- Verify launch, switch, and clear flows silently back up current `sfcl`.
- Verify switching while launcher/game is running prompts before closing them.
- Verify missing/corrupt `sfcl` gives a friendly path forward.

## Implementation Preferences

- Keep edits scoped; this app is intentionally tiny.
- Use standard library APIs before adding dependencies.
- Use structured JSON parsing for `sfcl`, `profile.json`, and `config.json`.
- Do not store account passwords unless the product direction explicitly changes; the current preferred flow is official-launcher login capture.
- Preserve user data during migrations from old beside-EXE/Desktop storage to AppData.
- Avoid hand-editing generated build output. Change the source/build script and rebuild.

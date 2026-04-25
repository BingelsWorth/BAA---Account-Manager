# BAA-AM

Bingelsworth ArcheAge Account Manager is a small Windows app for switching ArcheAge Classic launcher accounts on a shared computer.

It does one simple thing: it backs up and swaps the official launcher's `sfcl` login-state file so the next launcher session openss with the selected saved account.

BAA-AM only touches:

```text
C:\Games\AAClassic\sfcl
```

It does not modify game files, patches, shaders, `game_pak`, `bin32`, or Documents settings.

> [!IMPORTANT]
> BAA-AM does not enable dual boxing or running multiple accounts at the same time. It is only an account switcher for people who share one computer.
>
> Using alternate accounts or dual-boxing may violate ArcheAge Classic's terms and conditions and could get your account banned. Use the official launcher and follow the game's rules.

## Screenshot

![BAA-AM main window](images/baa-am-screenshot.png)

## Download

Download `BAA-AM.exe` from the latest GitHub Release.

Windows will ask for administrator permission. BAA-AM requests this so it can close the ArcheAge Classic launcher or game before switching accounts when needed.

## How To Use

1. Open the official ArcheAge Classic launcher and log in normally.
2. Close the launcher, or leave it open and let BAA-AM close it when prompted.
3. Open `BAA-AM.exe`.
4. BAA-AM captures the current launcher login as a saved sheep.
5. Pick a sheep from the dropdown.
6. Click `Switch Sheep & Launch`.

Use `Sheep Settings` to rename or delete a saved sheep.

Use `Clear & Launch` to remove the active launcher login and open the official launcher at the sign-in screen.

## Where Data Lives

Saved accounts and backups are stored on your computer in:

```text
%APPDATA%\BAA-AM
```

BAA-AM keeps timestamped backups before switching or clearing the active login.

Do not share or commit real `sfcl` files, `profiles/`, `backups/`, `config.json`, or `sfcl-*` backups. They can contain account-specific launcher state.

## Updates

BAA-AM checks GitHub Releases when it opens. It only shows a notice when a newer version is available.

## For Developers

Build locally from PowerShell:

```powershell
.\build.ps1
```

Quick checks:

```powershell
python -m py_compile .\aaclassic_login_switcher.py
python .\aaclassic_login_switcher.py --list-profiles
```

Useful commands:

```powershell
just build
just screenshot
just clean
```

Before tagging a release, update `APP_VERSION` in `aaclassic_login_switcher.py` to match the tag without the leading `v`.

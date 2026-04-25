import json
import os
import shutil
import subprocess
import sys
import ctypes
import base64
import threading
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk


APP_NAME = "BAA-AM"
APP_VERSION = "1.0.0"
APP_FULL_NAME = "Bingelsworth ArcheAge Account Manager"
APP_USER_MODEL_ID = "BingelsWorth.BAA-AM"
LATEST_RELEASE_API = "https://api.github.com/repos/BingelsWorth/BAA---Account-Manager/releases/latest"
LATEST_RELEASE_URL = "https://github.com/BingelsWorth/BAA---Account-Manager/releases/latest"
DEFAULT_INSTALL_DIR = Path(r"C:\Games\AAClassic")
LAUNCHER_EXE = "ArcheAge Classic Launcher.exe"
STATE_FILE = "sfcl"
PROCESS_NAMES = (LAUNCHER_EXE, "archeage.exe")


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def app_data_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


def resource_path(relative_path: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return ROOT / relative_path


ROOT = app_root()
DATA_ROOT = app_data_root()
PROFILES_DIR = DATA_ROOT / "profiles"
BACKUPS_DIR = DATA_ROOT / "backups"
CONFIG_PATH = DATA_ROOT / "config.json"
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040


def is_admin() -> bool:
    if os.name != "nt":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def configure_windows_dpi() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def relaunch_as_admin() -> None:
    if os.name != "nt" or is_admin():
        return

    if getattr(sys, "frozen", False):
        executable = sys.executable
        parameters = subprocess.list2cmdline(sys.argv[1:])
    else:
        executable = sys.executable
        parameters = subprocess.list2cmdline([str(Path(__file__).resolve()), *sys.argv[1:]])

    result = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        executable,
        parameters,
        str(ROOT),
        1,
    )
    if result <= 32:
        raise SystemExit("Administrator access was not granted.")
    raise SystemExit(0)


def safe_profile_dir(name: str) -> str:
    allowed = []
    for char in name.strip():
        if char.isalnum() or char in ("-", "_", "."):
            allowed.append(char)
        elif char.isspace():
            allowed.append("_")
    cleaned = "".join(allowed).strip("._-")
    return cleaned or "account"


def load_json(path: Path, default):
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def copy_file_if_missing(source: Path, destination: Path) -> None:
    if source.exists() and not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def migrate_legacy_data() -> None:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    legacy_roots = []
    for candidate in (ROOT, Path.cwd(), Path.home() / "Desktop"):
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved != DATA_ROOT.resolve() and resolved not in legacy_roots:
            legacy_roots.append(resolved)

    for legacy_root in legacy_roots:
        copy_file_if_missing(legacy_root / "config.json", CONFIG_PATH)

        legacy_profiles = legacy_root / "profiles"
        if legacy_profiles.exists():
            for profile_dir in legacy_profiles.iterdir():
                if not profile_dir.is_dir() or not (profile_dir / STATE_FILE).exists():
                    continue
                destination = PROFILES_DIR / profile_dir.name
                if destination.exists():
                    continue
                shutil.copytree(profile_dir, destination)

        legacy_backups = legacy_root / "backups"
        if legacy_backups.exists():
            for backup in legacy_backups.iterdir():
                if backup.is_file():
                    copy_file_if_missing(backup, BACKUPS_DIR / backup.name)


def read_sfcl(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not data.get("token") or not data.get("user"):
        raise ValueError("sfcl must contain token and user fields")
    return data


def token_claims(token: str) -> dict:
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    payload = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
        claims = json.loads(decoded.decode("utf-8"))
    except (ValueError, OSError, UnicodeDecodeError):
        return {}
    return claims if isinstance(claims, dict) else {}


def account_email(sfcl_data: dict, claims: dict | None = None) -> str:
    claims = claims or token_claims(str(sfcl_data.get("token", "")))
    for source in (sfcl_data, claims):
        for key in ("email", "mail", "email_address", "emailAddress"):
            value = source.get(key)
            if isinstance(value, str) and "@" in value:
                return value
    return ""


def account_label(name: str, email: str = "", alias: str = "") -> str:
    base = f"{name} <{email}>" if email else name
    return f"{alias} - {base}" if alias else base


def normalized_version(version: str) -> str:
    return version.strip().lstrip("vV")


def latest_release_info() -> dict:
    request = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Latest release response was not an object")
    tag_name = str(data.get("tag_name") or "").strip()
    if not tag_name:
        raise ValueError("Latest release did not include a tag")
    return {
        "tag_name": tag_name,
        "version": normalized_version(tag_name),
        "url": str(data.get("html_url") or LATEST_RELEASE_URL),
    }


def run_hidden(args):
    startupinfo = None
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        startupinfo=startupinfo,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


def running_processes() -> list[str]:
    result = run_hidden(["tasklist", "/FO", "CSV", "/NH"])
    if result.returncode != 0:
        return []
    found = []
    lowered = {name.lower(): name for name in PROCESS_NAMES}
    for line in result.stdout.splitlines():
        parts = line.strip().split('","')
        if not parts:
            continue
        exe = parts[0].strip('"').lower()
        if exe in lowered:
            found.append(lowered[exe])
    return sorted(set(found))


def close_processes(names: list[str]) -> tuple[bool, str]:
    errors = []
    for name in names:
        result = run_hidden(["taskkill", "/IM", name, "/F", "/T"])
        if result.returncode != 0 and "not found" not in (result.stderr + result.stdout).lower():
            errors.append(f"{name}: {(result.stderr or result.stdout).strip()}")
    return (not errors, "\n".join(errors))


def profile_records(root: Path = DATA_ROOT) -> list[dict]:
    profiles_dir = root / "profiles"
    records = []
    for profile_json in profiles_dir.glob("*/profile.json"):
        data = load_json(profile_json, {})
        name = data.get("name") or profile_json.parent.name
        sfcl_path = profile_json.parent / STATE_FILE
        if sfcl_path.exists():
            records.append({"name": name, "path": profile_json.parent, "data": data})
    return sorted(records, key=lambda item: item["name"].casefold())


def capture_current_login_to_profile(install_dir: Path, name: str | None = None, root: Path = DATA_ROOT) -> str:
    active_sfcl = install_dir / STATE_FILE
    data = read_sfcl(active_sfcl)
    claims = token_claims(str(data.get("token", "")))
    email = account_email(data, claims)
    display_name = name or str(data["user"])
    profile_dir = root / "profiles" / safe_profile_dir(display_name)
    existing_alias = ""
    suffix = 2
    original_dir = profile_dir
    while profile_dir.exists() and (profile_dir / "profile.json").exists():
        existing = load_json(profile_dir / "profile.json", {})
        if existing.get("name") == display_name:
            existing_alias = str(existing.get("alias") or "")
            break
        profile_dir = Path(f"{original_dir}_{suffix}")
        suffix += 1

    profile_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(active_sfcl, profile_dir / STATE_FILE)
    save_json(
        profile_dir / "profile.json",
        {
            "name": display_name,
            "alias": existing_alias,
            "user": data["user"],
            "email": email,
            "captured_at": datetime.now().isoformat(timespec="seconds"),
            "source": str(active_sfcl),
        },
    )
    return display_name


def backup_sfcl(active_sfcl: Path, backups_dir: Path = BACKUPS_DIR) -> Path | None:
    if not active_sfcl.exists():
        return None
    backups_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = backups_dir / f"sfcl-{timestamp}"
    shutil.copy2(active_sfcl, backup_path)
    return backup_path


def clear_current_login(install_dir: Path, backups_dir: Path = BACKUPS_DIR) -> Path | None:
    active_sfcl = install_dir / STATE_FILE
    backup_path = backup_sfcl(active_sfcl, backups_dir)
    if active_sfcl.exists():
        active_sfcl.unlink()
    return backup_path


class RoundedPanel(tk.Canvas):
    def __init__(
        self,
        parent,
        fill: str,
        border: str,
        outer_bg: str,
        radius: int = 18,
        border_width: int = 2,
        padding: int = 10,
        **kwargs,
    ):
        self.fixed_height = "height" in kwargs
        super().__init__(parent, bg=outer_bg, highlightthickness=0, **kwargs)
        self.fill = fill
        self.border = border
        self.radius = radius
        self.border_width = border_width
        self.padding = padding
        self.inner = tk.Frame(self, bg=fill)
        self.inner_window = self.create_window(
            padding,
            padding,
            anchor="nw",
            window=self.inner,
        )
        self.bind("<Configure>", self._draw)
        self.inner.bind("<Configure>", self._sync_requested_size)

    def _rounded_rectangle(self, x1, y1, x2, y2, radius, fill, outline, width, tags):
        radius = max(2, min(radius, int((x2 - x1) / 2), int((y2 - y1) / 2)))
        diameter = radius * 2
        self.create_rectangle(x1 + radius, y1, x2 - radius, y2, fill=fill, outline="", tags=tags)
        self.create_rectangle(x1, y1 + radius, x2, y2 - radius, fill=fill, outline="", tags=tags)
        self.create_arc(x1, y1, x1 + diameter, y1 + diameter, start=90, extent=90, fill=fill, outline="", tags=tags)
        self.create_arc(x2 - diameter, y1, x2, y1 + diameter, start=0, extent=90, fill=fill, outline="", tags=tags)
        self.create_arc(x2 - diameter, y2 - diameter, x2, y2, start=270, extent=90, fill=fill, outline="", tags=tags)
        self.create_arc(x1, y2 - diameter, x1 + diameter, y2, start=180, extent=90, fill=fill, outline="", tags=tags)
        self.create_line(x1 + radius, y1, x2 - radius, y1, fill=outline, width=width, tags=tags)
        self.create_line(x2, y1 + radius, x2, y2 - radius, fill=outline, width=width, tags=tags)
        self.create_line(x1 + radius, y2, x2 - radius, y2, fill=outline, width=width, tags=tags)
        self.create_line(x1, y1 + radius, x1, y2 - radius, fill=outline, width=width, tags=tags)
        self.create_arc(
            x1,
            y1,
            x1 + diameter,
            y1 + diameter,
            start=90,
            extent=90,
            style="arc",
            outline=outline,
            width=width,
            tags=tags,
        )
        self.create_arc(
            x2 - diameter,
            y1,
            x2,
            y1 + diameter,
            start=0,
            extent=90,
            style="arc",
            outline=outline,
            width=width,
            tags=tags,
        )
        self.create_arc(
            x2 - diameter,
            y2 - diameter,
            x2,
            y2,
            start=270,
            extent=90,
            style="arc",
            outline=outline,
            width=width,
            tags=tags,
        )
        self.create_arc(
            x1,
            y2 - diameter,
            x1 + diameter,
            y2,
            start=180,
            extent=90,
            style="arc",
            outline=outline,
            width=width,
            tags=tags,
        )

    def _draw(self, _event=None):
        width = max(self.winfo_width(), 1)
        height = max(self.winfo_height(), 1)
        self.delete("panel")
        inset = max(self.border_width, 1)
        self._rounded_rectangle(
            inset,
            inset,
            width - inset,
            height - inset,
            self.radius,
            self.fill,
            self.border,
            self.border_width,
            "panel",
        )
        self.tag_lower("panel")
        inner_size = max(width - self.padding * 2, 1), max(height - self.padding * 2, 1)
        self.coords(self.inner_window, self.padding, self.padding)
        self.itemconfigure(self.inner_window, width=inner_size[0], height=inner_size[1])

    def _sync_requested_size(self, _event=None):
        if not self.fixed_height:
            requested = self.inner.winfo_reqheight() + self.padding * 2 + self.border_width * 2
            self.configure(height=max(requested, 1))


class LoginSwitcher(tk.Tk):
    def __init__(self, screenshot_mode: bool = False):
        configure_windows_dpi()
        migrate_legacy_data()
        super().__init__()
        self.screenshot_mode = screenshot_mode
        self.title(f"{APP_NAME} Screenshot Capture" if screenshot_mode else f"{APP_NAME} - {APP_FULL_NAME}")
        self.overrideredirect(True)
        self.resizable(True, True)
        self.geometry("960x540" if screenshot_mode else "900x500")
        self.minsize(820, 455)
        self.configure(bg="#173f2a")
        self.apply_app_icon(self)

        self.config_data = load_json(CONFIG_PATH, {})
        self.install_dir = Path(self.config_data.get("install_dir", str(DEFAULT_INSTALL_DIR)))
        self.selected_profile = tk.StringVar()
        self.profile_display_map = {}
        self.sheep_image = None
        self.title_icon_image = None
        self._drag_start_x = 0
        self._drag_start_y = 0
        self._taskbar_style_refreshed = False
        self._window_icons = []
        self.status = tk.StringVar(
            value=f"Open the launcher and sign in; {APP_NAME} will remember that sheep."
        )

        self._build_ui()
        self.bind("<Map>", self._restore_custom_chrome)
        if self.screenshot_mode:
            self.after_idle(self._apply_screenshot_viewport)
        else:
            self.after_idle(self._fit_initial_height)
        self.after(20, self._apply_windows_app_style)
        if self.screenshot_mode:
            self.load_screenshot_demo_state()
        else:
            self.auto_capture_current_login()
            self.refresh_profiles()
            self.ensure_install_path(silent=True)
            if not self.config_data.get("disable_update_checks"):
                self.after(1500, self.check_for_updates_silently)

    @property
    def launcher_path(self) -> Path:
        return self.install_dir / LAUNCHER_EXE

    @property
    def active_sfcl_path(self) -> Path:
        return self.install_dir / STATE_FILE

    def apply_app_icon(self, window) -> None:
        icon_path = str(resource_path("assets/baa-am.ico"))
        try:
            window.iconbitmap(default=icon_path)
        except tk.TclError:
            try:
                window.iconbitmap(icon_path)
            except tk.TclError:
                pass
        try:
            window.wm_iconbitmap(icon_path)
        except tk.TclError:
            pass
        self.after(0, lambda target=window: self._apply_windows_icon(target, icon_path))

    def _apply_windows_icon(self, window, icon_path: str) -> None:
        if os.name != "nt":
            return
        try:
            window.update_idletasks()
            shell32 = ctypes.windll.shell32
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
            user32.LoadImageW.restype = ctypes.c_void_p
            user32.SendMessageW.restype = ctypes.c_void_p
            big_icon = user32.LoadImageW(None, icon_path, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
            small_icon = user32.LoadImageW(None, icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            default_icon = user32.LoadImageW(None, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            for icon in (big_icon, small_icon, default_icon):
                if icon:
                    self._window_icons.append(icon)
            if big_icon or default_icon:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big_icon or default_icon)
            if small_icon or default_icon:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small_icon or default_icon)
            shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except (AttributeError, OSError, tk.TclError):
            pass

    def _build_ui(self) -> None:
        parchment = "#efe3c7"
        parchment_shadow = "#d6bd8d"
        pasture = "#d8e7ba"
        pasture_dark = "#355e3b"
        evergreen = "#173f2a"
        gold = "#b9852f"
        wool = "#fff8e8"
        rail = "#8b5e34"
        barn_red = "#9f2f24"

        window = tk.Frame(self, bg=evergreen, highlightbackground=gold, highlightthickness=1)
        window.pack(fill="both", expand=True)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(1, weight=1)

        self._title_bar(window).grid(row=0, column=0, sticky="ew")

        body = tk.Frame(window, bg=evergreen, padx=18, pady=0)
        body.grid(row=1, column=0, sticky="nsew")
        self._resize_grip(window).place(relx=1.0, rely=1.0, anchor="se")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Pasture.TCombobox",
            fieldbackground=wool,
            background=wool,
            foreground=evergreen,
            arrowcolor=evergreen,
            bordercolor=gold,
            lightcolor=gold,
            darkcolor=gold,
            padding=(8, 7),
            font=("Segoe UI", 10),
        )

        shell = tk.Frame(body, bg=evergreen, highlightthickness=0)
        shell.pack(fill="both", expand=True, pady=(0, 18))
        shell.grid_columnconfigure(0, minsize=300, weight=0)
        shell.grid_columnconfigure(1, minsize=24, weight=0)
        shell.grid_columnconfigure(2, weight=1)
        shell.grid_rowconfigure(0, weight=1)

        pasture_panel = tk.Frame(shell, bg=evergreen)
        pasture_panel.grid(row=0, column=0, sticky="nsew")
        pasture_panel.grid_rowconfigure(3, weight=1)

        brand = tk.Frame(pasture_panel, bg=evergreen)
        brand.pack(fill="x", padx=18, pady=(18, 0))
        tk.Label(
            brand,
            text="BingelsWorth's",
            font=("Georgia", 13, "italic"),
            bg=evergreen,
            fg="#f8e7b0",
        ).pack(anchor="center")
        tk.Label(
            brand,
            text="Account Manager",
            font=("Georgia", 25, "bold"),
            bg=evergreen,
            fg="#fff8e8",
        ).pack(anchor="center")
        utility_row = tk.Frame(brand, bg=evergreen)
        utility_row.pack(anchor="center", pady=(8, 0))
        self._settings_button(utility_row, self.choose_install_path).pack(side="left", padx=(0, 6))
        self._updates_button(utility_row, self.check_for_updates_manually).pack(side="left", padx=(6, 0))

        portrait = tk.Frame(pasture_panel, bg=evergreen, padx=0, pady=0)
        portrait.pack(pady=(18, 12))
        try:
            self.sheep_image = tk.PhotoImage(file=str(resource_path("assets/baa-am-sheep-transparent.png"))).subsample(7, 7)
            tk.Label(portrait, image=self.sheep_image, bg=evergreen).pack()
        except tk.TclError:
            tk.Label(
                portrait,
                text="BAA",
                width=12,
                height=6,
                font=("Georgia", 20, "bold"),
                bg=evergreen,
                fg=wool,
            ).pack()

        tk.Label(
            pasture_panel,
            text="Saved logins are sheep.\nPick a sheep, then launch.",
            font=("Segoe UI", 9),
            bg=evergreen,
            fg="#d8e7ba",
            justify="center",
        ).pack(padx=18)

        pasture_art = tk.Canvas(pasture_panel, height=105, bg=evergreen, highlightthickness=0)
        pasture_art.pack(side="bottom", fill="x", padx=0, pady=(16, 0))
        pasture_art.create_oval(-55, 35, 335, 160, fill="#4f7d3a", outline="")
        pasture_art.create_oval(35, 50, 430, 165, fill="#6f914b", outline="")
        for x in range(18, 270, 45):
            pasture_art.create_rectangle(x, 42, x + 8, 100, fill=rail, outline="#68411f")
        pasture_art.create_rectangle(0, 58, 280, 65, fill="#a06d3b", outline="")
        pasture_art.create_rectangle(0, 78, 280, 85, fill="#a06d3b", outline="")

        self._vertical_fence(shell).grid(row=0, column=1, sticky="ns")

        content_panel = RoundedPanel(
            shell,
            fill=parchment,
            border=gold,
            outer_bg=evergreen,
            radius=22,
            border_width=2,
            padding=18,
        )
        content_panel.grid(row=0, column=2, sticky="nsew", padx=(0, 0), pady=(0, 0))
        content = content_panel.inner
        content.configure(padx=6, pady=0)
        content.grid_columnconfigure(0, weight=1)

        account_panel = RoundedPanel(
            content,
            fill=pasture,
            border=gold,
            outer_bg=parchment,
            radius=14,
            border_width=2,
            padding=14,
        )
        account_panel.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        account_card = account_panel.inner
        tk.Label(
            account_card,
            text="Choose Sheep",
            font=("Georgia", 12, "bold"),
            bg=pasture,
            fg=evergreen,
        ).pack(anchor="w")
        tk.Label(
            account_card,
            text="Each sheep is one saved AAClassic login.",
            font=("Segoe UI", 8),
            bg=pasture,
            fg=pasture_dark,
        ).pack(anchor="w", pady=(2, 0))
        chooser_row = tk.Frame(account_card, bg=pasture)
        chooser_row.pack(fill="x", pady=(8, 0))
        chooser_row.grid_columnconfigure(0, weight=1)
        self.profile_combo = ttk.Combobox(
            chooser_row,
            textvariable=self.selected_profile,
            state="readonly",
            width=50,
            font=("Segoe UI", 10),
            style="Pasture.TCombobox",
        )
        self.profile_combo.grid(row=0, column=0, sticky="ew")
        self._sheep_settings_button(chooser_row, self.open_sheep_settings).grid(row=0, column=1, sticky="e", padx=(8, 0))

        actions = tk.Frame(content, bg=parchment)
        actions.grid(row=1, column=0, sticky="ew")
        actions.grid_columnconfigure(0, weight=1)

        self._action_button(
            actions,
            "Switch Sheep & Launch",
            "Use the chosen account in the launcher.",
            "#4f7d3a",
            "#3e6630",
            self.switch_and_launch,
        ).grid(row=0, column=0, sticky="ew", pady=(0, 9))

        self._action_button(
            actions,
            "Clear & Launch",
            "Remove the active login before sign-in.",
            "#b85b4b",
            "#9f4437",
            self.clear_and_launch,
        ).grid(row=1, column=0, sticky="ew")

        status_outer = RoundedPanel(
            content,
            fill=wool,
            border=gold,
            outer_bg=parchment,
            radius=12,
            border_width=1,
            padding=12,
        )
        status_outer.grid(row=2, column=0, sticky="ew", pady=(16, 0))
        status_panel = status_outer.inner
        tk.Label(
            status_panel,
            textvariable=self.status,
            wraplength=420,
            justify="left",
            anchor="w",
            bg=wool,
            fg=evergreen,
            font=("Segoe UI", 9),
        ).pack(fill="x")

    def _title_bar(self, parent):
        bar = tk.Frame(parent, bg="#143a27", height=40, highlightbackground="#b9852f", highlightthickness=0)
        bar.grid_columnconfigure(1, weight=1)

        try:
            self.title_icon_image = tk.PhotoImage(file=str(resource_path("assets/baa-am-sheep-transparent.png"))).subsample(55, 55)
            tk.Label(bar, image=self.title_icon_image, bg="#143a27").grid(row=0, column=0, padx=(12, 8), pady=6)
        except tk.TclError:
            tk.Label(
                bar,
                text="BAA",
                bg="#143a27",
                fg="#f8e7b0",
                font=("Georgia", 9, "bold"),
            ).grid(row=0, column=0, padx=(12, 8), pady=6)

        title = tk.Label(
            bar,
            text=f"{APP_NAME}  -  BingelsWorth's Account Manager",
            bg="#143a27",
            fg="#fff8e8",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        title.grid(row=0, column=1, sticky="ew")

        minimize = self._window_button(bar, "_", self.minimize_window)
        minimize.grid(row=0, column=2, sticky="ns", padx=(4, 0))
        close = self._window_button(bar, "X", self.destroy, danger=True)
        close.grid(row=0, column=3, sticky="ns", padx=(0, 8))

        for widget in (bar, title):
            widget.bind("<ButtonPress-1>", self._start_window_drag)
            widget.bind("<B1-Motion>", self._drag_window)

        return bar

    def _window_button(self, parent, text, command, danger=False):
        normal_bg = "#143a27"
        hover_bg = "#9f2f24" if danger else "#27583d"
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=normal_bg,
            fg="#fff8e8",
            activebackground=hover_bg,
            activeforeground="#fff8e8",
            relief="flat",
            bd=0,
            width=4,
            height=1,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
        )

        def on_enter(_event):
            button.configure(bg=hover_bg)

        def on_leave(_event):
            button.configure(bg=normal_bg)

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        return button

    def _start_window_drag(self, event):
        self._drag_start_x = event.x
        self._drag_start_y = event.y

    def _drag_window(self, event):
        x = self.winfo_pointerx() - self._drag_start_x
        y = self.winfo_pointery() - self._drag_start_y
        self.geometry(f"+{x}+{y}")

    def minimize_window(self):
        self.overrideredirect(False)
        self.iconify()

    def _restore_custom_chrome(self, _event=None):
        if self.state() == "normal":
            self.overrideredirect(True)
            self.after(20, self._apply_windows_app_style)

    def _apply_windows_app_style(self):
        if os.name != "nt":
            return
        try:
            self.update_idletasks()
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style = (style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED)
            if not self._taskbar_style_refreshed and self.state() == "normal":
                self._taskbar_style_refreshed = True
                geometry = self.geometry()
                self.withdraw()
                self.after(10, lambda: self._restore_after_taskbar_refresh(geometry))
        except (AttributeError, OSError, tk.TclError):
            pass

    def _restore_after_taskbar_refresh(self, geometry: str) -> None:
        try:
            self.geometry(geometry)
            self.deiconify()
            self.lift()
            self.after(20, self._apply_windows_app_style)
        except tk.TclError:
            pass

    def _fit_initial_height(self):
        self.update_idletasks()
        width = max(self.winfo_width(), 900)
        requested_height = self.winfo_reqheight()
        screen_height = self.winfo_screenheight()
        min_width, min_height = self.minsize()
        preferred_height = 500
        height = max(min_height, min(requested_height + 2, preferred_height, screen_height - 80))
        self.geometry(f"{width}x{height}")

    def _apply_screenshot_viewport(self):
        self.update_idletasks()
        width = 960
        height = 540
        x = max((self.winfo_screenwidth() - width) // 2, 0)
        y = max((self.winfo_screenheight() - height) // 3, 0)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _resize_grip(self, parent):
        grip = tk.Canvas(
            parent,
            width=18,
            height=18,
            bg="#173f2a",
            highlightthickness=0,
            cursor="size_nw_se",
        )
        for offset in (4, 8, 12):
            grip.create_line(18 - offset, 17, 17, 18 - offset, fill="#d2a85a", width=1)

        state = {"x": 0, "y": 0, "width": 0, "height": 0}

        def start_resize(event):
            state["x"] = event.x_root
            state["y"] = event.y_root
            state["width"] = self.winfo_width()
            state["height"] = self.winfo_height()

        def resize(event):
            min_width, min_height = self.minsize()
            width = max(min_width, state["width"] + event.x_root - state["x"])
            height = max(min_height, state["height"] + event.y_root - state["y"])
            self.geometry(f"{width}x{height}")

        grip.bind("<ButtonPress-1>", start_resize)
        grip.bind("<B1-Motion>", resize)
        return grip

    def _vertical_fence(self, parent):
        fence = tk.Canvas(parent, width=24, bg="#173f2a", highlightthickness=0)

        def draw(_event=None):
            height = max(fence.winfo_height(), 1)
            fence.delete("all")
            post_color = "#8b5e34"
            post_shadow = "#68411f"
            rail_color = "#a06d3b"
            fence.create_rectangle(8, 0, 16, height, fill=post_color, outline=post_shadow)
            fence.create_rectangle(2, 0, 6, height, fill=post_color, outline=post_shadow)
            fence.create_rectangle(18, 0, 22, height, fill=post_color, outline=post_shadow)
            for y in range(28, height, 54):
                fence.create_rectangle(0, y, 24, y + 6, fill=rail_color, outline="")
            for y in range(0, height, 36):
                fence.create_line(8, y, 16, y + 14, fill="#d2a85a", width=1)

        fence.bind("<Configure>", draw)
        draw()
        return fence

    def _rounded_rectangle(self, canvas, x1, y1, x2, y2, radius, **kwargs):
        fill = kwargs.pop("fill", "")
        outline = kwargs.pop("outline", "")
        width = kwargs.pop("width", 1)
        radius = max(2, min(radius, int((x2 - x1) / 2), int((y2 - y1) / 2)))
        diameter = radius * 2
        items = [
            canvas.create_rectangle(x1 + radius, y1, x2 - radius, y2, fill=fill, outline="", **kwargs),
            canvas.create_rectangle(x1, y1 + radius, x2, y2 - radius, fill=fill, outline="", **kwargs),
            canvas.create_arc(x1, y1, x1 + diameter, y1 + diameter, start=90, extent=90, fill=fill, outline="", **kwargs),
            canvas.create_arc(x2 - diameter, y1, x2, y1 + diameter, start=0, extent=90, fill=fill, outline="", **kwargs),
            canvas.create_arc(x2 - diameter, y2 - diameter, x2, y2, start=270, extent=90, fill=fill, outline="", **kwargs),
            canvas.create_arc(x1, y2 - diameter, x1 + diameter, y2, start=180, extent=90, fill=fill, outline="", **kwargs),
        ]
        if outline:
            items.extend(
                [
                    canvas.create_line(x1 + radius, y1, x2 - radius, y1, fill=outline, width=width, **kwargs),
                    canvas.create_line(x2, y1 + radius, x2, y2 - radius, fill=outline, width=width, **kwargs),
                    canvas.create_line(x1 + radius, y2, x2 - radius, y2, fill=outline, width=width, **kwargs),
                    canvas.create_line(x1, y1 + radius, x1, y2 - radius, fill=outline, width=width, **kwargs),
                    canvas.create_arc(
                        x1,
                        y1,
                        x1 + diameter,
                        y1 + diameter,
                        start=90,
                        extent=90,
                        style="arc",
                        outline=outline,
                        width=width,
                        **kwargs,
                    ),
                    canvas.create_arc(
                        x2 - diameter,
                        y1,
                        x2,
                        y1 + diameter,
                        start=0,
                        extent=90,
                        style="arc",
                        outline=outline,
                        width=width,
                        **kwargs,
                    ),
                    canvas.create_arc(
                        x2 - diameter,
                        y2 - diameter,
                        x2,
                        y2,
                        start=270,
                        extent=90,
                        style="arc",
                        outline=outline,
                        width=width,
                        **kwargs,
                    ),
                    canvas.create_arc(
                        x1,
                        y2 - diameter,
                        x1 + diameter,
                        y2,
                        start=180,
                        extent=90,
                        style="arc",
                        outline=outline,
                        width=width,
                        **kwargs,
                    ),
                ]
            )
        return items

    def _action_button(self, parent, title, subtitle, bg, active_bg, command):
        canvas = tk.Canvas(
            parent,
            height=76,
            bg="#efe3c7",
            highlightthickness=0,
            cursor="hand2",
        )
        colors = {"fill": bg}

        def draw(_event=None):
            width = canvas.winfo_width()
            if width <= 1:
                width = canvas.winfo_reqwidth()
            width = max(width, 120)
            height = 76
            canvas.delete("all")
            canvas.create_rectangle(
                7,
                7,
                width - 7,
                height - 7,
                fill=colors["fill"],
                outline="",
            )
            self._rounded_rectangle(
                canvas,
                2,
                2,
                width - 2,
                height - 2,
                14,
                fill=colors["fill"],
                outline="#8b5e34",
                width=3,
            )
            self._rounded_rectangle(
                canvas,
                7,
                7,
                width - 7,
                height - 7,
                10,
                outline="#f4d38a",
                width=1,
            )
            for x in (13, width - 16):
                canvas.create_line(x, 12, x, height - 12, fill="#6b4422", width=3)
                canvas.create_line(x + 3, 12, x + 3, height - 12, fill="#d2a85a", width=1)
            canvas.create_line(18, 15, width - 18, 15, fill="#d2a85a", width=2)
            canvas.create_line(18, height - 13, width - 18, height - 13, fill="#d2a85a", width=2)
            for x in range(28, width - 18, 48):
                canvas.create_line(x, 11, x, 19, fill="#8b5e34", width=2)
                canvas.create_line(x, height - 17, x, height - 9, fill="#8b5e34", width=2)
            canvas.create_text(
                20,
                33,
                text=title,
                fill="white",
                font=("Georgia", 11, "bold"),
                anchor="w",
                width=max(80, width - 40),
            )
            canvas.create_text(
                20,
                54,
                text=subtitle,
                fill="#fff1c7",
                font=("Segoe UI", 6),
                anchor="w",
                width=max(120, width - 40),
            )

        def set_bg(color):
            colors["fill"] = color
            draw()

        canvas.bind("<Configure>", draw)
        canvas.bind("<Button-1>", lambda _event: command())
        canvas.bind("<Enter>", lambda _event: set_bg(active_bg))
        canvas.bind("<Leave>", lambda _event: set_bg(bg))
        draw()
        return canvas

    def _settings_button(self, parent, command):
        button = tk.Button(
            parent,
            text="⚙",
            command=command,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            activeforeground="#173f2a",
            relief="solid",
            bd=1,
            width=15,
            height=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            highlightthickness=1,
            highlightbackground="#b9852f",
        )
        button.configure(text="\u2699  Launcher Folder")

        def on_enter(_event):
            button.configure(bg="#f4e6c8")
            self.status.set("Settings: choose where the AAClassic launcher lives.")

        def on_leave(_event):
            button.configure(bg="#fff8e8")

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        return button

    def _updates_button(self, parent, command):
        button = tk.Button(
            parent,
            text="Updates",
            command=command,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            activeforeground="#173f2a",
            relief="solid",
            bd=1,
            width=10,
            height=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            highlightthickness=1,
            highlightbackground="#b9852f",
        )

        def on_enter(_event):
            button.configure(bg="#f4e6c8")
            self.status.set(f"Check whether {APP_NAME} {APP_VERSION} is current.")

        def on_leave(_event):
            button.configure(bg="#fff8e8")

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        return button

    def _sheep_settings_button(self, parent, command):
        button = tk.Button(
            parent,
            text="Sheep Settings",
            command=command,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            activeforeground="#173f2a",
            relief="solid",
            bd=1,
            width=14,
            height=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            highlightthickness=1,
            highlightbackground="#b9852f",
        )

        def on_enter(_event):
            button.configure(bg="#f4e6c8")
            self.status.set("Rename or remove the selected sheep.")

        def on_leave(_event):
            button.configure(bg="#fff8e8")

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        return button

    def check_for_updates_silently(self) -> None:
        self._start_update_check(show_current=False)

    def check_for_updates_manually(self) -> None:
        self.status.set("Checking GitHub releases for a newer BAA-AM...")
        self._start_update_check(show_current=True)

    def _start_update_check(self, show_current: bool) -> None:
        def worker():
            try:
                info = latest_release_info()
            except (OSError, ValueError, json.JSONDecodeError, urllib.error.URLError) as exc:
                self.after(0, lambda error=exc: self._handle_update_error(error, show_current))
                return
            self.after(0, lambda: self._handle_update_result(info, show_current))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_update_error(self, error: Exception, show_current: bool) -> None:
        if not self.winfo_exists():
            return
        if show_current:
            self.status.set("No update notice is available right now.")
            self.show_notice_dialog(
                "Update Check",
                "No update notice is available right now.",
                "BAA-AM could not reach the latest GitHub Release. Nothing was changed.",
            )

    def _handle_update_result(self, info: dict, show_current: bool) -> None:
        if not self.winfo_exists():
            return
        latest_version = normalized_version(str(info["version"]))
        current_version = normalized_version(APP_VERSION)
        if latest_version != current_version:
            self.show_update_dialog(str(info["tag_name"]), str(info["url"]))
            return
        if show_current:
            self.status.set(f"No update available. {APP_NAME} {APP_VERSION} is current.")
            self.show_notice_dialog(
                "Update Check",
                "BAA-AM is up to date.",
                f"You are running {APP_NAME} {APP_VERSION}.",
            )

    def show_update_dialog(self, latest_tag: str, release_url: str) -> None:
        dialog = tk.Toplevel(self)
        dialog.title(f"{APP_NAME} Update")
        self.apply_app_icon(dialog)
        dialog.configure(bg="#efe3c7")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()

        body = tk.Frame(dialog, bg="#efe3c7", padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text="A new BAA-AM release is available.",
            font=("Georgia", 13, "bold"),
            bg="#efe3c7",
            fg="#173f2a",
        ).pack(anchor="w")
        tk.Label(
            body,
            text=f"You are running {APP_VERSION}. The latest release is {latest_tag}.",
            font=("Segoe UI", 9),
            bg="#efe3c7",
            fg="#355e3b",
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        tk.Label(
            body,
            text=release_url,
            font=("Segoe UI", 8),
            bg="#efe3c7",
            fg="#355e3b",
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        buttons = tk.Frame(body, bg="#efe3c7")
        buttons.pack(fill="x", pady=(16, 0))

        def close_dialog():
            dialog.grab_release()
            dialog.destroy()

        def open_release():
            webbrowser.open(release_url)
            self.status.set(f"Opened {APP_NAME} {latest_tag} on GitHub.")
            close_dialog()

        def disable_updates():
            self.config_data["disable_update_checks"] = True
            save_json(CONFIG_PATH, self.config_data)
            self.status.set("Update notices are turned off.")
            close_dialog()

        tk.Button(
            buttons,
            text="Get It",
            command=open_release,
            bg="#4f7d3a",
            fg="white",
            activebackground="#3e6630",
            activeforeground="white",
            relief="flat",
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            buttons,
            text="Later",
            command=close_dialog,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            relief="solid",
            bd=1,
            padx=12,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            buttons,
            text="Don't Tell Me Again",
            command=disable_updates,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            relief="solid",
            bd=1,
            padx=12,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        dialog.update_idletasks()
        x = self.winfo_rootx() + max((self.winfo_width() - dialog.winfo_reqwidth()) // 2, 0)
        y = self.winfo_rooty() + max((self.winfo_height() - dialog.winfo_reqheight()) // 2, 0)
        dialog.geometry(f"+{x}+{y}")

    def show_notice_dialog(self, title: str, headline: str, message: str) -> None:
        dialog = tk.Toplevel(self)
        dialog.title(title)
        self.apply_app_icon(dialog)
        dialog.configure(bg="#efe3c7")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()

        body = tk.Frame(dialog, bg="#efe3c7", padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text=headline,
            font=("Georgia", 13, "bold"),
            bg="#efe3c7",
            fg="#173f2a",
        ).pack(anchor="w")
        tk.Label(
            body,
            text=message,
            font=("Segoe UI", 9),
            bg="#efe3c7",
            fg="#355e3b",
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        buttons = tk.Frame(body, bg="#efe3c7")
        buttons.pack(fill="x", pady=(16, 0))

        def close_dialog():
            dialog.grab_release()
            dialog.destroy()

        tk.Button(
            buttons,
            text="OK",
            command=close_dialog,
            bg="#4f7d3a",
            fg="white",
            activebackground="#3e6630",
            activeforeground="white",
            relief="flat",
            padx=16,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")

        dialog.bind("<Return>", lambda _event: close_dialog())
        dialog.bind("<Escape>", lambda _event: close_dialog())
        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        dialog.update_idletasks()
        x = self.winfo_rootx() + max((self.winfo_width() - dialog.winfo_reqwidth()) // 2, 0)
        y = self.winfo_rooty() + max((self.winfo_height() - dialog.winfo_reqheight()) // 2, 0)
        dialog.geometry(f"+{x}+{y}")

    def show_confirm_dialog(
        self,
        title: str,
        headline: str,
        message: str,
        confirm_text: str = "Yes",
        cancel_text: str = "Cancel",
        danger: bool = False,
    ) -> bool:
        dialog = tk.Toplevel(self)
        dialog.title(title)
        self.apply_app_icon(dialog)
        dialog.configure(bg="#efe3c7")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        result = {"confirmed": False}

        body = tk.Frame(dialog, bg="#efe3c7", padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text=headline,
            font=("Georgia", 13, "bold"),
            bg="#efe3c7",
            fg="#173f2a",
        ).pack(anchor="w")
        tk.Label(
            body,
            text=message,
            font=("Segoe UI", 9),
            bg="#efe3c7",
            fg="#355e3b",
            wraplength=380,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        buttons = tk.Frame(body, bg="#efe3c7")
        buttons.pack(fill="x", pady=(16, 0))

        def close_dialog():
            dialog.grab_release()
            dialog.destroy()

        def confirm():
            result["confirmed"] = True
            close_dialog()

        confirm_bg = "#b85b4b" if danger else "#4f7d3a"
        confirm_active = "#9f4437" if danger else "#3e6630"
        tk.Button(
            buttons,
            text=confirm_text,
            command=confirm,
            bg=confirm_bg,
            fg="white",
            activebackground=confirm_active,
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            buttons,
            text=cancel_text,
            command=close_dialog,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            relief="solid",
            bd=1,
            padx=14,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(8, 0))

        dialog.bind("<Return>", lambda _event: confirm())
        dialog.bind("<Escape>", lambda _event: close_dialog())
        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        dialog.update_idletasks()
        x = self.winfo_rootx() + max((self.winfo_width() - dialog.winfo_reqwidth()) // 2, 0)
        y = self.winfo_rooty() + max((self.winfo_height() - dialog.winfo_reqheight()) // 2, 0)
        dialog.geometry(f"+{x}+{y}")
        self.wait_window(dialog)
        return result["confirmed"]

    def ask_text_dialog(self, title: str, prompt: str, initialvalue: str = "") -> str | None:
        dialog = tk.Toplevel(self)
        dialog.title(title)
        self.apply_app_icon(dialog)
        dialog.configure(bg="#efe3c7")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()

        result = {"value": None}

        body = tk.Frame(dialog, bg="#efe3c7", padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text=title,
            font=("Georgia", 13, "bold"),
            bg="#efe3c7",
            fg="#173f2a",
        ).pack(anchor="w")
        tk.Label(
            body,
            text=prompt,
            font=("Segoe UI", 9),
            bg="#efe3c7",
            fg="#355e3b",
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(8, 8))

        value = tk.StringVar(value=initialvalue)
        entry = tk.Entry(
            body,
            textvariable=value,
            bg="#fff8e8",
            fg="#173f2a",
            insertbackground="#173f2a",
            relief="solid",
            bd=1,
            font=("Segoe UI", 10),
            highlightthickness=1,
            highlightbackground="#b9852f",
            highlightcolor="#b9852f",
        )
        entry.pack(fill="x")

        buttons = tk.Frame(body, bg="#efe3c7")
        buttons.pack(fill="x", pady=(16, 0))

        def close_dialog():
            dialog.grab_release()
            dialog.destroy()

        def accept():
            result["value"] = value.get()
            close_dialog()

        tk.Button(
            buttons,
            text="Save",
            command=accept,
            bg="#4f7d3a",
            fg="white",
            activebackground="#3e6630",
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            buttons,
            text="Cancel",
            command=close_dialog,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            relief="solid",
            bd=1,
            padx=14,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(8, 0))

        dialog.bind("<Return>", lambda _event: accept())
        dialog.bind("<Escape>", lambda _event: close_dialog())
        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        dialog.update_idletasks()
        x = self.winfo_rootx() + max((self.winfo_width() - dialog.winfo_reqwidth()) // 2, 0)
        y = self.winfo_rooty() + max((self.winfo_height() - dialog.winfo_reqheight()) // 2, 0)
        dialog.geometry(f"+{x}+{y}")
        entry.focus_set()
        entry.select_range(0, "end")
        self.wait_window(dialog)
        return result["value"]

    def ensure_install_path(self, silent: bool = False) -> bool:
        if self.launcher_path.exists():
            self.config_data["install_dir"] = str(self.install_dir)
            save_json(CONFIG_PATH, self.config_data)
            return True
        if silent:
            self.status.set(f"No launcher found yet. Use Launcher Folder to point {APP_NAME} at AAClassic.")
            return False
        messagebox.showwarning(
            APP_NAME,
            f"I could not find:\n\n{self.launcher_path}\n\nChoose the folder that contains the launcher.",
        )
        return self.choose_install_path()

    def choose_install_path(self) -> bool:
        folder = filedialog.askdirectory(
            title="Choose AAClassic launcher folder",
            initialdir=str(self.install_dir if self.install_dir.exists() else DEFAULT_INSTALL_DIR.parent),
        )
        if not folder:
            return False
        candidate = Path(folder)
        if not (candidate / LAUNCHER_EXE).exists():
            messagebox.showerror(APP_NAME, f"That folder does not contain {LAUNCHER_EXE}.")
            return False
        self.install_dir = candidate
        self.config_data["install_dir"] = str(candidate)
        save_json(CONFIG_PATH, self.config_data)
        self.status.set(f"Launcher folder set to {candidate}")
        return True

    def refresh_profiles(self) -> None:
        PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        selected_name = self.profile_display_map.get(self.selected_profile.get(), "")
        records = profile_records()
        display_values = []
        self.profile_display_map = {}
        for record in records:
            name = record["name"]
            email = str(record["data"].get("email") or "")
            alias = str(record["data"].get("alias") or "").strip()
            label = account_label(name, email, alias)
            display_values.append(label)
            self.profile_display_map[label] = name
        self.profile_combo["values"] = display_values
        if selected_name and self.select_profile_by_name(selected_name):
            return
        elif display_values and self.selected_profile.get() not in display_values:
            self.selected_profile.set(display_values[0])
        elif not display_values:
            self.selected_profile.set("")

    def load_screenshot_demo_state(self) -> None:
        display_values = [
            "Main - Bingelsworth <bingelsworth@example.com>",
            "MeadowBank",
            "Crafter - Greenhill Alt",
        ]
        self.profile_display_map = {
            "Main - Bingelsworth <bingelsworth@example.com>": "Bingelsworth",
            "MeadowBank": "MeadowBank",
            "Crafter - Greenhill Alt": "Greenhill Alt",
        }
        self.profile_combo["values"] = display_values
        self.selected_profile.set(display_values[0])
        self.status.set("Bingelsworth is tucked safely into the pasture.")

    def select_profile_by_name(self, profile_name: str) -> bool:
        for label, name in self.profile_display_map.items():
            if name == profile_name:
                self.selected_profile.set(label)
                return True
        return False

    def profile_path_for_name(self, name: str) -> Path | None:
        for profile_json in PROFILES_DIR.glob("*/profile.json"):
            data = load_json(profile_json, {})
            if (data.get("name") or profile_json.parent.name) == name:
                return profile_json.parent
        return None

    def open_sheep_settings(self) -> None:
        profile_name = self.profile_display_map.get(self.selected_profile.get(), self.selected_profile.get())
        if not profile_name:
            self.show_notice_dialog(
                "Sheep Settings",
                "No sheep is saved yet.",
                "Log in once with the official launcher, then reopen BAA-AM to capture it.",
            )
            return
        profile_dir = self.profile_path_for_name(profile_name)
        if not profile_dir:
            self.show_notice_dialog(
                "Sheep Settings",
                "That sheep could not be found.",
                "Refresh by reopening the app.",
            )
            return

        profile_json = profile_dir / "profile.json"
        data = load_json(profile_json, {})
        self.show_sheep_settings_dialog(profile_name, profile_dir, profile_json, data)

    def show_sheep_settings_dialog(self, profile_name: str, profile_dir: Path, profile_json: Path, data: dict) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("Sheep Settings")
        self.apply_app_icon(dialog)
        dialog.configure(bg="#efe3c7")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()

        body = tk.Frame(dialog, bg="#efe3c7", padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text="Sheep Settings",
            font=("Georgia", 13, "bold"),
            bg="#efe3c7",
            fg="#173f2a",
        ).pack(anchor="w")
        tk.Label(
            body,
            text=f"Saved account: {profile_name}",
            font=("Segoe UI", 9),
            bg="#efe3c7",
            fg="#355e3b",
            wraplength=380,
            justify="left",
        ).pack(anchor="w", pady=(8, 8))

        tk.Label(
            body,
            text="Alias shown before the account name:",
            font=("Segoe UI", 8),
            bg="#efe3c7",
            fg="#355e3b",
        ).pack(anchor="w")
        alias_value = tk.StringVar(value=str(data.get("alias") or ""))
        alias_entry = tk.Entry(
            body,
            textvariable=alias_value,
            bg="#fff8e8",
            fg="#173f2a",
            insertbackground="#173f2a",
            relief="solid",
            bd=1,
            font=("Segoe UI", 10),
            highlightthickness=1,
            highlightbackground="#b9852f",
            highlightcolor="#b9852f",
        )
        alias_entry.pack(fill="x", pady=(4, 0))

        buttons = tk.Frame(body, bg="#efe3c7")
        buttons.pack(fill="x", pady=(16, 0))

        def close_dialog():
            dialog.grab_release()
            dialog.destroy()

        def save_alias():
            alias = alias_value.get().strip()
            if alias:
                data["alias"] = alias
                self.status.set(f"{alias} now appears before {profile_name}.")
            else:
                data.pop("alias", None)
                self.status.set(f"{profile_name} is back to its plain account name.")
            save_json(profile_json, data)
            self.refresh_profiles()
            self.select_profile_by_name(profile_name)
            close_dialog()

        def delete_sheep():
            confirm = self.show_confirm_dialog(
                "Delete Sheep",
                f"Delete {profile_name}?",
                "This removes the saved sheep from BAA-AM. It does not touch the active launcher login.",
                confirm_text="Delete",
                danger=True,
            )
            if not confirm:
                return
            try:
                resolved_profile = profile_dir.resolve()
                resolved_profiles_root = PROFILES_DIR.resolve()
                if resolved_profiles_root not in resolved_profile.parents:
                    raise OSError(f"Refusing to delete outside {PROFILES_DIR}")
                shutil.rmtree(resolved_profile)
            except OSError as exc:
                self.show_notice_dialog("Delete Sheep", "Could not delete that sheep.", str(exc))
                return
            self.status.set(f"{profile_name} was removed from BAA-AM.")
            close_dialog()
            self.refresh_profiles()

        tk.Button(
            buttons,
            text="Save Alias",
            command=save_alias,
            bg="#4f7d3a",
            fg="white",
            activebackground="#3e6630",
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            buttons,
            text="Cancel",
            command=close_dialog,
            bg="#fff8e8",
            fg="#173f2a",
            activebackground="#f4e6c8",
            relief="solid",
            bd=1,
            padx=14,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            buttons,
            text="Delete Sheep",
            command=delete_sheep,
            bg="#b85b4b",
            fg="white",
            activebackground="#9f4437",
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        dialog.bind("<Return>", lambda _event: save_alias())
        dialog.bind("<Escape>", lambda _event: close_dialog())
        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        dialog.update_idletasks()
        x = self.winfo_rootx() + max((self.winfo_width() - dialog.winfo_reqwidth()) // 2, 0)
        y = self.winfo_rooty() + max((self.winfo_height() - dialog.winfo_reqheight()) // 2, 0)
        dialog.geometry(f"+{x}+{y}")
        alias_entry.focus_set()
        alias_entry.select_range(0, "end")
        self.wait_window(dialog)

    def capture_current_login(self) -> None:
        if not self.ensure_install_path():
            return
        try:
            data = read_sfcl(self.active_sfcl_path)
        except FileNotFoundError:
            if messagebox.askyesno(
                APP_NAME,
                "No active login file exists yet. Open the official launcher so you can log in first?",
            ):
                self.launch_official()
            return
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            messagebox.showerror(APP_NAME, f"The active sfcl file does not look usable:\n\n{exc}")
            return

        default_name = str(data["user"])
        display_name = simpledialog.askstring(
            APP_NAME,
            "Save this login as:",
            initialvalue=default_name,
            parent=self,
        )
        if not display_name:
            return

        capture_current_login_to_profile(self.install_dir, display_name)
        self.refresh_profiles()
        email = account_email(data)
        self.selected_profile.set(account_label(display_name, email))
        self.status.set(f"{display_name} is tucked safely into the pasture.")

    def auto_capture_current_login(self) -> None:
        if not self.launcher_path.exists() or not self.active_sfcl_path.exists():
            return
        try:
            saved_name = capture_current_login_to_profile(self.install_dir)
        except (json.JSONDecodeError, OSError, ValueError):
            return
        self.refresh_profiles()
        self.select_profile_by_name(saved_name)
        self.status.set(f"Current login remembered as {saved_name}.")

    def preserve_current_login_silently(self, select_captured: bool = True) -> None:
        if not self.launcher_path.exists() or not self.active_sfcl_path.exists():
            return
        try:
            saved_name = capture_current_login_to_profile(self.install_dir)
            backup_sfcl(self.active_sfcl_path)
            self.refresh_profiles()
            if select_captured:
                self.select_profile_by_name(saved_name)
        except (json.JSONDecodeError, OSError, ValueError):
            return

    def switch_and_launch(self) -> None:
        if not self.ensure_install_path():
            return
        self.preserve_current_login_silently(select_captured=False)
        profile_name = self.profile_display_map.get(self.selected_profile.get(), self.selected_profile.get())
        if not profile_name:
            messagebox.showwarning(APP_NAME, "No account is saved yet. Log in once, then capture it.")
            return
        profile_dir = self.profile_path_for_name(profile_name)
        if not profile_dir:
            messagebox.showerror(APP_NAME, "That saved account could not be found. Refresh by reopening the app.")
            return
        source_sfcl = profile_dir / STATE_FILE
        try:
            read_sfcl(source_sfcl)
        except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError) as exc:
            messagebox.showerror(APP_NAME, f"This saved account is not usable:\n\n{exc}")
            return

        running = running_processes()
        if running:
            names = ", ".join(running)
            if not messagebox.askyesno(APP_NAME, f"{names} is running. Close it before switching?"):
                self.status.set("Switch cancelled because AAClassic is still running.")
                return
            ok, error = close_processes(running)
            if not ok:
                messagebox.showerror(APP_NAME, f"I could not close everything cleanly:\n\n{error}")
                return

        try:
            self.backup_active_sfcl()
            shutil.copy2(source_sfcl, self.active_sfcl_path)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Switch failed while copying sfcl:\n\n{exc}")
            return

        self.status.set(f"{profile_name} is active. Opening AAClassic...")
        self.launch_official(show_errors=True)

    def clear_and_launch(self) -> None:
        if not self.ensure_install_path():
            return
        if not messagebox.askyesno(
            APP_NAME,
            "Clear the current launcher login and open AAClassic?",
        ):
            return

        running = running_processes()
        if running:
            names = ", ".join(running)
            if not messagebox.askyesno(APP_NAME, f"{names} is running. Close it before clearing and launching?"):
                self.status.set("Credential clearing cancelled because AAClassic is still running.")
                return
            ok, error = close_processes(running)
            if not ok:
                messagebox.showerror(APP_NAME, f"I could not close everything cleanly:\n\n{error}")
                return

        self.preserve_current_login_silently()
        try:
            backup_path = clear_current_login(self.install_dir)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Could not clear the current login:\n\n{exc}")
            return

        if backup_path:
            self.status.set("Launcher login cleared. Opening AAClassic...")
        else:
            self.status.set("The launcher login was already empty. Opening AAClassic...")
        self.launch_official(show_errors=True, preserve_current=False)

    def clear_current_login(self) -> None:
        if not self.ensure_install_path():
            return
        try:
            backup_path = clear_current_login(self.install_dir)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Could not clear the current login:\n\n{exc}")
            return
        if backup_path:
            self.status.set("Launcher login cleared.")
        else:
            self.status.set("No current login was found to clear.")

    def backup_active_sfcl(self) -> None:
        backup_sfcl(self.active_sfcl_path)

    def launch_official(self, show_errors: bool = True, preserve_current: bool = True) -> None:
        if not self.ensure_install_path(silent=not show_errors):
            return
        if preserve_current:
            self.preserve_current_login_silently()
        try:
            subprocess.Popen(
                [str(self.launcher_path)],
                cwd=str(self.install_dir),
                close_fds=True,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )
        except OSError as exc:
            if show_errors:
                messagebox.showerror(APP_NAME, f"Could not launch AAClassic:\n\n{exc}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] == "--clear-current":
        relaunch_as_admin()

    migrate_legacy_data()

    if args and args[0] == "--capture-current":
        profile_name = args[1] if len(args) > 1 else None
        saved_name = capture_current_login_to_profile(DEFAULT_INSTALL_DIR, profile_name)
        print(f"Captured login for {saved_name}.")
    elif args and args[0] == "--clear-current":
        if running_processes():
            if "--close-running" not in args:
                names = ", ".join(running_processes())
                raise SystemExit(f"{names} is running. Close it first, or pass --close-running.")
            ok, error = close_processes(running_processes())
            if not ok:
                raise SystemExit(error)
        backup = clear_current_login(DEFAULT_INSTALL_DIR)
        if backup:
            print(f"Current login cleared. Backup saved to {backup}.")
        else:
            print("No current login was found to clear.")
    elif args and args[0] == "--list-profiles":
        for record in profile_records():
            print(record["name"])
    elif args and args[0] == "--screenshot-mode":
        LoginSwitcher(screenshot_mode=True).mainloop()
    else:
        LoginSwitcher().mainloop()

"""Safe Desktop Media, Installed App Launcher, File Creator & System Control Descriptors."""

import json
import re
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

APP_NAME_PATTERN = re.compile(r"^[A-Za-z0-9\s.+_-]{1,60}$")
SAFE_FILE_PATTERN = re.compile(r"^[A-Za-z0-9._\- ]{1,60}\.(csv|txt|md|json)$", re.IGNORECASE)

MEDIA_LABELS = {
    "play_pause": "Play / Pause Media",
    "next_track": "Next Track",
    "prev_track": "Previous Track",
    "stop": "Stop Media",
    "volume_up": "Volume Up",
    "volume_down": "Volume Down",
    "mute": "Mute / Unmute Volume",
}

SYSTEM_ACTION_LABELS = {
    "battery_status": "Check Battery & RAM",
    "system_diagnostics": "Full PC Diagnostics (Battery/RAM/Disk/Wi-Fi)",
    "brightness_up": "Brightness Up",
    "brightness_down": "Brightness Down",
    "screenshot": "Take Screenshot",
    "minimize_all": "Show Desktop (Minimize All)",
    "switch_window": "Switch Active Window",
    "task_view": "Open Task View",
    "close_window": "Confirm Close Active Window",
    "task_manager": "Open Task Manager",
    "open_wifi_settings": "Open Wi-Fi Settings",
    "open_bluetooth_settings": "Open Bluetooth Settings",
    "open_sound_settings": "Open Sound Settings",
    "open_display_settings": "Open Display Settings",
    "open_downloads": "Open Downloads Folder",
    "open_documents": "Open Documents Folder",
    "open_desktop_folder": "Open Desktop Folder",
    "open_ultron_folder": "Open ULTRON Files Folder",
    "copy_text": "Copy to Clipboard",
    "lock_screen": "Confirm Lock PC Screen",
    "sleep_pc": "Confirm Put PC to Sleep",
    "restart_pc": "Confirm Restart PC",
    "shutdown_pc": "Confirm Shutdown PC",
}

CONFIRM_REQUIRED_SYSTEM_ACTIONS = {
    "lock_screen",
    "sleep_pc",
    "restart_pc",
    "shutdown_pc",
    "close_window",
}

VERIFIED_WINGET_PACKAGES = {
    "vlc": ("vlc", "VLC Media Player"),
    "vlc media player": ("vlc", "VLC Media Player"),
    "chrome": ("chrome", "Google Chrome"),
    "google chrome": ("chrome", "Google Chrome"),
    "telegram": ("telegram", "Telegram Desktop"),
    "discord": ("discord", "Discord"),
    "zoom": ("zoom", "Zoom Workplace"),
    "7zip": ("7zip", "7-Zip"),
    "7-zip": ("7zip", "7-Zip"),
    "notepad++": ("notepad++", "Notepad++"),
    "vscode": ("vscode", "Visual Studio Code"),
    "vs code": ("vscode", "Visual Studio Code"),
    "visual studio code": ("vscode", "Visual Studio Code"),
    "obs": ("obs", "OBS Studio"),
    "obs studio": ("obs", "OBS Studio"),
    "git": ("git", "Git"),
    "python": ("python", "Python 3.12"),
    "spotify": ("spotify", "Spotify"),
    "brave": ("brave", "Brave Browser"),
    "whatsapp": ("whatsapp", "WhatsApp"),
    "notion": ("notion", "Notion"),
    "postman": ("postman", "Postman"),
    "winrar": ("winrar", "WinRAR"),
    "firefox": ("firefox", "Mozilla Firefox"),
}


class MediaControlArgs(BaseModel):
    """Arguments for sending a Windows media/volume control key via ULTRON Desktop."""

    model_config = ConfigDict(extra="forbid")

    command: Literal[
        "play_pause",
        "next_track",
        "prev_track",
        "stop",
        "volume_up",
        "volume_down",
        "mute",
    ] = Field(..., description="Allowlisted media transport or volume control action.")
    steps: int = Field(
        default=4,
        ge=1,
        le=15,
        description="Number of volume steps for volume_up / volume_down (default 4).",
    )


class LaunchAppArgs(BaseModel):
    """Arguments for launching an installed Windows application."""

    model_config = ConfigDict(extra="forbid")

    app_name: str = Field(
        ...,
        min_length=1,
        max_length=60,
        description=(
            "Name of any installed Windows app or Start Menu shortcut "
            "(e.g. 'chrome', 'excel', 'word', 'whatsapp', 'notepad++', "
            "'calculator', 'spotify', 'vscode', 'terminal', 'settings')."
        ),
    )


class InstallAppArgs(BaseModel):
    """Arguments for requesting a confirmed Windows app install or Microsoft Store search."""

    model_config = ConfigDict(extra="forbid")

    app_name: str = Field(
        ...,
        min_length=2,
        max_length=60,
        description=(
            "Software name to install or download with explicit owner confirmation "
            "(e.g. 'VLC', 'Telegram', 'Discord', 'Zoom', '7-Zip', 'Chrome', 'Python', 'OBS')."
        ),
    )


class CreateDocumentArgs(BaseModel):
    """Arguments for creating a spreadsheet (.csv) or text/markdown note and opening it."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(
        ...,
        min_length=5,
        max_length=64,
        description=(
            "Safe file name with extension .csv (opens in Excel), .txt, .md, or .json "
            "(e.g. 'numbers_1_to_100.csv', 'meeting_notes.md')."
        ),
    )
    content: str = Field(
        ...,
        min_length=1,
        max_length=65536,
        description="Complete text or CSV rows to write into the file.",
    )
    open_after_create: bool = Field(
        default=True,
        description="Open the generated file right away in Excel/Notepad on Desktop.",
    )


class SystemActionArgs(BaseModel):
    """Arguments for running a safe Windows system inspection or utility action."""

    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "battery_status",
        "system_diagnostics",
        "brightness_up",
        "brightness_down",
        "screenshot",
        "minimize_all",
        "switch_window",
        "task_view",
        "close_window",
        "task_manager",
        "open_wifi_settings",
        "open_bluetooth_settings",
        "open_sound_settings",
        "open_display_settings",
        "open_downloads",
        "open_documents",
        "open_desktop_folder",
        "open_ultron_folder",
        "copy_text",
        "lock_screen",
        "sleep_pc",
        "restart_pc",
        "shutdown_pc",
    ] = Field(..., description="Allowlisted Windows system action.")
    text: str = Field(
        default="",
        max_length=8000,
        description="Text content to copy when action is 'copy_text'.",
    )


class ControlDesktopMediaTool(BaseTool):
    """Dispatch a safe desktop media playback or volume control action to the Tauri shell."""

    name = "control_desktop_media"
    description = (
        "Control media playback or system volume on the owner's Windows ULTRON Desktop app "
        "(play_pause, next_track, prev_track, stop, volume_up, volume_down, mute). "
        "Note: cannot click inside external web pages or skip YouTube ads."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = MediaControlArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        payload = {
            "action": "media_control",
            "command": args.command,
            "steps": args.steps,
            "label": MEDIA_LABELS[args.command],
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class LaunchDesktopAppTool(BaseTool):
    """Dispatch an installed Windows Start Menu or built-in app launch action to Tauri."""

    name = "launch_desktop_app"
    description = (
        "Open any installed application on the owner's Windows PC (built-in tools like calculator, "
        "notepad, settings, terminal, or Start Menu apps like Chrome, Excel, Word, PowerPoint, "
        "Notepad++, WhatsApp, Spotify, VS Code, VLC). Desktop .exe only."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = LaunchAppArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        clean_name = " ".join(args.app_name.strip().split())
        if not APP_NAME_PATTERN.match(clean_name):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid application name format.",
                error_code="INVALID_APP_NAME",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        payload = {
            "action": "launch_app",
            "app_name": clean_name.lower(),
            "label": f"Open {clean_name}",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class InstallAppTool(BaseTool):
    """Prepare a confirmation-gated Windows app install (WinGet) or Microsoft Store search."""

    name = "request_app_install"
    description = (
        "Prepare a confirmation-required software install (via verified WinGet packages) or "
        "Microsoft Store search when the owner asks to install or download an app on Windows. "
        "Never auto-installs silently; always displays a confirmation button first."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = InstallAppArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        clean_name = " ".join(args.app_name.strip().split())
        if not APP_NAME_PATTERN.match(clean_name):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid software name format.",
                error_code="INVALID_APP_NAME",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        lookup = clean_name.lower()
        pkg = VERIFIED_WINGET_PACKAGES.get(lookup)
        if pkg:
            pkg_key, display_name = pkg
            payload = {
                "action": "install_app",
                "package_key": pkg_key,
                "label": f"Confirm Install: {display_name}",
                "requires_confirmation": True,
            }
        else:
            payload = {
                "action": "store_search",
                "query": clean_name,
                "label": f"Search '{clean_name}' in Microsoft Store",
                "requires_confirmation": True,
            }

        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class CreateDocumentTool(BaseTool):
    """Generate a real .csv spreadsheet (Excel-ready), .txt, .md, or .json file and open it."""

    name = "create_document"
    description = (
        "Create a real .csv spreadsheet (opens directly in Microsoft Excel with rows/columns), "
        ".txt note, .md, or .json file in Documents\\ULTRON and optionally open it immediately. "
        "Use this whenever the user asks to create an Excel sheet, table, list, or notes file."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = CreateDocumentArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        raw_name = args.filename.strip().replace("/", "_").replace("\\", "_")
        if ".." in raw_name or not SAFE_FILE_PATTERN.match(raw_name):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Filename must be a clean name ending in .csv, .txt, .md, or .json.",
                error_code="INVALID_FILENAME",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        payload = {
            "action": "create_file",
            "filename": raw_name,
            "content": args.content,
            "open_after_create": args.open_after_create,
            "label": f"Save & Open {raw_name}" if args.open_after_create else f"Save {raw_name}",
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class DesktopSystemActionTool(BaseTool):
    """Run safe Windows laptop actions (battery/RAM, brightness, screenshot, clipboard, lock)."""

    name = "desktop_system_action"
    description = (
        "Perform Windows system actions in ULTRON Desktop: diagnostics/battery/RAM/disk/Wi-Fi "
        "('system_diagnostics', 'battery_status'), brightness ('brightness_up'/'brightness_down'), "
        "window control ('minimize_all', 'switch_window', 'task_view', 'task_manager'), "
        "settings/folders ('open_wifi_settings', 'open_bluetooth_settings', 'open_sound_settings', "
        "'open_display_settings', 'open_downloads', 'open_documents', 'open_desktop_folder', "
        "'open_ultron_folder'), 'screenshot', 'copy_text', and confirmation-gated "
        "('close_window', 'lock_screen', 'sleep_pc', 'restart_pc', 'shutdown_pc')."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = SystemActionArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        if args.action == "copy_text" and not args.text.strip():
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Provide non-empty text for copy_text.",
                error_code="EMPTY_TEXT",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        payload = {
            "action": "system_action",
            "sys_action": args.action,
            "text": args.text if args.action == "copy_text" else None,
            "requires_confirmation": args.action in CONFIRM_REQUIRED_SYSTEM_ACTIONS,
            "label": SYSTEM_ACTION_LABELS[args.action],
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )

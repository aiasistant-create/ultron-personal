"""Safe Desktop Media, Installed App Launcher & Confirmed Installer Descriptors."""

import json
import re
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

APP_NAME_PATTERN = re.compile(r"^[A-Za-z0-9\s.+_-]{1,60}$")

MEDIA_LABELS = {
    "play_pause": "Play / Pause Media",
    "next_track": "Next Track",
    "prev_track": "Previous Track",
    "stop": "Stop Media",
    "volume_up": "Volume Up",
    "volume_down": "Volume Down",
    "mute": "Mute / Unmute Volume",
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

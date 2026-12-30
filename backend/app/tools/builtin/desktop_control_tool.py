"""Safe Allowlisted Desktop Media & App Control Descriptors (Client-Executed in Tauri)."""

import json
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

MEDIA_LABELS = {
    "play_pause": "Play / Pause Media",
    "next_track": "Next Track",
    "prev_track": "Previous Track",
    "stop": "Stop Media",
    "volume_up": "Volume Up",
    "volume_down": "Volume Down",
    "mute": "Mute / Unmute Volume",
}

APP_LABELS = {
    "calculator": "Open Calculator",
    "notepad": "Open Notepad",
    "paint": "Open Paint",
    "explorer": "Open File Explorer",
    "settings": "Open Windows Settings",
    "spotify": "Open Spotify App",
    "vscode": "Open VS Code",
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
    """Arguments for launching an allowlisted harmless desktop application."""

    model_config = ConfigDict(extra="forbid")

    app_name: Literal[
        "calculator",
        "notepad",
        "paint",
        "explorer",
        "settings",
        "spotify",
        "vscode",
    ] = Field(..., description="Allowlisted desktop application identifier.")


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
    """Dispatch a safe allowlisted desktop application launch action to the Tauri shell."""

    name = "launch_desktop_app"
    description = (
        "Launch a safe allowlisted local Windows application inside the ULTRON Desktop app: "
        "calculator, notepad, paint, explorer, settings, spotify, or vscode."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = LaunchAppArgs
    timeout_seconds = 3.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        payload = {
            "action": "launch_app",
            "app_name": args.app_name,
            "label": APP_LABELS[args.app_name],
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )

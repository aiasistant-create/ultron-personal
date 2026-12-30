"""Shared helper to extract safe client actions from validated ToolResults."""

from app.schemas.chat import ChatAction
from app.tools.base import ToolResult


def collect_client_action(
    result: ToolResult,
    parsed_out: object,
    actions: list[ChatAction],
) -> None:
    """Append a verified client-side action from a successful tool output payload."""
    if not result.success or not isinstance(parsed_out, dict):
        return

    act_type = parsed_out.get("action")
    if (
        act_type == "open_url"
        and isinstance(parsed_out.get("url"), str)
        and parsed_out["url"].startswith("https://")
    ):
        actions.append(
            ChatAction(
                type="open_url",
                label=str(parsed_out.get("label") or "Open Link"),
                url=parsed_out["url"],
            )
        )
    elif act_type == "media_control" and isinstance(parsed_out.get("command"), str):
        actions.append(
            ChatAction(
                type="media_control",
                label=str(parsed_out.get("label") or "Media Control"),
                command=parsed_out["command"],
                steps=parsed_out.get("steps"),
            )
        )
    elif act_type == "launch_app" and isinstance(parsed_out.get("app_name"), str):
        actions.append(
            ChatAction(
                type="launch_app",
                label=str(parsed_out.get("label") or "Launch App"),
                app_name=parsed_out["app_name"],
            )
        )
    elif act_type == "install_app" and isinstance(parsed_out.get("package_key"), str):
        actions.append(
            ChatAction(
                type="install_app",
                label=str(parsed_out.get("label") or "Confirm Install"),
                package_key=parsed_out["package_key"],
                requires_confirmation=True,
            )
        )
    elif act_type == "store_search" and isinstance(parsed_out.get("query"), str):
        actions.append(
            ChatAction(
                type="store_search",
                label=str(parsed_out.get("label") or "Search Microsoft Store"),
                query=parsed_out["query"],
                requires_confirmation=True,
            )
        )

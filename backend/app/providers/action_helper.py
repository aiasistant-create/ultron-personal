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
    elif (
        act_type == "save_memory"
        and isinstance(parsed_out.get("key"), str)
        and isinstance(parsed_out.get("value"), str)
    ):
        actions.append(
            ChatAction(
                type="save_memory",
                label=str(parsed_out.get("label") or "Save Memory"),
                key=parsed_out["key"],
                value=parsed_out["value"],
            )
        )
    elif act_type == "add_task" and isinstance(parsed_out.get("title"), str):
        actions.append(
            ChatAction(
                type="add_task",
                label=str(parsed_out.get("label") or "Add Task"),
                title=parsed_out["title"],
            )
        )
    elif act_type == "complete_task" and isinstance(parsed_out.get("task_id"), str):
        actions.append(
            ChatAction(
                type="complete_task",
                label=str(parsed_out.get("label") or "Complete Task"),
                task_id=parsed_out["task_id"],
                title=str(parsed_out.get("title") or ""),
            )
        )
    elif (
        act_type == "create_file"
        and isinstance(parsed_out.get("filename"), str)
        and isinstance(parsed_out.get("content"), str)
    ):
        actions.append(
            ChatAction(
                type="create_file",
                label=str(parsed_out.get("label") or "Save File"),
                filename=parsed_out["filename"],
                content=parsed_out["content"],
                open_after_create=bool(parsed_out.get("open_after_create", True)),
            )
        )
    elif act_type == "system_action" and isinstance(parsed_out.get("sys_action"), str):
        sys_action = parsed_out["sys_action"]
        actions.append(
            ChatAction(
                type="system_action",
                label=str(parsed_out.get("label") or "System Action"),
                sys_action=sys_action,
                text=parsed_out.get("text") if isinstance(parsed_out.get("text"), str) else None,
                requires_confirmation=sys_action
                in {"lock_screen", "sleep_pc", "restart_pc", "shutdown_pc", "close_window"},
            )
        )
    elif (
        act_type == "show_image"
        and isinstance(parsed_out.get("url"), str)
        and parsed_out["url"].startswith("https://")
    ):
        actions.append(
            ChatAction(
                type="show_image",
                label=str(parsed_out.get("label") or "Open Full Image"),
                url=parsed_out["url"],
                prompt=parsed_out.get("prompt") if isinstance(parsed_out.get("prompt"), str) else None,
                width=int(parsed_out["width"]) if isinstance(parsed_out.get("width"), int) else None,
                height=int(parsed_out["height"]) if isinstance(parsed_out.get("height"), int) else None,
            )
        )
    elif act_type == "generate_video" and isinstance(parsed_out.get("prompt"), str):
        actions.append(
            ChatAction(
                type="generate_video",
                label=str(parsed_out.get("label") or "Generate AI Video"),
                prompt=parsed_out["prompt"],
                duration=int(parsed_out.get("duration") or 4),
            )
        )
    elif act_type == "video_studio" and isinstance(parsed_out.get("scene_prompts"), list):
        actions.append(
            ChatAction(
                type="video_studio",
                label=str(parsed_out.get("label") or "Render Free AI Video (.webm)"),
                prompt=parsed_out.get("prompt") if isinstance(parsed_out.get("prompt"), str) else None,
                duration=int(parsed_out.get("duration") or 6),
                scene_prompts=[str(p) for p in parsed_out["scene_prompts"][:3]],
                scene_captions=[
                    str(c) for c in (parsed_out.get("scene_captions") or [])[:3]
                ],
            )
        )
        if (
            isinstance(parsed_out.get("space_url"), str)
            and parsed_out["space_url"].startswith("https://")
        ):
            actions.append(
                ChatAction(
                    type="open_url",
                    label="Open Free HuggingFace LTX-Video Space",
                    url=parsed_out["space_url"],
                    requires_confirmation=True,
                )
            )
    elif act_type == "send_email" and isinstance(parsed_out.get("to_email"), str):
        actions.append(
            ChatAction(
                type="send_email",
                label=str(parsed_out.get("label") or "Confirm Send Email"),
                to_email=parsed_out["to_email"],
                subject=str(parsed_out.get("subject") or ""),
                body=str(parsed_out.get("body") or ""),
                requires_confirmation=True,
            )
        )
    elif act_type == "video_kit":
        if (
            isinstance(parsed_out.get("preview_image_url"), str)
            and parsed_out["preview_image_url"].startswith("https://")
        ):
            actions.append(
                ChatAction(
                    type="show_image",
                    label="Video Scene Preview",
                    url=parsed_out["preview_image_url"],
                    prompt=parsed_out.get("prompt")
                    if isinstance(parsed_out.get("prompt"), str)
                    else None,
                )
            )
        if (
            isinstance(parsed_out.get("space_url"), str)
            and parsed_out["space_url"].startswith("https://")
        ):
            actions.append(
                ChatAction(
                    type="open_url",
                    label="Open Free HuggingFace LTX-Video Space",
                    url=parsed_out["space_url"],
                    requires_confirmation=True,
                )
            )

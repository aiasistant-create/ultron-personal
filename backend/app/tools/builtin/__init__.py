"""ULTRON Built-in Read-Only Tool Package.

Registers all personal-assistant read-only tools into a strict ToolRegistry
governed by AMBROSE's default-deny ToolDispatcher.
"""

from app.tools.builtin.calendar_tool import GetCalendarEventsTool
from app.tools.builtin.communication_tools import CreateCalendarEventTool, SendEmailTool
from app.tools.builtin.currency_tool import GetCurrencyRateTool
from app.tools.builtin.datetime_briefing import GetDailyBriefingTool
from app.tools.builtin.desktop_control_tool import (
    ControlDesktopMediaTool,
    CreateDocumentTool,
    DesktopSystemActionTool,
    InstallAppTool,
    LaunchDesktopAppTool,
)
from app.tools.builtin.dictionary_tool import DefineWordTool
from app.tools.builtin.knowledge_tool import SearchKnowledgeTool
from app.tools.builtin.media_gen_tools import GenerateImageTool, GenerateVideoTool
from app.tools.builtin.memory_tasks_tools import (
    AddUserTaskTool,
    CompleteUserTaskTool,
    ListUserMemoriesTool,
    ListUserTasksTool,
    SaveUserMemoryTool,
)
from app.tools.builtin.news_tool import GetNewsHeadlinesTool
from app.tools.builtin.stocks_tool import GetStockQuoteTool
from app.tools.builtin.utility_tools import ConvertTimezoneTool, GenerateQrCodeTool
from app.tools.builtin.weather_tool import GetWeatherTool
from app.tools.builtin.web_launcher_tool import OpenWebUrlTool
from app.tools.builtin.web_reader_tool import ReadWebpageTool
from app.tools.builtin.youtube_tool import GetYouTubeChannelStatsTool
from app.tools.registry import ToolRegistry


def build_default_tool_registry() -> ToolRegistry:
    """Create and populate a ToolRegistry with ULTRON read-only tools."""
    registry = ToolRegistry()
    registry.register(GetDailyBriefingTool())
    registry.register(GetStockQuoteTool())
    registry.register(GetWeatherTool())
    registry.register(GetCurrencyRateTool())
    registry.register(GetNewsHeadlinesTool())
    registry.register(SearchKnowledgeTool())
    registry.register(DefineWordTool())
    registry.register(GenerateImageTool())
    registry.register(GenerateVideoTool())
    registry.register(GenerateQrCodeTool())
    registry.register(ConvertTimezoneTool())
    registry.register(ReadWebpageTool())
    registry.register(OpenWebUrlTool())
    registry.register(SendEmailTool())
    registry.register(CreateCalendarEventTool())
    registry.register(ControlDesktopMediaTool())
    registry.register(LaunchDesktopAppTool())
    registry.register(InstallAppTool())
    registry.register(CreateDocumentTool())
    registry.register(DesktopSystemActionTool())
    registry.register(ListUserMemoriesTool())
    registry.register(SaveUserMemoryTool())
    registry.register(ListUserTasksTool())
    registry.register(AddUserTaskTool())
    registry.register(CompleteUserTaskTool())
    registry.register(GetYouTubeChannelStatsTool())
    registry.register(GetCalendarEventsTool())
    return registry


__all__ = ["build_default_tool_registry"]

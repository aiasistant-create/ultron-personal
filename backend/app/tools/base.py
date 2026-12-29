"""AMBROSE Phase 1.3A Base Tool Specifications and Models.

Defines the provider-independent typed abstractions:
- RiskLevel: Enumeration of risk classifications.
- ToolCall: Normalized representation of a tool invocation request.
- ToolResult: Structured output from tool execution.
- BaseTool: Abstract base class for all AMBROSE tools.
- ToolError hierarchy: Specific exceptions for tool dispatch and execution.
"""

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RiskLevel(StrEnum):
    """Risk classification governing tool execution permissions."""

    READ_ONLY = "read_only"      # Permitted safe read-only inspection (Phase 1.3)
    ELEVATED = "elevated"        # Denied in Phase 1.3 (approval deferred to future phase)
    RESTRICTED = "restricted"    # Prohibited operations (always blocked)


class ToolError(Exception):
    """Base exception for all tool subsystem errors."""

    def __init__(self, message: str, error_code: str = "TOOL_ERROR"):
        super().__init__(message)
        self.error_code = error_code


class ToolNotFoundError(ToolError):
    """Raised when an unlisted or unregistered tool is invoked."""

    def __init__(self, tool_name: str):
        super().__init__(
            f"Tool '{tool_name}' is not registered. Default-deny policy enforced.",
            error_code="TOOL_NOT_FOUND",
        )
        self.tool_name = tool_name


class ToolPolicyViolationError(ToolError):
    """Raised when an operation violates Phase 1.3 permission policies."""

    def __init__(self, message: str, error_code: str = "POLICY_VIOLATION"):
        super().__init__(message, error_code=error_code)


class ToolArgumentError(ToolError):
    """Raised when tool arguments fail schema validation."""

    def __init__(self, message: str, error_code: str = "ARGUMENT_VALIDATION_ERROR"):
        super().__init__(message, error_code=error_code)


class ToolLimitExceededError(ToolError):
    """Raised when execution limits (rounds or invocations) are exceeded."""

    def __init__(self, message: str, error_code: str = "LIMIT_EXCEEDED"):
        super().__init__(message, error_code=error_code)


class ToolConcurrencyError(ToolError):
    """Raised when parallel or recursive tool execution is attempted."""

    def __init__(self, message: str = "Parallel or recursive tool execution is prohibited."):
        super().__init__(message, error_code="CONCURRENCY_VIOLATION")


class ToolExecutionTimeoutError(ToolError):
    """Raised when tool execution exceeds the permitted time deadline."""

    def __init__(self, timeout_seconds: float):
        super().__init__(
            f"Tool execution timed out after {timeout_seconds} seconds.",
            error_code="EXECUTION_TIMEOUT",
        )
        self.timeout_seconds = timeout_seconds


class ToolCall(BaseModel):
    """Normalized provider-independent representation of a tool invocation request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    call_id: str = Field(..., min_length=1, description="Unique provider tool-call identifier")
    name: str = Field(..., min_length=1, description="Requested tool name")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Parsed arguments dictionary")
    provider: str = Field(..., min_length=1, description="Originating provider identifier (e.g., 'ollama')")


class ToolResult(BaseModel):
    """Structured outcome returned by tool execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: str = Field(..., description="Name of the tool that executed")
    call_id: str = Field(..., description="Correlated tool-call identifier")
    success: bool = Field(..., description="Whether the tool completed successfully")
    output: str = Field(..., description="Tool output string (sanitized, bounded)")
    error_code: str | None = Field(default=None, description="Stable error code if execution failed")
    execution_time_ms: float = Field(default=0.0, ge=0.0, description="Execution duration in milliseconds")
    truncated: bool = Field(default=False, description="Whether output exceeded maximum byte limit and was truncated")


class BaseTool(ABC):
    """Abstract base class defining the contract for all AMBROSE tools."""

    name: str
    description: str
    risk_level: RiskLevel = RiskLevel.READ_ONLY
    args_schema: type[BaseModel]
    timeout_seconds: float = 5.0
    max_output_bytes: int = 16384  # 16 KB hard ceiling

    @abstractmethod
    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        """Execute the tool with pre-validated Pydantic arguments.

        Args:
            args: Pre-validated Pydantic model instance matching self.args_schema.
            call_id: Unique correlation identifier for this tool call.

        Returns:
            ToolResult containing execution outcome.
        """
        ...

    def to_openai_schema(self) -> dict[str, Any]:
        """Export tool definition adhering to OpenAI/Ollama function-calling JSON schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_schema.model_json_schema(),
            },
        }

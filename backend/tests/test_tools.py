"""Unit and security boundary tests for AMBROSE Phase 1.3A Tool Foundation.

Tests:
1. Typed model validation (RiskLevel, ToolCall, ToolResult, BaseTool).
2. Tool registry operations (registration, duplicate rejection, lookup, schema export).
3. Default-deny policy enforcement (unknown tools, missing/malformed arguments).
4. Risk-level permission checks (READ_ONLY permitted; ELEVATED and RESTRICTED denied; unknown denied).
5. Central execution limits (5.0s timeout, 16 KB output limit, 3 rounds, 3 invocations).
6. UTF-8-safe truncation and multi-byte boundary preservation.
7. Sequential execution enforcement and anti-concurrency/anti-recursion guards.
8. Cancellation and timeout behavior.
"""

import asyncio

import pytest
from pydantic import BaseModel, Field

from app.tools.base import (
    BaseTool,
    RiskLevel,
    ToolCall,
    ToolLimitExceededError,
    ToolResult,
)
from app.tools.dispatcher import (
    ToolDispatcher,
    TurnExecutionTracker,
    truncate_utf8_bytes,
)
from app.tools.registry import ToolRegistry

# --- Mock Tool Implementations for Testing ---

class EchoArgs(BaseModel):
    message: str = Field(..., min_length=1)
    repeat: int = Field(default=1, ge=1, le=10)


class MockEchoTool(BaseTool):
    name = "mock_echo"
    description = "Repeats an input message."
    risk_level = RiskLevel.READ_ONLY
    args_schema = EchoArgs
    timeout_seconds = 5.0
    max_output_bytes = 16384

    async def run(self, args: EchoArgs, call_id: str) -> ToolResult:
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=args.message * args.repeat,
        )


class MockElevatedTool(BaseTool):
    name = "mock_elevated"
    description = "Mock tool with ELEVATED risk level."
    risk_level = RiskLevel.ELEVATED
    args_schema = EchoArgs

    async def run(self, args: EchoArgs, call_id: str) -> ToolResult:
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output="Executed elevated operation",
        )


class MockRestrictedTool(BaseTool):
    name = "mock_restricted"
    description = "Mock tool with RESTRICTED risk level."
    risk_level = RiskLevel.RESTRICTED
    args_schema = EchoArgs

    async def run(self, args: EchoArgs, call_id: str) -> ToolResult:
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output="Executed restricted operation",
        )


class SlowArgs(BaseModel):
    sleep_seconds: float = Field(default=10.0, ge=0.0)


class MockSlowTool(BaseTool):
    name = "mock_slow"
    description = "Sleeps for a specified duration to test timeout behavior."
    risk_level = RiskLevel.READ_ONLY
    args_schema = SlowArgs
    timeout_seconds = 10.0  # Attempt to request longer than dispatcher's 5s ceiling

    async def run(self, args: SlowArgs, call_id: str) -> ToolResult:
        await asyncio.sleep(args.sleep_seconds)
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output="Slow execution completed.",
        )


class LargeOutputArgs(BaseModel):
    size_kb: int = Field(default=32, ge=1)


class MockLargeOutputTool(BaseTool):
    name = "mock_large_output"
    description = "Generates output exceeding output byte limits."
    risk_level = RiskLevel.READ_ONLY
    args_schema = LargeOutputArgs

    async def run(self, args: LargeOutputArgs, call_id: str) -> ToolResult:
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output="X" * (args.size_kb * 1024),
        )


class FailingArgs(BaseModel):
    pass


class MockFailingTool(BaseTool):
    name = "mock_failing"
    description = "Raises an unhandled exception."
    risk_level = RiskLevel.READ_ONLY
    args_schema = FailingArgs

    async def run(self, args: FailingArgs, call_id: str) -> ToolResult:
        raise RuntimeError("Simulated internal tool crash.")


# --- Test Cases ---

def test_risk_level_values():
    """Verify RiskLevel enum values."""
    assert RiskLevel.READ_ONLY == "read_only"
    assert RiskLevel.ELEVATED == "elevated"
    assert RiskLevel.RESTRICTED == "restricted"


def test_tool_call_model_valid():
    """Verify ToolCall model instantiation and immutability."""
    call = ToolCall(
        call_id="call_123",
        name="test_tool",
        arguments={"key": "value"},
        provider="ollama",
    )
    assert call.call_id == "call_123"
    assert call.name == "test_tool"
    assert call.arguments == {"key": "value"}
    assert call.provider == "ollama"

    with pytest.raises(Exception):
        call.name = "mutated"  # Frozen model


def test_tool_result_model_valid():
    """Verify ToolResult model structure and immutability."""
    result = ToolResult(
        tool_name="test_tool",
        call_id="call_123",
        success=True,
        output="Result payload",
        error_code=None,
        execution_time_ms=12.5,
        truncated=False,
    )
    assert result.tool_name == "test_tool"
    assert result.success is True
    assert result.execution_time_ms == 12.5
    assert result.truncated is False


def test_tool_registry_registration_and_lookup():
    """Verify tool registration, lookup, count, and schema export."""
    registry = ToolRegistry()
    assert registry.count() == 0

    tool = MockEchoTool()
    registry.register(tool)

    assert registry.count() == 1
    assert registry.has_tool("mock_echo") is True
    assert registry.get_tool("mock_echo") is tool
    assert registry.get_tool("unknown_tool") is None

    schemas = registry.get_tool_schemas()
    assert len(schemas) == 1
    assert schemas[0]["type"] == "function"
    assert schemas[0]["function"]["name"] == "mock_echo"
    assert "parameters" in schemas[0]["function"]


def test_tool_registry_duplicate_registration_rejected():
    """Verify registering a duplicate tool name raises ValueError."""
    registry = ToolRegistry()
    registry.register(MockEchoTool())

    with pytest.raises(ValueError, match="already registered"):
        registry.register(MockEchoTool())


def test_tool_registry_invalid_tool_type_rejected():
    """Verify registering non-BaseTool instances raises TypeError."""
    registry = ToolRegistry()

    with pytest.raises(TypeError, match="must inherit from BaseTool"):
        registry.register("not_a_tool")  # type: ignore


@pytest.mark.asyncio
async def test_dispatcher_successful_execution():
    """Verify successful dispatch of a valid READ_ONLY tool."""
    registry = ToolRegistry()
    registry.register(MockEchoTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_001",
        name="mock_echo",
        arguments={"message": "Hello Sir! ", "repeat": 2},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is True
    assert result.tool_name == "mock_echo"
    assert result.call_id == "call_001"
    assert result.output == "Hello Sir! Hello Sir! "
    assert result.error_code is None
    assert result.execution_time_ms >= 0.0
    assert result.truncated is False


@pytest.mark.asyncio
async def test_dispatcher_default_deny_unknown_tool():
    """Verify unknown tools are rejected under default-deny policy."""
    registry = ToolRegistry()
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_unknown",
        name="arbitrary_unregistered_tool",
        arguments={},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "TOOL_NOT_FOUND"
    assert "Default-deny policy enforced" in result.output


@pytest.mark.asyncio
async def test_dispatcher_policy_denies_elevated_tool():
    """Verify ELEVATED tools are denied in Phase 1.3."""
    registry = ToolRegistry()
    registry.register(MockElevatedTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_elevated",
        name="mock_elevated",
        arguments={"message": "test"},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "POLICY_ELEVATED_DENIED"
    assert "ELEVATED" in result.output
    assert "denied in Phase 1.3" in result.output


@pytest.mark.asyncio
async def test_dispatcher_policy_denies_restricted_tool():
    """Verify RESTRICTED tools are permanently blocked."""
    registry = ToolRegistry()
    registry.register(MockRestrictedTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_restricted",
        name="mock_restricted",
        arguments={"message": "test"},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "POLICY_RESTRICTED_DENIED"
    assert "RESTRICTED" in result.output
    assert "blocked permanently" in result.output


@pytest.mark.asyncio
async def test_dispatcher_policy_denies_unknown_risk_level():
    """Verify tools with corrupted or unknown risk levels are rejected."""
    class BadRiskTool(MockEchoTool):
        name = "bad_risk"
        risk_level = "SUPER_ADMIN"  # type: ignore

    registry = ToolRegistry()
    registry.register(BadRiskTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(call_id="c1", name="bad_risk", arguments={"message": "hi"}, provider="ollama")
    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "POLICY_UNKNOWN_DENIED"


@pytest.mark.asyncio
async def test_dispatcher_argument_validation_missing_field():
    """Verify missing required arguments are rejected cleanly."""
    registry = ToolRegistry()
    registry.register(MockEchoTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_bad_args",
        name="mock_echo",
        arguments={},  # 'message' is required
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "ARGUMENT_VALIDATION_ERROR"
    assert "Invalid arguments for tool" in result.output


@pytest.mark.asyncio
async def test_dispatcher_argument_validation_type_mismatch():
    """Verify invalid argument types are rejected cleanly."""
    registry = ToolRegistry()
    registry.register(MockEchoTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_type_err",
        name="mock_echo",
        arguments={"message": "ok", "repeat": "not_an_int"},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "ARGUMENT_VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_dispatcher_execution_timeout_enforced():
    """Verify tool execution is aborted when exceeding 5.0 seconds."""
    registry = ToolRegistry()
    registry.register(MockSlowTool())
    # Configure dispatcher with a fast timeout (0.2s) for unit test speed
    dispatcher = ToolDispatcher(registry=registry, max_timeout_seconds=0.2)

    call = ToolCall(
        call_id="call_timeout",
        name="mock_slow",
        arguments={"sleep_seconds": 2.0},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "EXECUTION_TIMEOUT"
    assert "timed out after 0.2 seconds" in result.output


@pytest.mark.asyncio
async def test_dispatcher_unhandled_exception_handled_safely():
    """Verify internal tool crashes are caught cleanly without leaking tracebacks."""
    registry = ToolRegistry()
    registry.register(MockFailingTool())
    dispatcher = ToolDispatcher(registry=registry)

    call = ToolCall(
        call_id="call_crash",
        name="mock_failing",
        arguments={},
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is False
    assert result.error_code == "EXECUTION_ERROR"
    assert "RuntimeError" in result.output


@pytest.mark.asyncio
async def test_dispatcher_output_truncation_enforced():
    """Verify outputs exceeding 16 KB are truncated safely."""
    registry = ToolRegistry()
    registry.register(MockLargeOutputTool())
    dispatcher = ToolDispatcher(registry=registry, max_output_bytes=1024)  # 1 KB limit for test

    call = ToolCall(
        call_id="call_large",
        name="mock_large_output",
        arguments={"size_kb": 4},  # 4 KB output
        provider="ollama",
    )

    result = await dispatcher.dispatch(call)

    assert result.success is True
    assert result.truncated is True
    assert len(result.output.encode("utf-8")) <= 1024
    assert "[TRUNCATED:" in result.output


def test_truncate_utf8_bytes_boundary_preservation():
    """Verify multi-byte UTF-8 characters are not corrupted during truncation."""
    # Euro symbol '€' is 3 bytes (0xE2, 0x82, 0xAC)
    euro_text = "€" * 50  # 150 bytes
    max_bytes = 40
    marker = " [TRUNC]"  # 8 bytes
    # Allowed prefix = 32 bytes. 32 // 3 = 10 full Euro symbols (30 bytes), 2 leftover bytes discarded.
    truncated_text, was_truncated = truncate_utf8_bytes(euro_text, max_bytes=max_bytes, marker=marker)

    assert was_truncated is True
    raw_bytes = truncated_text.encode("utf-8")
    assert len(raw_bytes) <= max_bytes
    # Must be valid unicode with no replacement characters
    assert "\ufffd" not in truncated_text
    assert truncated_text.endswith(marker)


@pytest.mark.asyncio
async def test_turn_tracker_invocation_limit_enforced():
    """Verify a maximum of 3 individual tool calls are permitted per turn."""
    registry = ToolRegistry()
    registry.register(MockEchoTool())
    dispatcher = ToolDispatcher(registry=registry)
    tracker = TurnExecutionTracker(max_invocations=3)

    call = ToolCall(call_id="c1", name="mock_echo", arguments={"message": "ok"}, provider="ollama")

    # Invocations 1, 2, 3 must succeed
    r1 = await dispatcher.dispatch(call, tracker=tracker)
    assert r1.success is True
    assert tracker.invocation_count == 1

    r2 = await dispatcher.dispatch(call, tracker=tracker)
    assert r2.success is True
    assert tracker.invocation_count == 2

    r3 = await dispatcher.dispatch(call, tracker=tracker)
    assert r3.success is True
    assert tracker.invocation_count == 3

    # Invocation 4 must be blocked
    r4 = await dispatcher.dispatch(call, tracker=tracker)
    assert r4.success is False
    assert r4.error_code == "INVOCATION_LIMIT_EXCEEDED"
    assert "Maximum tool invocation limit reached" in r4.output
    # Invocation count should remain at 3
    assert tracker.invocation_count == 3


@pytest.mark.asyncio
async def test_turn_tracker_round_limit_enforced():
    """Verify a maximum of 3 execution rounds are permitted per turn."""
    tracker = TurnExecutionTracker(max_rounds=3)

    assert tracker.current_round == 1
    tracker.advance_round()
    assert tracker.current_round == 2
    tracker.advance_round()
    assert tracker.current_round == 3

    with pytest.raises(ToolLimitExceededError) as exc_info:
        tracker.advance_round()
    assert exc_info.value.error_code == "ROUND_LIMIT_EXCEEDED"
    assert "Maximum tool round limit exceeded" in str(exc_info.value)


@pytest.mark.asyncio
async def test_sequential_execution_anti_concurrency():
    """Verify parallel tool calls are rejected to enforce sequential execution."""
    registry = ToolRegistry()
    registry.register(MockSlowTool())
    dispatcher = ToolDispatcher(registry=registry)
    tracker = TurnExecutionTracker()

    call1 = ToolCall(call_id="c1", name="mock_slow", arguments={"sleep_seconds": 0.5}, provider="ollama")
    call2 = ToolCall(call_id="c2", name="mock_slow", arguments={"sleep_seconds": 0.5}, provider="ollama")

    # Launch call1 and call2 concurrently with the same tracker
    task1 = asyncio.create_task(dispatcher.dispatch(call1, tracker=tracker))
    # Give task1 a tiny slice to start and acquire lock
    await asyncio.sleep(0.01)
    task2 = asyncio.create_task(dispatcher.dispatch(call2, tracker=tracker))

    res1, res2 = await asyncio.gather(task1, task2)

    # One task must succeed, the other must be rejected for concurrency violation
    results = [res1, res2]
    concurrency_errors = [r for r in results if r.error_code == "CONCURRENCY_VIOLATION"]
    successful = [r for r in results if r.success is True]

    assert len(concurrency_errors) == 1
    assert len(successful) == 1
    assert "Parallel or recursive tool execution is prohibited" in concurrency_errors[0].output


@pytest.mark.asyncio
async def test_anti_recursion_guard():
    """Verify a tool cannot invoke the dispatcher recursively."""
    registry = ToolRegistry()

    class RecursiveTool(BaseTool):
        name = "mock_recursive"
        description = "Attempts recursive dispatch."
        risk_level = RiskLevel.READ_ONLY
        args_schema = EchoArgs

        def __init__(self, target_dispatcher: ToolDispatcher, target_tracker: TurnExecutionTracker):
            self.target_dispatcher = target_dispatcher
            self.target_tracker = target_tracker

        async def run(self, args: EchoArgs, call_id: str) -> ToolResult:
            # Recursive call
            inner_call = ToolCall(call_id="inner", name="mock_echo", arguments={"message": "inner"}, provider="ollama")
            return await self.target_dispatcher.dispatch(inner_call, tracker=self.target_tracker)

    dispatcher = ToolDispatcher(registry=registry)
    tracker = TurnExecutionTracker()
    rec_tool = RecursiveTool(target_dispatcher=dispatcher, target_tracker=tracker)
    registry.register(rec_tool)
    registry.register(MockEchoTool())

    call = ToolCall(call_id="c_rec", name="mock_recursive", arguments={"message": "start"}, provider="ollama")
    result = await dispatcher.dispatch(call, tracker=tracker)

    # The outer tool returns the inner result, which was blocked by the lock
    assert result.success is False
    assert result.error_code == "CONCURRENCY_VIOLATION"

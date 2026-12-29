"""AMBROSE Phase 1.3A Tool Dispatcher.

Enforces:
1. Default-deny policy:
   - Unknown tools are rejected.
   - Missing or malformed arguments are rejected.
   - Unknown risk levels are denied.
   - READ_ONLY is the only permitted risk level.
   - ELEVATED and RESTRICTED are denied.
2. Central execution limits:
   - Maximum 5.0-second execution deadline per tool.
   - Maximum 16 KB output ceiling with UTF-8 safe boundary truncation.
   - Maximum 3 execution rounds per user turn.
   - Maximum 3 cumulative individual tool invocations per user turn.
   - Sequential execution only: parallel or recursive dispatcher calls are rejected.
"""

import asyncio
import logging
import time

from pydantic import ValidationError

from app.tools.base import (
    RiskLevel,
    ToolCall,
    ToolConcurrencyError,
    ToolLimitExceededError,
    ToolResult,
)
from app.tools.registry import ToolRegistry

logger = logging.getLogger("ambrose.tools.dispatcher")

DEFAULT_MAX_TIMEOUT_SECONDS: float = 5.0
DEFAULT_MAX_OUTPUT_BYTES: int = 16384  # 16 KB
DEFAULT_MAX_ROUNDS_PER_TURN: int = 3
DEFAULT_MAX_INVOCATIONS_PER_TURN: int = 3
TRUNCATION_MARKER: str = "\n[TRUNCATED: Output exceeded 16KB limit]"


def truncate_utf8_bytes(
    text: str,
    max_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    marker: str = TRUNCATION_MARKER,
) -> tuple[str, bool]:
    """Truncate text to at most max_bytes in UTF-8 representation without corrupting code points.

    Args:
        text: Input string to bound.
        max_bytes: Maximum allowed byte length in UTF-8 encoding.
        marker: Notice appended when truncation occurs.

    Returns:
        tuple of (bounded_text, was_truncated).
    """
    raw_bytes = text.encode("utf-8")
    if len(raw_bytes) <= max_bytes:
        return text, False

    marker_bytes = marker.encode("utf-8")
    if len(marker_bytes) >= max_bytes:
        # Fallback if max_bytes is smaller than or equal to marker
        return raw_bytes[:max_bytes].decode("utf-8", errors="ignore"), True

    target_bytes = max_bytes - len(marker_bytes)
    # Slicing raw bytes may split a multi-byte UTF-8 character.
    # errors="ignore" safely discards the trailing partial code unit.
    valid_prefix = raw_bytes[:target_bytes].decode("utf-8", errors="ignore")
    return valid_prefix + marker, True


class TurnExecutionTracker:
    """Manages per-turn operational limits and enforces sequential execution."""

    def __init__(
        self,
        max_rounds: int = DEFAULT_MAX_ROUNDS_PER_TURN,
        max_invocations: int = DEFAULT_MAX_INVOCATIONS_PER_TURN,
    ) -> None:
        self.max_rounds = max_rounds
        self.max_invocations = max_invocations
        self.current_round = 1
        self.invocation_count = 0
        self._is_executing = False

    def advance_round(self) -> None:
        """Advance to next execution round in this turn."""
        self.current_round += 1
        if self.current_round > self.max_rounds:
            raise ToolLimitExceededError(
                f"Maximum tool round limit exceeded ({self.max_rounds} rounds per turn).",
                error_code="ROUND_LIMIT_EXCEEDED",
            )

    def check_limits(self) -> None:
        """Verify that turn limits have not been breached."""
        if self.current_round > self.max_rounds:
            raise ToolLimitExceededError(
                f"Maximum tool round limit reached ({self.max_rounds} rounds per turn).",
                error_code="ROUND_LIMIT_EXCEEDED",
            )
        if self.invocation_count >= self.max_invocations:
            raise ToolLimitExceededError(
                f"Maximum tool invocation limit reached ({self.max_invocations} calls per turn).",
                error_code="INVOCATION_LIMIT_EXCEEDED",
            )

    def increment_invocation(self) -> None:
        """Increment cumulative invocation count for this turn."""
        self.check_limits()
        self.invocation_count += 1

    def start_execution(self) -> None:
        """Acquire execution lock. Rejects parallel or recursive dispatcher execution."""
        if self._is_executing:
            raise ToolConcurrencyError(
                "Parallel or recursive tool execution is prohibited. Tools must execute sequentially."
            )
        self._is_executing = True

    def end_execution(self) -> None:
        """Release execution lock."""
        self._is_executing = False


class ToolDispatcher:
    """Central tool execution dispatcher with default-deny semantics and strict boundaries."""

    def __init__(
        self,
        registry: ToolRegistry,
        max_timeout_seconds: float = DEFAULT_MAX_TIMEOUT_SECONDS,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        self.registry = registry
        self.max_timeout_seconds = max_timeout_seconds
        self.max_output_bytes = max_output_bytes

    async def dispatch(
        self,
        tool_call: ToolCall,
        tracker: TurnExecutionTracker | None = None,
    ) -> ToolResult:
        """Execute a validated tool call through the central security and limit pipeline.

        Execution lifecycle:
        1. Sequential execution check: Rejects concurrent or recursive execution.
        2. Turn limits check: Rejects invocations beyond round or invocation ceilings.
        3. Registry resolution: Rejects unlisted tool names (default-deny).
        4. Permission check: Permits only READ_ONLY; denies ELEVATED, RESTRICTED, or unknown.
        5. Argument validation: Validates arguments against tool's Pydantic schema.
        6. Guarded execution: Bounded by timeout (max 5.0s).
        7. Output bounding: Enforces 16 KB output limit with UTF-8 safe boundary truncation.

        Note on cancellation and timeouts:
        asyncio.wait_for cancels the awaiting coroutine upon timeout. For tools performing
        cooperative async operations, cancellation is cleanly caught. For tools wrapping blocking
        synchronous processes, coroutine cancellation does not terminate an external worker thread;
        therefore tools must implement internal timeouts and child-process termination.
        """
        turn_tracker = tracker or TurnExecutionTracker()

        # Step 1: Sequential execution lock
        try:
            turn_tracker.start_execution()
        except ToolConcurrencyError as exc:
            return ToolResult(
                tool_name=tool_call.name,
                call_id=tool_call.call_id,
                success=False,
                output=str(exc),
                error_code=exc.error_code,
                execution_time_ms=0.0,
                truncated=False,
            )

        try:
            # Step 2: Turn limit validation
            try:
                turn_tracker.check_limits()
            except ToolLimitExceededError as exc:
                return ToolResult(
                    tool_name=tool_call.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=str(exc),
                    error_code=exc.error_code,
                    execution_time_ms=0.0,
                    truncated=False,
                )

            # Step 3: Tool resolution (Default-Deny)
            tool = self.registry.get_tool(tool_call.name)
            if tool is None:
                return ToolResult(
                    tool_name=tool_call.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=f"Tool '{tool_call.name}' is not registered. Default-deny policy enforced.",
                    error_code="TOOL_NOT_FOUND",
                    execution_time_ms=0.0,
                    truncated=False,
                )

            # Step 4: Permission & Risk-Level Check
            if not hasattr(tool, "risk_level") or not isinstance(tool.risk_level, RiskLevel):
                return ToolResult(
                    tool_name=tool.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=f"Tool '{tool.name}' has invalid or missing risk level. Execution denied.",
                    error_code="POLICY_UNKNOWN_DENIED",
                    execution_time_ms=0.0,
                    truncated=False,
                )

            if tool.risk_level == RiskLevel.ELEVATED:
                return ToolResult(
                    tool_name=tool.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=(
                        f"Tool '{tool.name}' is classified as ELEVATED. "
                        "Elevated operations are denied in Phase 1.3."
                    ),
                    error_code="POLICY_ELEVATED_DENIED",
                    execution_time_ms=0.0,
                    truncated=False,
                )

            if tool.risk_level == RiskLevel.RESTRICTED:
                return ToolResult(
                    tool_name=tool.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=(
                        f"Tool '{tool.name}' is classified as RESTRICTED. "
                        "Prohibited operation blocked permanently."
                    ),
                    error_code="POLICY_RESTRICTED_DENIED",
                    execution_time_ms=0.0,
                    truncated=False,
                )

            if tool.risk_level != RiskLevel.READ_ONLY:
                return ToolResult(
                    tool_name=tool.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=f"Tool '{tool.name}' has unapproved risk level. Execution denied.",
                    error_code="POLICY_VIOLATION",
                    execution_time_ms=0.0,
                    truncated=False,
                )

            # Step 5: Argument Schema Validation
            try:
                validated_args = tool.args_schema.model_validate(tool_call.arguments)
            except ValidationError as exc:
                err_details = "; ".join(f"{e['loc']}: {e['msg']}" for e in exc.errors())
                return ToolResult(
                    tool_name=tool.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=f"Invalid arguments for tool '{tool.name}': {err_details}",
                    error_code="ARGUMENT_VALIDATION_ERROR",
                    execution_time_ms=0.0,
                    truncated=False,
                )
            except Exception as exc:
                return ToolResult(
                    tool_name=tool.name,
                    call_id=tool_call.call_id,
                    success=False,
                    output=f"Argument parsing error for tool '{tool.name}': {type(exc).__name__}",
                    error_code="ARGUMENT_VALIDATION_ERROR",
                    execution_time_ms=0.0,
                    truncated=False,
                )

            # Record invocation against turn limit
            turn_tracker.increment_invocation()

            # Step 6: Guarded Execution with Timeout
            effective_timeout = min(
                tool.timeout_seconds if hasattr(tool, "timeout_seconds") else self.max_timeout_seconds,
                self.max_timeout_seconds,
            )

            start_time = time.perf_counter()
            try:
                raw_result = await asyncio.wait_for(
                    tool.run(validated_args, tool_call.call_id),
                    timeout=effective_timeout,
                )
                duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

                # Ensure result matches expected types
                output_str = raw_result.output if isinstance(raw_result.output, str) else str(raw_result.output)
                success = raw_result.success
                error_code = raw_result.error_code

            except TimeoutError:
                duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
                output_str = f"Tool '{tool.name}' timed out after {effective_timeout} seconds."
                success = False
                error_code = "EXECUTION_TIMEOUT"

            except asyncio.CancelledError:
                # Coroutine cancellation: cleanup and re-raise
                logger.warning("Tool execution for '%s' was cancelled.", tool.name)
                raise

            except Exception as exc:
                duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
                output_str = f"Tool execution error in '{tool.name}': {type(exc).__name__}"
                success = False
                error_code = "EXECUTION_ERROR"

            # Step 7: Output Bounding & UTF-8 Safe Truncation
            bounded_output, was_truncated = truncate_utf8_bytes(
                output_str,
                max_bytes=self.max_output_bytes,
                marker=TRUNCATION_MARKER,
            )

            return ToolResult(
                tool_name=tool.name,
                call_id=tool_call.call_id,
                success=success,
                output=bounded_output,
                error_code=error_code,
                execution_time_ms=duration_ms,
                truncated=was_truncated,
            )

        finally:
            turn_tracker.end_execution()

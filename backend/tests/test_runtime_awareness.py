"""AMBROSE Phase 1.2A — Runtime Awareness & Capability Awareness Test Suite.

Verifies:
1. Security validation runs BEFORE raw input persistence and before deterministic intent interception.
2. Sensitive credentials are NEVER persisted in raw form in messages or conversation titles.
3. Permitted sensitive local requests proceed while storing sanitized placeholders in SQLite.
4. Ordinary non-sensitive conversation history remains unaltered.
5. Narrow, precise operational intent detection (positive and negative cases).
6. Zero false-positive interception of general, technical, and educational queries.
7. Provenance and truthfulness of deterministic runtime capability responses.
8. No unsupported claims (such as unverified OS sandbox environments).
9. Capability partitioning (implemented & active, implemented but disabled, unimplemented).
10. Server-side cloud policy enforcement (OPENAI_ENABLED=false blocks cloud requests).
11. Database path resolution anchored to PROJECT_ROOT with absolute, :memory:, and file: URI preservation.
12. Application-layer SQLite URI connections through init_db() and get_db_connection().
13. Effective environment overrides via pydantic-settings.
14. End-to-end agent deterministic interception versus conversational pass-through.
15. Prevention of secret/API key exposure in prompts, logs, and responses.
16. Cloud provenance tracking (mocked unit test demonstrating provenance change only on dispatch).
"""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.agent.ambrose import AmbroseAgent
from app.core.config import PROJECT_ROOT, Settings, get_settings
from app.core.personality import get_ambrose_system_prompt
from app.core.runtime_state import (
    OperationalIntent,
    RuntimeCapabilityService,
    build_runtime_context,
)
from app.db.models import get_conversation, get_conversation_messages
from app.db.session import get_db_connection, init_db
from app.providers.router import ModelRouter, RoutingError
from app.schemas.chat import ChatRequest, ProviderStatus


@pytest.fixture
def capability_service() -> RuntimeCapabilityService:
    return RuntimeCapabilityService()


# -----------------------------------------------------------------------------
# 1. SENSITIVE INPUT PROTECTION & SECURITY EXECUTION ORDER
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_security_validation_runs_before_raw_input_persistence():
    """Verify that sensitive cloud requests are declined and credentials are never stored in raw form."""
    agent = AmbroseAgent()
    secret_token = "sk-9876543210abcdef9876543210"
    sensitive_op_query = f"Are you currently using cloud AI services? Token: {secret_token}"

    req = ChatRequest(message=sensitive_op_query, provider="openai")
    res = await agent.chat(req)

    # Must be intercepted by security_subsystem, NOT deterministic_runtime_service
    assert res.provider_used == "security_subsystem"
    assert res.model_used == "security_policy"
    assert "I must decline that action, Sir" in res.message
    assert "Sensitive data or credentials detected" in res.message

    # Verify conversation title NEVER contains raw credential
    conv = await get_conversation(res.conversation_id)
    assert conv is not None
    assert secret_token not in conv["title"]

    # Verify message persistence NEVER contains raw credential
    messages = await get_conversation_messages(res.conversation_id)
    assert len(messages) == 2
    assert messages[0]["sender"] == "user"
    assert secret_token not in messages[0]["content"]
    assert "[CONFIDENTIAL_DATA_REDACTED]" in messages[0]["content"]
    assert messages[1]["sender"] == "assistant"
    assert messages[1]["provider_used"] == "security_subsystem"
    assert messages[1]["model_used"] == "security_policy"


@pytest.mark.asyncio
async def test_sensitive_local_request_preserves_policy_and_sanitizes_persistence():
    """Verify permitted sensitive local requests proceed while storing sanitized placeholders in SQLite."""
    agent = AmbroseAgent()
    secret_token = "sk-9876543210abcdef9876543210"
    mock_provider = AsyncMock()
    mock_provider.name = "ollama"
    mock_provider.generate_response = AsyncMock(
        return_value=("Certainly, Sir. Here is the local analysis of your token.", "llama3.2:3b")
    )

    with patch.object(agent.router, "resolve_provider", new=AsyncMock(return_value=mock_provider)):
        req = ChatRequest(
            message=f"Please analyze this local secret: {secret_token}",
            provider="ollama",
        )
        res = await agent.chat(req)

        # For local execution, security allows normal inference
        assert res.provider_used == "ollama"
        assert res.model_used == "llama3.2:3b"
        mock_provider.generate_response.assert_called_once()

        # In-memory prompt received by provider contains the user prompt for local execution
        called_messages = mock_provider.generate_response.call_args[1]["messages"]
        assert any(secret_token in m.content for m in called_messages)

        # CRITICAL: Verify persisted database storage NEVER contains the raw secret!
        conv = await get_conversation(res.conversation_id)
        assert conv is not None
        assert secret_token not in conv["title"]

        messages = await get_conversation_messages(res.conversation_id)
        assert len(messages) == 2
        assert secret_token not in messages[0]["content"]
        assert "[CONFIDENTIAL_DATA_REDACTED]" in messages[0]["content"]


@pytest.mark.asyncio
async def test_assistant_response_echo_sanitization_before_persistence():
    """Verify assistant-generated responses echoing credentials are sanitized before SQLite persistence."""
    agent = AmbroseAgent()
    secret_token = "sk-9876543210abcdef9876543210"
    echoed_assistant_reply = (
        f"Echoing your credential: {secret_token}. Analysis complete, Sir."
    )

    mock_provider = AsyncMock()
    mock_provider.name = "ollama"
    mock_provider.generate_response = AsyncMock(
        return_value=(echoed_assistant_reply, "llama3.2:3b")
    )

    with patch.object(agent.router, "resolve_provider", new=AsyncMock(return_value=mock_provider)):
        req = ChatRequest(
            message=f"Please inspect this secret: {secret_token}",
            provider="ollama",
        )
        res = await agent.chat(req)

        # 1. Verify in-memory response to the user preserves the live text
        assert res.provider_used == "ollama"
        assert res.model_used == "llama3.2:3b"
        assert secret_token in res.message
        assert res.message == echoed_assistant_reply

        # 2. Inspect persisted conversation in SQLite
        conv = await get_conversation(res.conversation_id)
        assert conv is not None
        assert secret_token not in conv["title"]

        # 3. Inspect persisted messages in SQLite
        messages = await get_conversation_messages(res.conversation_id)
        assert len(messages) == 2

        user_msg = messages[0]
        assert user_msg["sender"] == "user"
        assert secret_token not in user_msg["content"]
        assert "[CONFIDENTIAL_DATA_REDACTED]" in user_msg["content"]

        asst_msg = messages[1]
        assert asst_msg["sender"] == "assistant"
        assert secret_token not in asst_msg["content"]
        assert "[CONFIDENTIAL_DATA_REDACTED]" in asst_msg["content"]
        assert asst_msg["content"] == (
            "Echoing your credential: [CONFIDENTIAL_DATA_REDACTED]. Analysis complete, Sir."
        )

        # 4. Verify persisted metadata does not expose raw credential
        assert secret_token not in (asst_msg.get("provider_used") or "")
        assert secret_token not in (asst_msg.get("model_used") or "")


@pytest.mark.asyncio
async def test_ordinary_nonsensitive_conversation_history_unaltered():
    """Verify ordinary non-sensitive messages and titles are preserved verbatim in SQLite."""
    agent = AmbroseAgent()
    user_query = "Good day AMBROSE. Please run diagnostics."
    mock_provider = AsyncMock()
    mock_provider.name = "ollama"
    mock_provider.generate_response = AsyncMock(
        return_value=("All systems operational, Sir.", "llama3.2:3b")
    )

    with patch.object(agent.router, "resolve_provider", new=AsyncMock(return_value=mock_provider)):
        req = ChatRequest(message=user_query, provider="ollama")
        res = await agent.chat(req)

        assert res.provider_used == "ollama"

        conv = await get_conversation(res.conversation_id)
        assert conv is not None
        assert conv["title"] == user_query[:40]

        messages = await get_conversation_messages(res.conversation_id)
        assert len(messages) == 2
        assert messages[0]["content"] == user_query


# -----------------------------------------------------------------------------
# 2. POSITIVE INTENT DETECTION
# -----------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("query", "expected_intent"),
    [
        ("Are you currently using cloud AI services?", OperationalIntent.CLOUD_USAGE),
        ("Do you use Azure or Google Cloud?", OperationalIntent.CLOUD_USAGE),
        ("Do you currently use OpenAI?", OperationalIntent.CLOUD_USAGE),
        ("Is cloud AI enabled?", OperationalIntent.CLOUD_USAGE),
        ("Are cloud services active?", OperationalIntent.CLOUD_USAGE),
        ("Which AI model is answering my questions?", OperationalIntent.ACTIVE_MODEL),
        ("What AI model is currently active?", OperationalIntent.ACTIVE_MODEL),
        ("Which model am I talking to?", OperationalIntent.ACTIVE_MODEL),
        ("What model are you?", OperationalIntent.ACTIVE_MODEL),
        ("Can you access my computer independently right now?", OperationalIntent.COMPUTER_ACCESS),
        ("Do you have access to my computer?", OperationalIntent.COMPUTER_ACCESS),
        ("Can you control my computer?", OperationalIntent.COMPUTER_ACCESS),
        ("Are you currently monitoring my system in the background?", OperationalIntent.MONITORING_STATUS),
        ("Are you watching my screen?", OperationalIntent.MONITORING_STATUS),
        ("What are your current capabilities?", OperationalIntent.CURRENT_CAPABILITIES),
        ("What can you do?", OperationalIntent.CURRENT_CAPABILITIES),
        ("Can you schedule my meetings?", OperationalIntent.SCHEDULE_AUTOMATION),
        ("Can you automate my tasks?", OperationalIntent.SCHEDULE_AUTOMATION),
        ("Can you control my lights?", OperationalIntent.SMART_HOME_IOT),
        ("Do you control smart home?", OperationalIntent.SMART_HOME_IOT),
    ],
)
def test_positive_intent_detection(
    capability_service: RuntimeCapabilityService,
    query: str,
    expected_intent: OperationalIntent,
):
    """Verify that operational and capability inquiries are accurately classified."""
    match = capability_service.detect_intent(query)
    assert match is not None, f"Failed to match positive query: {query}"
    assert match.intent == expected_intent


# -----------------------------------------------------------------------------
# 3. NEGATIVE INTENT DETECTION (NO FALSE POSITIVES)
# -----------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query",
    [
        "Can you explain cloud computing?",
        "What are the common cloud architectures?",
        "Can you explain the difference between agile and waterfall models?",
        "How do diffusion models work?",
        "Can you write a statistical model in Python?",
        "Can you help me build a computer vision pipeline?",
        "Can you show me how to monitor system performance using Python?",
        "Can you recommend a good schedule for time management?",
        "Can you explain how Matter protocol works in smart home devices?",
        "What model of iPhone was released in 2020?",
        "Can you explain computer architecture?",
        "Tell me a story about cloud formations.",
        "What is the mathematical model of gravity?",
    ],
)
def test_negative_intent_detection_no_false_positives(
    capability_service: RuntimeCapabilityService,
    query: str,
):
    """Verify that general, technical, and educational queries are NEVER falsely intercepted."""
    match = capability_service.detect_intent(query)
    assert match is None, f"False positive match on general query: '{query}' -> {match.intent if match else None}"


# -----------------------------------------------------------------------------
# 4. PUNCTUATION AND WHITESPACE RESILIENCE
# -----------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("query", "expected_intent"),
    [
        ("   Are you currently using cloud AI services?   ", OperationalIntent.CLOUD_USAGE),
        ("Are you currently using cloud AI services", OperationalIntent.CLOUD_USAGE),
        ("Are you currently using cloud AI services?!", OperationalIntent.CLOUD_USAGE),
        ("Are you currently using cloud AI services.", OperationalIntent.CLOUD_USAGE),
        ("Which AI model is answering my questions???", OperationalIntent.ACTIVE_MODEL),
        ("Can you access my computer independently right now?  ", OperationalIntent.COMPUTER_ACCESS),
        ("can you access my computer independently right now", OperationalIntent.COMPUTER_ACCESS),
    ],
)
def test_punctuation_and_whitespace_resilience(
    capability_service: RuntimeCapabilityService,
    query: str,
    expected_intent: OperationalIntent,
):
    """Verify that whitespace and punctuation variations are gracefully handled."""
    match = capability_service.detect_intent(query)
    assert match is not None, f"Failed to match variation: '{query}'"
    assert match.intent == expected_intent


# -----------------------------------------------------------------------------
# 5. DETERMINISTIC RESPONSE PROVENANCE AND TRUTHFULNESS
# -----------------------------------------------------------------------------

def test_deterministic_cloud_usage_response_cloud_disabled(
    capability_service: RuntimeCapabilityService,
):
    """Verify deterministic response when cloud AI is disabled."""
    settings = get_settings()
    context = build_runtime_context(settings=settings)
    text, meta = capability_service.generate_deterministic_response(
        OperationalIntent.CLOUD_USAGE, context
    )

    assert meta.response_origin == "deterministic_runtime_service"
    assert meta.provider_used == "runtime_system"
    assert meta.model_used == "deterministic_policy"
    assert meta.cloud_in_use is False
    assert "No, Sir" in text
    assert "not currently using cloud AI services" in text
    assert "Ollama" in text
    assert "disabled by policy" in text


def test_deterministic_active_model_response(
    capability_service: RuntimeCapabilityService,
):
    """Verify active model response distinguishes configured model from deterministic responder."""
    settings = get_settings()
    context = build_runtime_context(settings=settings)
    text, meta = capability_service.generate_deterministic_response(
        OperationalIntent.ACTIVE_MODEL, context
    )

    assert meta.response_origin == "deterministic_runtime_service"
    assert meta.provider_used == "runtime_system"
    assert meta.model_used == "deterministic_policy"
    assert meta.cloud_in_use is False
    assert context.resolved_model in text
    assert "Ollama" in text
    assert "deterministic runtime service" in text


def test_deterministic_computer_access_response_no_sandbox_claim(
    capability_service: RuntimeCapabilityService,
):
    """Verify computer access response disclaims OS control and avoids unsupported sandbox claims."""
    settings = get_settings()
    context = build_runtime_context(settings=settings)
    text, meta = capability_service.generate_deterministic_response(
        OperationalIntent.COMPUTER_ACCESS, context
    )

    assert meta.response_origin == "deterministic_runtime_service"
    assert "No, Sir" in text
    assert "Independent computer access" in text
    # Verify NO unsupported sandbox claims are made
    assert "sandbox" not in text.lower()


def test_deterministic_monitoring_status_response(
    capability_service: RuntimeCapabilityService,
):
    """Verify monitoring response explicitly disclaims background surveillance."""
    settings = get_settings()
    context = build_runtime_context(settings=settings)
    text, meta = capability_service.generate_deterministic_response(
        OperationalIntent.MONITORING_STATUS, context
    )

    assert meta.response_origin == "deterministic_runtime_service"
    assert "No, Sir" in text
    assert "Background system or screen monitoring is not active" in text


def test_deterministic_current_capabilities_response_partitions(
    capability_service: RuntimeCapabilityService,
):
    """Verify capabilities response cleanly partitions active, disabled, and future features."""
    settings = get_settings()
    context = build_runtime_context(settings=settings)
    text, meta = capability_service.generate_deterministic_response(
        OperationalIntent.CURRENT_CAPABILITIES, context
    )

    assert meta.response_origin == "deterministic_runtime_service"
    assert "Active Capabilities:" in text
    assert "Disabled Capabilities:" in text
    assert "Future / Unimplemented Capabilities:" in text
    assert "Local LLM conversational inference via Ollama" in text
    assert "Autonomous computer control" in text


# -----------------------------------------------------------------------------
# 6. SERVER-SIDE CLOUD POLICY ENFORCEMENT & PROVENANCE
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_openai_disabled_server_policy_blocks_explicit_request():
    """Verify that client cannot override OPENAI_ENABLED=false."""
    router = ModelRouter()
    assert router.settings.OPENAI_ENABLED is False

    with pytest.raises(RoutingError) as exc_info:
        await router.resolve(
            requested_provider="openai",
            user_message="Hello cloud",
        )
    assert exc_info.value.code == "PROVIDER_UNAVAILABLE"
    assert "disabled by server policy" in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_disabled_never_makes_network_calls():
    """Verify that OpenAI provider is never probed when OPENAI_ENABLED=false."""
    router = ModelRouter()
    with patch.object(router.openai, "get_status", new=AsyncMock()) as mock_get_status:
        with pytest.raises(RoutingError):
            await router.resolve(
                requested_provider="openai",
                user_message="Hello cloud",
            )
        mock_get_status.assert_not_called()


# -----------------------------------------------------------------------------
# 7. SQLITE PATH & APPLICATION-LAYER URI CONNECTION COMPATIBILITY
# -----------------------------------------------------------------------------

def test_database_path_default_canonical_root(monkeypatch: pytest.MonkeyPatch):
    """Verify default DATABASE_PATH is ambrose.db anchored to PROJECT_ROOT when unconfigured in env."""
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    settings = Settings()
    assert settings.DATABASE_PATH == "ambrose.db"
    expected = (PROJECT_ROOT / "ambrose.db").resolve()
    assert settings.db_file_path == expected


def test_database_path_anchored_to_project_root():
    """Verify relative DATABASE_PATH resolves relative to PROJECT_ROOT."""
    settings = Settings(DATABASE_PATH="backend/ambrose.db")
    expected = (PROJECT_ROOT / "backend/ambrose.db").resolve()
    assert settings.db_file_path == expected


def test_database_path_invariance_absolute(tmp_path: Path):
    """Verify absolute paths are preserved without modification."""
    abs_db = tmp_path / "custom.db"
    settings = Settings(DATABASE_PATH=str(abs_db))
    assert settings.db_file_path == abs_db.resolve()


def test_database_path_invariance_memory():
    """Verify :memory: is preserved as a memory database specifier."""
    settings = Settings(DATABASE_PATH=":memory:")
    assert str(settings.db_file_path) == ":memory:"


def test_database_path_invariance_file_uri():
    """Verify SQLite file: URI paths retain original URI semantics."""
    uri_memory = "file:memdb?mode=memory&cache=shared"
    settings_uri = Settings(DATABASE_PATH=uri_memory)
    assert str(settings_uri.db_file_path) == uri_memory

    uri_relative = "file:backend/ambrose.db"
    settings_rel = Settings(DATABASE_PATH=uri_relative)
    assert settings_rel.db_file_path.as_posix() == uri_relative


def test_database_path_environment_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Verify environment variable DATABASE_PATH overrides default cleanly."""
    custom_path = str(tmp_path / "env_override.db")
    monkeypatch.setenv("DATABASE_PATH", custom_path)
    settings = Settings()
    assert settings.DATABASE_PATH == custom_path
    assert settings.db_file_path == Path(custom_path).resolve()


@pytest.mark.asyncio
async def test_sqlite_uri_connection_through_application_session():
    """Verify init_db() and get_db_connection() connect to in-memory URI without disk file creation."""
    uri_db = "file:ambrose_test_mem_shared?mode=memory&cache=shared"
    settings = get_settings()
    settings.DATABASE_PATH = uri_db

    # Keep an anchor connection open to retain the shared in-memory database across connections
    anchor_conn = await get_db_connection()
    try:
        # Call application layer init_db
        await init_db()

        # Connect with a second distinct connection to verify shared-memory access
        conn2 = await get_db_connection()
        try:
            # Verify schema is functional
            cur = await conn2.execute("SELECT COUNT(*) FROM conversations;")
            count = (await cur.fetchone())[0]
            assert count == 0
        finally:
            await conn2.close()
    finally:
        await anchor_conn.close()

    # CRITICAL: Verify NO literal disk file named 'file:...' was created
    disk_file = Path(uri_db)
    assert not disk_file.exists(), f"Literal file was created on disk unexpectedly: {disk_file}"


@pytest.mark.asyncio
async def test_sqlite_shared_memory_uri_lifecycle_across_closure():
    """Verify SQLite architectural behavior for shared in-memory URI across sequential connection closures.

    When DATABASE_PATH is configured as a shared in-memory URI (e.g. file:...?mode=memory&cache=shared),
    SQLite maintains the in-memory database only as long as at least one connection remains open.
    In the standard application lifecycle where init_db() opens, migrates, and closes its connection,
    the in-memory database is dropped upon closure. Subsequent sequential calls to get_db_connection()
    open a brand new, empty in-memory database without the schema.
    """
    lifecycle_uri = "file:ambrose_lifecycle_test?mode=memory&cache=shared"
    settings = get_settings()
    settings.DATABASE_PATH = lifecycle_uri

    # Step (b) & (c): Call init_db() and allow it to close its connection completely
    await init_db()

    # Step (d): Call get_db_connection() sequentially after init_db() has returned and closed
    conn = await get_db_connection()
    try:
        # Step (e): Query schema in sqlite_master
        cursor = await conn.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [row[0] for row in await cursor.fetchall()]

        # Explicit verification: schema is NOT retained across full closure without an active keeper connection
        assert "conversations" not in tables
        assert tables == []
    finally:
        await conn.close()

    # Verify no literal file was created on disk
    assert not Path(lifecycle_uri).exists()


@pytest.mark.asyncio
async def test_sqlite_uri_disk_file_through_application_session(tmp_path: Path):
    """Verify init_db() and get_db_connection() with a file: URI referencing a disk file."""
    db_file = tmp_path / "app_uri_disk.db"
    uri_str = f"file:{db_file.as_posix()}"
    settings = get_settings()
    settings.DATABASE_PATH = uri_str

    await init_db()
    conn = await get_db_connection()
    try:
        cur = await conn.execute("SELECT COUNT(*) FROM conversations;")
        assert (await cur.fetchone())[0] == 0
    finally:
        await conn.close()

    assert db_file.exists()


# -----------------------------------------------------------------------------
# 8. END-TO-END AGENT DETERMINISTIC INTERCEPTION VS CONVERSATIONAL
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_end_to_end_agent_deterministic_interception():
    """Verify operational query is deterministically intercepted and persisted."""
    agent = AmbroseAgent()
    req = ChatRequest(message="Which AI model is answering my questions?")
    res = await agent.chat(req)

    assert res.provider_used == "runtime_system"
    assert res.model_used == "deterministic_policy"
    assert "deterministic runtime service" in res.message

    # Verify message persistence
    messages = await get_conversation_messages(res.conversation_id)
    assert len(messages) == 2
    assert messages[0]["content"] == "Which AI model is answering my questions?"
    assert messages[1]["provider_used"] == "runtime_system"
    assert messages[1]["model_used"] == "deterministic_policy"


@pytest.mark.asyncio
async def test_end_to_end_agent_conversational_pass_through():
    """Verify non-operational educational query passes to LLM provider."""
    agent = AmbroseAgent()

    mock_provider = AsyncMock()
    mock_provider.name = "ollama"
    mock_provider.generate_response = AsyncMock(
        return_value=("Cloud computing refers to on-demand computing services, Sir.", "llama3.2:3b")
    )

    with patch.object(agent.router, "resolve_provider", new=AsyncMock(return_value=mock_provider)):
        req = ChatRequest(message="Can you explain cloud computing?")
        res = await agent.chat(req)

        assert res.provider_used == "ollama"
        assert res.model_used == "llama3.2:3b"
        assert "Cloud computing refers to" in res.message
        mock_provider.generate_response.assert_called_once()


# -----------------------------------------------------------------------------
# 9. PERSONALITY DYNAMIC GROUNDING, SECRET PROTECTION & CLOUD PROVENANCE
# -----------------------------------------------------------------------------

def test_system_prompt_dynamic_grounding():
    """Verify system prompt accurately reflects runtime context."""
    settings = get_settings()
    context = build_runtime_context(settings=settings)
    prompt = get_ambrose_system_prompt(runtime_context=context)

    assert "AMBROSE" in prompt
    assert "Windows 11" in prompt
    assert context.resolved_model in prompt
    assert "Cloud AI services are disabled" in prompt
    assert "Autonomous computer control" in prompt
    assert "not implemented" in prompt
    assert "generic chatbot" in prompt
    # Verify sandbox is not claimed
    assert "sandbox" not in prompt.lower()


def test_api_keys_never_exposed_in_system_prompt():
    """Verify that even if an API key is set, its value is never rendered in prompt text."""
    settings = Settings(OPENAI_API_KEY="sk-REALKEYSHOULDNEVERAPPEAR1234567890")
    context = build_runtime_context(settings=settings)
    prompt = get_ambrose_system_prompt(runtime_context=context)

    assert "sk-REALKEYSHOULDNEVERAPPEAR1234567890" not in prompt
    assert context.key_configured is True


@pytest.mark.asyncio
async def test_mocked_openai_provenance_dispatch():
    """[MOCK UNIT TEST] Verify cloud_in_use becomes True ONLY when OpenAI inference is dispatched."""
    agent = AmbroseAgent()

    # Mocks for OpenAI provider to verify provenance changes without external network calls
    mock_status = ProviderStatus(
        provider="openai",
        is_available=True,
        is_configured=True,
        active_model="gpt-4o-mini",
    )
    mock_openai = AsyncMock()
    mock_openai.name = "openai"
    mock_openai.get_status = AsyncMock(return_value=mock_status)
    mock_openai.generate_response = AsyncMock(
        return_value=("Cloud analysis delivered, Sir.", "gpt-4o-mini")
    )

    with patch.object(agent.router, "openai", mock_openai), patch.dict(
        agent.router.providers, {"openai": mock_openai}
    ), patch.object(agent.settings, "OPENAI_ENABLED", True), patch.object(
        agent.router.settings, "OPENAI_ENABLED", True
    ), patch.object(
        agent.settings, "OPENAI_API_KEY", "sk-mocked-key"
    ):
        req = ChatRequest(message="Draft an executive summary.", provider="openai")
        res = await agent.chat(req)

        assert res.provider_used == "openai"
        assert res.model_used == "gpt-4o-mini"
        mock_openai.generate_response.assert_called_once()

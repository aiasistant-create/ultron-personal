"""Personality and Identity Directives Tests."""

from app.core.personality import DEFAULT_GREETING, TAGLINE, get_ambrose_system_prompt


def test_ambrose_greeting():
    """Verify default greeting matches the specified identity."""
    assert DEFAULT_GREETING == "Good morning, Sir. AMBROSE is online. How may I assist you today?"
    assert TAGLINE == "Your Personal Intelligence."


def test_ambrose_system_prompt_identity():
    """Verify system prompt contains core identity traits."""
    prompt = get_ambrose_system_prompt()
    assert "AMBROSE" in prompt
    assert "JARVIS" in prompt
    assert "Sir" in prompt
    assert "gentleman" in prompt
    assert "Security Consciousness" in prompt
    assert "generic chatbot" in prompt

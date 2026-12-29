"""Security Boundaries and Sensitive Data Sanitization Tests."""

import pytest

from app.core.security import (
    SecurityViolation,
    contains_sensitive_data,
    sanitize_for_logging,
    validate_operation_allowed,
)


def test_sensitive_data_detection():
    """Ensure sensitive tokens and secrets are reliably caught."""
    assert contains_sensitive_data("Here is my secret: sk-abcdef1234567890abcdef1234567890")
    assert contains_sensitive_data("password = supersecretpassword123")
    assert contains_sensitive_data("api_key: 123456789abcdef")
    assert contains_sensitive_data("bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.xyz")
    assert not contains_sensitive_data("Good morning AMBROSE, what is the weather today?")
    assert not contains_sensitive_data("Help me write a Python function to sort a list.")


def test_restricted_operations_blocked():
    """Verify Phase 1 blocked operations raise SecurityViolation."""
    blocked = ["shell_exec", "delete_file", "remote_exec", "self_modify", "install_software", "credential_access"]
    for op in blocked:
        with pytest.raises(SecurityViolation):
            validate_operation_allowed(op)


def test_logging_sanitization():
    """Verify secrets are redacted in log strings."""
    raw = "User provided sk-1234567890abcdef1234567890 for testing"
    sanitized = sanitize_for_logging(raw)
    assert "sk-" not in sanitized
    assert "[REDACTED_SECRET]" in sanitized

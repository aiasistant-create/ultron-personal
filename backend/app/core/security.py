"""Security, Privacy, and Execution Boundaries for AMBROSE (Phase 1).

Enforces:
- Local privacy boundaries: sensitive data must never be transmitted to cloud providers.
- Phase 1 prohibitions:
  - No arbitrary shell execution
  - No unrestricted Windows control
  - No autonomous file deletion
  - No SSH or remote machine execution
  - No self-modifying code
  - No unapproved software installation
  - No autonomous access to credentials
"""

import logging
import re

logger = logging.getLogger("ambrose.security")

# Regex patterns identifying potentially sensitive or secret user data
SENSITIVE_PATTERNS = [
    re.compile(r"sk-[a-zA-Z0-9_-]{20,}", re.IGNORECASE),  # API keys
    re.compile(r"(?:api[_-]?key|secret[_-]?key|token|password|passwd|pwd)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"bearer\s+[a-zA-Z0-9_\-\.]{20,}", re.IGNORECASE),
    re.compile(r"-----BEGIN (?:RSA|OPENSSH|EC|DSA|PRIVATE) KEY-----"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # SSN pattern
]


def contains_sensitive_data(text: str) -> bool:
    """Check whether a text snippet contains sensitive credentials or secrets."""
    for pattern in SENSITIVE_PATTERNS:
        if pattern.search(text):
            return True
    return False


class SecurityViolation(Exception):
    """Raised when an operation breaches security boundaries."""

    def __init__(self, message: str, code: str = "SECURITY_VIOLATION"):
        super().__init__(message)
        self.code = code


def validate_operation_allowed(operation_name: str) -> None:
    """Validate that an operation is permitted under Phase 1 security restrictions."""
    blocked_operations = {
        "shell_exec": "Arbitrary shell execution is disabled in Phase 1.",
        "delete_file": "Autonomous file deletion is disabled in Phase 1.",
        "remote_exec": "SSH and remote machine execution are disabled in Phase 1.",
        "self_modify": "Self-modifying code is strictly forbidden.",
        "install_software": "Autonomous software installation requires explicit owner consent.",
        "credential_access": "Autonomous access to Windows credential stores is disabled.",
    }

    if operation_name in blocked_operations:
        reason = blocked_operations[operation_name]
        logger.warning("Blocked restricted operation: %s - %s", operation_name, reason)
        raise SecurityViolation(reason, code="OPERATION_FORBIDDEN")


def sanitize_for_logging(text: str) -> str:
    """Mask potential secrets and credentials in logs."""
    sanitized = text
    for pattern in SENSITIVE_PATTERNS:
        sanitized = pattern.sub("[REDACTED_SECRET]", sanitized)
    return sanitized


def sanitize_sensitive_content(text: str, placeholder: str = "[CONFIDENTIAL_DATA_REDACTED]") -> str:
    """Mask or redact sensitive credentials and secrets for persistent storage.

    Falls back to generic placeholder if incomplete redaction is detected.
    """
    if not contains_sensitive_data(text):
        return text
    sanitized = text
    for pattern in SENSITIVE_PATTERNS:
        sanitized = pattern.sub(placeholder, sanitized)
    if contains_sensitive_data(sanitized):
        return placeholder
    return sanitized

"""Single-User Access Passcode Guard for Cloud Deployment.

When APP_ACCESS_KEY is empty (local development and unit tests), requests pass through.
When APP_ACCESS_KEY is configured, protected endpoints require the matching
`X-Access-Key` header checked in constant time.
"""

import secrets

from fastapi import Header, HTTPException

from app.core.config import get_settings


async def require_access_key(
    x_access_key: str | None = Header(default=None, alias="X-Access-Key"),
) -> None:
    """Validate personal cloud passcode when APP_ACCESS_KEY is configured."""
    expected = get_settings().APP_ACCESS_KEY.strip()
    if not expected:
        return
    if not x_access_key or not secrets.compare_digest(x_access_key.strip(), expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing personal access passcode (X-Access-Key).",
        )

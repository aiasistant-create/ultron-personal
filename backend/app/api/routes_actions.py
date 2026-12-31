"""Optional Confirmation-Gated SMTP Email Dispatch Endpoint."""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth import require_access_key
from app.core.config import get_settings
from app.core.security import contains_sensitive_data

logger = logging.getLogger("ambrose.api.actions")

router = APIRouter(
    prefix="/api/actions",
    tags=["Confirmed Actions"],
)


class EmailDispatchRequest(BaseModel):
    """Confirmed email send payload."""

    to_email: str = Field(..., min_length=5, max_length=120)
    subject: str = Field(..., min_length=1, max_length=150)
    body: str = Field(..., min_length=1, max_length=4000)


def _send_smtp_sync(host: str, port: int, user: str, app_pass: str, to_addr: str, subj: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = user
    msg["To"] = to_addr
    msg["Subject"] = subj
    msg.set_content(body)
    with smtplib.SMTP_SSL(host, port, timeout=15) as server:
        server.login(user, app_pass)
        server.send_message(msg)


@router.post("/send-email", dependencies=[Depends(require_access_key)])
async def dispatch_confirmed_email(request: EmailDispatchRequest) -> dict[str, object]:
    """Send an explicitly confirmed email via configured Gmail/SMTP credentials."""
    settings = get_settings()
    user = (settings.SMTP_USER or "").strip()
    app_pass = (settings.SMTP_APP_PASSWORD or "").strip()
    if not user or not app_pass:
        raise HTTPException(
            status_code=503,
            detail="SMTP_USER or SMTP_APP_PASSWORD is not configured on the server.",
        )
    if contains_sensitive_data(request.subject) or contains_sensitive_data(request.body):
        raise HTTPException(status_code=400, detail="Sensitive secrets are blocked from email bodies.")

    try:
        await asyncio.to_thread(
            _send_smtp_sync,
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            user,
            app_pass,
            request.to_email.strip(),
            request.subject.strip(),
            request.body.strip(),
        )
    except Exception as exc:
        logger.warning("SMTP send failure: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Failed sending email via SMTP.") from exc

    return {"sent": True, "to_email": request.to_email.strip()}

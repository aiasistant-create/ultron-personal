"""SSRF-Guarded Public HTTPS Webpage Reader Tool (Read-Only)."""

import ipaddress
import json
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

HEADERS = {"User-Agent": "AMBROSE-Personal-Assistant/0.1 (contact@ultron.local)"}


class _TextExtractor(HTMLParser):
    """Extract readable text and page title while skipping script/style/svg blocks."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"}:
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        cleaned = " ".join(data.split())
        if not cleaned:
            return
        if self._in_title:
            self.title_parts.append(cleaned)
        elif self._skip_depth == 0:
            self.text_parts.append(cleaned)


def _check_public_https_url(raw_url: str, resolve_dns: bool = True) -> tuple[bool, str | None]:
    """Validate public HTTPS URL and distinguish unsafe IPs from DNS resolution failures."""
    if not raw_url or len(raw_url) > 500:
        return False, "UNSAFE_URL"
    try:
        parsed = urlparse(raw_url.strip())
    except ValueError:
        return False, "UNSAFE_URL"
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False, "UNSAFE_URL"
    host = parsed.hostname.lower().strip(".")
    if host in {"localhost"} or host.endswith(".local") or host.endswith(".internal"):
        return False, "UNSAFE_URL"
    try:
        ip = ipaddress.ip_address(host)
        safe = not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast)
        return (True, None) if safe else (False, "UNSAFE_URL")
    except ValueError:
        if "." not in host:
            return False, "UNSAFE_URL"

    if not resolve_dns:
        return True, None
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False, "DOMAIN_UNREACHABLE"
    if not infos:
        return False, "DOMAIN_UNREACHABLE"
    for info in infos:
        addr = info[4][0]
        try:
            resolved_ip = ipaddress.ip_address(addr.split("%", 1)[0])
        except ValueError:
            return False, "UNSAFE_URL"
        if (
            resolved_ip.is_private
            or resolved_ip.is_loopback
            or resolved_ip.is_link_local
            or resolved_ip.is_reserved
            or resolved_ip.is_multicast
        ):
            return False, "UNSAFE_URL"
    return True, None


def _is_public_https_url(raw_url: str, resolve_dns: bool = True) -> bool:
    """Backward-compatible boolean wrapper for public HTTPS SSRF checks."""
    ok, _ = _check_public_https_url(raw_url, resolve_dns=resolve_dns)
    return ok


class WebpageReadArgs(BaseModel):
    """Arguments for reading a public HTTPS webpage."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=10, max_length=500, description="Public https:// URL to read.")


class ReadWebpageTool(BaseTool):
    """Fetch and extract readable article text from a public HTTPS webpage."""

    name = "read_webpage"
    description = (
        "Read and extract readable text from a public https:// webpage or article URL "
        "so ULTRON can summarize or answer questions about it."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = WebpageReadArgs
    timeout_seconds = 6.0

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        target = args.url.strip()
        is_ok, err_code = _check_public_https_url(target, resolve_dns=True)
        if not is_ok:
            msg = (
                "Could not resolve domain name (DNS lookup failed). Please check the URL spelling."
                if err_code == "DOMAIN_UNREACHABLE"
                else "Blocked unsafe URL. Only public https:// webpages are allowed."
            )
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=msg,
                error_code=err_code or "UNSAFE_URL",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        try:
            async with httpx.AsyncClient(
                timeout=4.5,
                headers=HEADERS,
                follow_redirects=False,
            ) as client:
                current_url = target
                res: httpx.Response | None = None
                for _ in range(3):
                    res = await client.get(current_url)
                    if res.is_redirect and "location" in res.headers:
                        nxt = urljoin(current_url, res.headers["location"])
                        if not _is_public_https_url(nxt, resolve_dns=True):
                            return ToolResult(
                                tool_name=self.name,
                                call_id=call_id,
                                success=False,
                                output="Blocked unsafe redirect destination.",
                                error_code="UNSAFE_URL",
                                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
                            )
                        current_url = nxt
                        continue
                    break
        except httpx.HTTPError as exc:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Could not fetch webpage ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        assert res is not None
        if res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Webpage returned HTTP {res.status_code}.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        parser = _TextExtractor()
        parser.feed(res.text[:250_000])
        title = " ".join(parser.title_parts).strip()
        text = " ".join(parser.text_parts).strip()
        payload = {
            "url": current_url,
            "title": title or current_url,
            "content": text[:5000],
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )

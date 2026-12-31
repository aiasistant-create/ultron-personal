"""Tests for ULTRON Step 3 built-in tools, Gemini schema conversion, and memory/task APIs."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.providers.gemini_provider import _format_gemini_declarations, _sanitize_gemini_schema
from app.tools.base import RiskLevel, ToolCall
from app.tools.builtin import build_default_tool_registry
from app.tools.builtin.calendar_tool import parse_ical_events
from app.tools.dispatcher import ToolDispatcher, TurnExecutionTracker


def test_builtin_registry_all_read_only():
    registry = build_default_tool_registry()
    tools = registry.list_tools()
    names = {t.name for t in tools}
    assert {
        "get_daily_briefing",
        "get_stock_quote",
        "get_weather",
        "get_currency_rate",
        "get_news_headlines",
        "search_knowledge",
        "define_word",
        "generate_image",
        "generate_video",
        "generate_qr_code",
        "convert_timezone",
        "read_webpage",
        "open_web_url",
        "send_email",
        "create_calendar_event",
        "control_desktop_media",
        "launch_desktop_app",
        "request_app_install",
        "create_document",
        "desktop_system_action",
        "list_user_memories",
        "save_user_memory",
        "list_user_tasks",
        "add_user_task",
        "complete_user_task",
        "get_youtube_channel_stats",
        "get_calendar_events",
    }.issubset(names)
    assert all(t.risk_level == RiskLevel.READ_ONLY for t in tools)


def test_gemini_schema_sanitization():
    raw = {
        "title": "StockQuoteArgs",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "symbol": {
                "title": "Symbol",
                "type": "string",
                "minLength": 1,
                "description": "Ticker",
            }
        },
        "required": ["symbol"],
    }
    cleaned = _sanitize_gemini_schema(raw)
    assert cleaned["type"] == "OBJECT"
    assert "title" not in cleaned
    assert "additionalProperties" not in cleaned
    assert cleaned["properties"]["symbol"]["type"] == "STRING"
    assert "title" not in cleaned["properties"]["symbol"]
    assert "minLength" not in cleaned["properties"]["symbol"]

    decls = _format_gemini_declarations(build_default_tool_registry())
    assert len(decls) == 27
    assert any(d["name"] == "get_stock_quote" and "parameters" in d for d in decls)


@pytest.mark.asyncio
async def test_daily_briefing_tool_via_dispatcher(async_client):
    await async_client.post("/api/memory", json={"key": "language", "value": "Hinglish"})
    await async_client.post("/api/tasks", json={"title": "Record Ultron demo"})

    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)
    res = await dispatcher.dispatch(
        ToolCall(call_id="c1", name="get_daily_briefing", arguments={}, provider="gemini"),
        tracker=TurnExecutionTracker(),
    )
    assert res.success is True
    data = json.loads(res.output)
    assert data["pending_tasks_count"] == 1
    assert "Record Ultron demo" in data["pending_tasks"]
    assert data["memory_facts"]["language"] == "Hinglish"


@pytest.mark.asyncio
async def test_stock_quote_tool_mocked_and_invalid_symbol():
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    bad = await dispatcher.dispatch(
        ToolCall(call_id="c-bad", name="get_stock_quote", arguments={"symbol": "NVDA;DROP"}, provider="gemini"),
        tracker=TurnExecutionTracker(),
    )
    assert bad.success is False
    assert bad.error_code == "INVALID_SYMBOL"

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": "NVDA",
                        "shortName": "NVIDIA Corp",
                        "currency": "USD",
                        "regularMarketPrice": 150.0,
                        "chartPreviousClose": 145.0,
                        "regularMarketDayHigh": 152.0,
                        "regularMarketDayLow": 146.0,
                    }
                }
            ]
        }
    }
    mock_client = AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = False

    with patch("app.tools.builtin.stocks_tool.httpx.AsyncClient", return_value=mock_client):
        ok = await dispatcher.dispatch(
            ToolCall(call_id="c-ok", name="get_stock_quote", arguments={"symbol": "nvda"}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert ok.success is True
    payload = json.loads(ok.output)
    assert payload["symbol"] == "NVDA"
    assert payload["price"] == 150.0
    assert payload["change"] == 5.0
    assert "not financial advice" in payload["disclaimer"].lower()


@pytest.mark.asyncio
async def test_youtube_and_calendar_graceful_when_unconfigured():
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    yt = await dispatcher.dispatch(
        ToolCall(call_id="yt1", name="get_youtube_channel_stats", arguments={}, provider="gemini"),
        tracker=TurnExecutionTracker(),
    )
    assert yt.success is False
    assert yt.error_code == "NOT_CONFIGURED"

    cal = await dispatcher.dispatch(
        ToolCall(call_id="cal1", name="get_calendar_events", arguments={}, provider="gemini"),
        tracker=TurnExecutionTracker(),
    )
    assert cal.success is False
    assert cal.error_code == "NOT_CONFIGURED"


def test_parse_ical_events_filters_upcoming():
    now_utc = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
    tomorrow = (now_utc + timedelta(days=1)).strftime("%Y%m%dT143000Z")
    next_year = (now_utc + timedelta(days=90)).strftime("%Y%m%dT100000Z")
    sample = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "BEGIN:VEVENT",
            f"DTSTART:{tomorrow}",
            "SUMMARY:Design Review",
            "LOCATION:Meet",
            "END:VEVENT",
            "BEGIN:VEVENT",
            f"DTSTART:{next_year}",
            "SUMMARY:Far Future Event",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )
    parsed = parse_ical_events(sample, now_utc=now_utc, days_ahead=7)
    assert len(parsed) == 1
    assert parsed[0]["summary"] == "Design Review"
    assert parsed[0]["location"] == "Meet"


@pytest.mark.asyncio
async def test_memory_and_tasks_api_crud_and_secret_block(async_client):
    # Secret rejected from memory
    bad_mem = await async_client.post(
        "/api/memory",
        json={"key": "api", "value": "sk-1234567890abcdefghijklmnop"},
    )
    assert bad_mem.status_code == 400

    # Normal memory CRUD
    save_res = await async_client.post("/api/memory", json={"key": "City", "value": "Pune"})
    assert save_res.status_code == 200
    assert save_res.json()["key"] == "city"

    list_res = await async_client.get("/api/memory")
    assert len(list_res.json()) == 1

    del_res = await async_client.delete("/api/memory/city")
    assert del_res.status_code == 200

    # Secret rejected from tasks
    bad_task = await async_client.post(
        "/api/tasks",
        json={"title": "password=supersecret123"},
    )
    assert bad_task.status_code == 400

    # Normal task CRUD
    t_res = await async_client.post("/api/tasks", json={"title": "Ship Ultron Step 3"})
    assert t_res.status_code == 200
    tid = t_res.json()["id"]

    patch_res = await async_client.patch(f"/api/tasks/{tid}", json={"done": True})
    assert patch_res.status_code == 200
    assert patch_res.json()["done"] is True

    del_t = await async_client.delete(f"/api/tasks/{tid}")
    assert del_t.status_code == 200


def test_cloud_config_cors_and_postgres_detection(monkeypatch: pytest.MonkeyPatch):
    from app.core.config import Settings, get_settings
    from app.db.session import _normalize_postgres_dsn, is_postgres_enabled

    s = Settings(FRONTEND_URL="https://ultron-ai.vercel.app/")
    assert "https://ultron-ai.vercel.app" in s.effective_cors_origins

    normalized = _normalize_postgres_dsn(
        "postgres://u:p@ep-example.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert normalized.startswith("postgresql://u:p@")
    assert "sslmode=require" in normalized
    assert "channel_binding" not in normalized

    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@host/db")
    try:
        assert is_postgres_enabled() is True
    finally:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_voice_stt_endpoint_validation_and_mocked_transcription(async_client):
    import base64

    from app.core.config import get_settings

    # Reject unsupported mime type
    bad_mime = await async_client.post(
        "/api/voice/stt",
        json={"audio_base64": base64.b64encode(b"0" * 100).decode("ascii"), "mime_type": "text/plain"},
    )
    assert bad_mime.status_code == 400

    # Mock Gemini transcription
    settings = get_settings()
    settings.GEMINI_ENABLED = True
    settings.GEMINI_API_KEY = "test-key"
    try:
        with patch(
            "app.api.routes_voice.GeminiProvider.transcribe_audio",
            new=AsyncMock(return_value="Hey Ultron give me daily briefing"),
        ):
            ok = await async_client.post(
                "/api/voice/stt",
                json={"audio_base64": base64.b64encode(b"0" * 120).decode("ascii"), "mime_type": "audio/webm"},
            )
        assert ok.status_code == 200
        assert ok.json()["transcript"] == "Hey Ultron give me daily briefing"
    finally:
        settings.GEMINI_ENABLED = False
        settings.GEMINI_API_KEY = None


@pytest.mark.asyncio
async def test_stock_quote_falls_back_to_cnbc_on_yahoo_429():
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    yahoo_429 = MagicMock()
    yahoo_429.status_code = 429

    cnbc_ok = MagicMock()
    cnbc_ok.status_code = 200
    cnbc_ok.json.return_value = {
        "FormattedQuoteResult": {
            "FormattedQuote": [
                {
                    "code": 0,
                    "symbol": "RELIANCE-IN",
                    "name": "Reliance Industries Limited",
                    "exchange": "National Stock Exchange of India",
                    "currencyCode": "INR",
                    "last": "1,221.00",
                    "previous_day_closing": "1,230.40",
                    "change": "-9.40",
                    "change_pct": "-0.76%",
                    "high": "1,231.00",
                    "low": "1,212.80",
                }
            ]
        }
    }

    mock_client = AsyncMock()
    mock_client.get.side_effect = [yahoo_429, cnbc_ok]
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = False

    with patch("app.tools.builtin.stocks_tool.httpx.AsyncClient", return_value=mock_client):
        res = await dispatcher.dispatch(
            ToolCall(call_id="c-fb", name="get_stock_quote", arguments={"symbol": "reliance.ns"}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert res.success is True
    data = json.loads(res.output)
    assert data["symbol"] == "RELIANCE.NS"
    assert data["price"] == 1221.0
    assert data["currency"] == "INR"
    assert data["change"] == -9.4


@pytest.mark.asyncio
async def test_ping_endpoint_lightweight(async_client):
    res = await async_client.get("/api/ping")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_weather_currency_and_news_tools_mocked():
    from app.tools.builtin.news_tool import parse_rss_headlines

    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    # 1. Weather tool (Open-Meteo geocoding + forecast)
    geo_res = MagicMock()
    geo_res.status_code = 200
    geo_res.json.return_value = {
        "results": [{"name": "Pune", "admin1": "Maharashtra", "country": "India", "latitude": 18.52, "longitude": 73.85}]
    }
    wx_res = MagicMock()
    wx_res.status_code = 200
    wx_res.json.return_value = {
        "current": {
            "temperature_2m": 31.5,
            "apparent_temperature": 31.0,
            "relative_humidity_2m": 30,
            "wind_speed_10m": 6.2,
            "weather_code": 1,
            "time": "2026-12-30T15:00",
        }
    }
    mock_wx_client = AsyncMock()
    mock_wx_client.get.side_effect = [geo_res, wx_res]
    mock_wx_client.__aenter__.return_value = mock_wx_client
    mock_wx_client.__aexit__.return_value = False

    with patch("app.tools.builtin.weather_tool.httpx.AsyncClient", return_value=mock_wx_client):
        w_out = await dispatcher.dispatch(
            ToolCall(call_id="w1", name="get_weather", arguments={"city": "Pune"}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert w_out.success is True
    w_data = json.loads(w_out.output)
    assert w_data["city"] == "Pune"
    assert w_data["temperature_c"] == 31.5
    assert w_data["condition"] == "Mainly clear"

    # 2. Currency tool (open.er-api.com)
    fx_res = MagicMock()
    fx_res.status_code = 200
    fx_res.json.return_value = {"rates": {"INR": 93.5}, "time_last_update_utc": "Wed, 30 Dec 2026"}
    mock_fx_client = AsyncMock()
    mock_fx_client.get.return_value = fx_res
    mock_fx_client.__aenter__.return_value = mock_fx_client
    mock_fx_client.__aexit__.return_value = False

    with patch("app.tools.builtin.currency_tool.httpx.AsyncClient", return_value=mock_fx_client):
        c_out = await dispatcher.dispatch(
            ToolCall(
                call_id="fx1",
                name="get_currency_rate",
                arguments={"base_currency": "usd", "target_currency": "inr", "amount": 10},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
    assert c_out.success is True
    c_data = json.loads(c_out.output)
    assert c_data["converted_amount"] == 935.0

    # 3. News RSS parser + DTD safety check
    assert parse_rss_headlines("<!DOCTYPE foo><rss></rss>") == []
    rss_xml = (
        "<rss><channel>"
        "<item><title>AI Breakthrough</title><source>TechDaily</source><pubDate>Today</pubDate></item>"
        "</channel></rss>"
    )
    news_res = MagicMock()
    news_res.status_code = 200
    news_res.text = rss_xml
    mock_news_client = AsyncMock()
    mock_news_client.get.return_value = news_res
    mock_news_client.__aenter__.return_value = mock_news_client
    mock_news_client.__aexit__.return_value = False

    with patch("app.tools.builtin.news_tool.httpx.AsyncClient", return_value=mock_news_client):
        n_out = await dispatcher.dispatch(
            ToolCall(call_id="n1", name="get_news_headlines", arguments={"topic": "AI", "limit": 3}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert n_out.success is True
    n_data = json.loads(n_out.output)
    assert n_data["count"] == 1
    assert n_data["headlines"][0]["title"] == "AI Breakthrough"


@pytest.mark.asyncio
async def test_gemini_retries_on_503_with_fast_fallback():
    from app.core.config import get_settings
    from app.providers.gemini_provider import GeminiProvider
    from app.schemas.chat import ChatMessage

    settings = get_settings()
    settings.GEMINI_ENABLED = True
    settings.GEMINI_API_KEY = "test-key"

    res_503 = MagicMock()
    res_503.status_code = 503
    res_503.text = "Service Unavailable"

    res_200 = MagicMock()
    res_200.status_code = 200
    res_200.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Recovered response, Sir."}]}}]
    }

    mock_client = AsyncMock()
    mock_client.post.side_effect = [res_503, res_200]
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = False

    try:
        with patch("app.providers.gemini_provider.httpx.AsyncClient", return_value=mock_client):
            text, used_model = await GeminiProvider().generate_response(
                [ChatMessage(role="user", content="Hello")]
            )
        assert text == "Recovered response, Sir."
        assert used_model == "gemini-3-flash-preview"
        assert mock_client.post.call_count == 2
    finally:
        settings.GEMINI_ENABLED = False
        settings.GEMINI_API_KEY = None


@pytest.mark.asyncio
async def test_gemini_retries_on_timeout_with_fallback():
    import httpx

    from app.core.config import get_settings
    from app.providers.gemini_provider import GeminiProvider
    from app.schemas.chat import ChatMessage

    settings = get_settings()
    settings.GEMINI_ENABLED = True
    settings.GEMINI_API_KEY = "test-key"

    res_200 = MagicMock()
    res_200.status_code = 200
    res_200.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Recovered after timeout, Sir."}]}}]
    }

    mock_client = AsyncMock()
    mock_client.post.side_effect = [httpx.ReadTimeout("timed out"), res_200]
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = False

    try:
        with patch("app.providers.gemini_provider.httpx.AsyncClient", return_value=mock_client):
            text, used_model = await GeminiProvider().generate_response(
                [ChatMessage(role="user", content="Hello")]
            )
        assert text == "Recovered after timeout, Sir."
        assert used_model == "gemini-3-flash-preview"
        assert mock_client.post.call_count == 2
    finally:
        settings.GEMINI_ENABLED = False
        settings.GEMINI_API_KEY = None


@pytest.mark.asyncio
async def test_weather_falls_back_to_wttr_on_open_meteo_429():
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    om_429 = MagicMock()
    om_429.status_code = 429

    wttr_ok = MagicMock()
    wttr_ok.status_code = 200
    wttr_ok.json.return_value = {
        "current_condition": [
            {
                "temp_C": "30",
                "FeelsLikeC": "30",
                "humidity": "33",
                "windspeedKmph": "5",
                "weatherDesc": [{"value": "Sunny"}],
                "observation_time": "10:20 AM",
            }
        ],
        "nearest_area": [
            {
                "areaName": [{"value": "Pune"}],
                "region": [{"value": "Maharashtra"}],
                "country": [{"value": "India"}],
            }
        ],
    }

    mock_client = AsyncMock()
    mock_client.get.side_effect = [om_429, wttr_ok]
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = False

    with patch("app.tools.builtin.weather_tool.httpx.AsyncClient", return_value=mock_client):
        res = await dispatcher.dispatch(
            ToolCall(call_id="w-fb", name="get_weather", arguments={"city": "Pune"}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert res.success is True
    data = json.loads(res.output)
    assert data["city"] == "Pune"
    assert data["temperature_c"] == 30.0
    assert data["condition"] == "Sunny"


@pytest.mark.asyncio
async def test_open_web_url_tool_youtube_and_safety():
    from app.core.config import get_settings

    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    # Unsafe URL rejected
    bad = await dispatcher.dispatch(
        ToolCall(
            call_id="web-bad",
            name="open_web_url",
            arguments={"site": "custom", "url": "http://127.0.0.1:8000/secret"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert bad.success is False
    assert bad.error_code == "UNSAFE_URL"

    # YouTube search fallback when YOUTUBE_API_KEY absent
    settings = get_settings()
    orig_key = settings.YOUTUBE_API_KEY
    settings.YOUTUBE_API_KEY = None
    try:
        yt_search = await dispatcher.dispatch(
            ToolCall(
                call_id="web-yt1",
                name="open_web_url",
                arguments={"site": "youtube", "query": "old soothing Hindi songs"},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
        assert yt_search.success is True
        s_data = json.loads(yt_search.output)
        assert s_data["action"] == "open_url"
        assert s_data["url"].startswith("https://www.youtube.com/results?search_query=")

        # Mocked YouTube Data API direct playable watch link
        settings.YOUTUBE_API_KEY = "yt-test-key"
        yt_res = MagicMock()
        yt_res.status_code = 200
        yt_res.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "dQw4w9WgXcQ"},
                    "snippet": {"title": "Classic Feel-Good Melodies"},
                }
            ]
        }
        mock_yt_client = AsyncMock()
        mock_yt_client.get.return_value = yt_res
        mock_yt_client.__aenter__.return_value = mock_yt_client
        mock_yt_client.__aexit__.return_value = False

        with patch("app.tools.builtin.web_launcher_tool.httpx.AsyncClient", return_value=mock_yt_client):
            yt_play = await dispatcher.dispatch(
                ToolCall(
                    call_id="web-yt2",
                    name="open_web_url",
                    arguments={"site": "youtube", "query": "old feel good music"},
                    provider="gemini",
                ),
                tracker=TurnExecutionTracker(),
            )
        assert yt_play.success is True
        p_data = json.loads(yt_play.output)
        assert p_data["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert p_data["label"] == "Play on YouTube"
    finally:
        settings.YOUTUBE_API_KEY = orig_key


@pytest.mark.asyncio
async def test_desktop_media_and_launch_app_allowlist():
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    # Allowed media control
    m_res = await dispatcher.dispatch(
        ToolCall(
            call_id="m1",
            name="control_desktop_media",
            arguments={"command": "volume_up", "steps": 5},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert m_res.success is True
    m_data = json.loads(m_res.output)
    assert m_data["action"] == "media_control"
    assert m_data["command"] == "volume_up"
    assert m_data["steps"] == 5

    # Unsafe shell-injection app name rejected by pattern check
    bad_app = await dispatcher.dispatch(
        ToolCall(
            call_id="app-bad",
            name="launch_desktop_app",
            arguments={"app_name": "calc && del *"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert bad_app.success is False
    assert bad_app.error_code == "INVALID_APP_NAME"

    # Any installed Start Menu app name accepted safely
    chrome_app = await dispatcher.dispatch(
        ToolCall(
            call_id="app-chrome",
            name="launch_desktop_app",
            arguments={"app_name": "Google Chrome"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert chrome_app.success is True
    chrome_data = json.loads(chrome_app.output)
    assert chrome_data["action"] == "launch_app"
    assert chrome_data["app_name"] == "google chrome"

    # Verified WinGet package install always requires explicit confirmation
    vlc_install = await dispatcher.dispatch(
        ToolCall(
            call_id="inst-vlc",
            name="request_app_install",
            arguments={"app_name": "VLC"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert vlc_install.success is True
    vlc_data = json.loads(vlc_install.output)
    assert vlc_data["action"] == "install_app"
    assert vlc_data["package_key"] == "vlc"
    assert vlc_data["requires_confirmation"] is True

    # Unknown app routes safely to Microsoft Store search with confirmation
    store_req = await dispatcher.dispatch(
        ToolCall(
            call_id="inst-store",
            name="request_app_install",
            arguments={"app_name": "Blender Studio"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert store_req.success is True
    store_data = json.loads(store_req.output)
    assert store_data["action"] == "store_search"
    assert store_data["requires_confirmation"] is True


@pytest.mark.asyncio
async def test_knowledge_and_dictionary_tools_mocked():
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    wiki_res = MagicMock()
    wiki_res.status_code = 200
    wiki_res.json.return_value = {
        "title": "ISRO",
        "extract": "Indian Space Research Organisation is the national space agency of India.",
        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/ISRO"}},
    }
    mock_wiki_client = AsyncMock()
    mock_wiki_client.get.return_value = wiki_res
    mock_wiki_client.__aenter__.return_value = mock_wiki_client
    mock_wiki_client.__aexit__.return_value = False

    with patch("app.tools.builtin.knowledge_tool.httpx.AsyncClient", return_value=mock_wiki_client):
        k_out = await dispatcher.dispatch(
            ToolCall(call_id="k1", name="search_knowledge", arguments={"query": "ISRO"}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert k_out.success is True
    k_data = json.loads(k_out.output)
    assert k_data["source"] == "Wikipedia"
    assert "Indian Space Research" in k_data["summary"]

    dict_res = MagicMock()
    dict_res.status_code = 200
    dict_res.json.return_value = [
        {
            "word": "resilient",
            "phonetic": "/ɹɪˈzɪljənt/",
            "meanings": [
                {
                    "partOfSpeech": "adjective",
                    "definitions": [{"definition": "Able to recover quickly.", "example": "A resilient system."}],
                    "synonyms": ["tough"],
                }
            ],
        }
    ]
    mock_dict_client = AsyncMock()
    mock_dict_client.get.return_value = dict_res
    mock_dict_client.__aenter__.return_value = mock_dict_client
    mock_dict_client.__aexit__.return_value = False

    with patch("app.tools.builtin.dictionary_tool.httpx.AsyncClient", return_value=mock_dict_client):
        d_out = await dispatcher.dispatch(
            ToolCall(call_id="d1", name="define_word", arguments={"word": "resilient"}, provider="gemini"),
            tracker=TurnExecutionTracker(),
        )
    assert d_out.success is True
    d_data = json.loads(d_out.output)
    assert d_data["word"] == "resilient"
    assert d_data["meanings"][0]["part_of_speech"] == "adjective"


@pytest.mark.asyncio
async def test_openai_provider_supports_custom_base_url_and_tools():
    from types import SimpleNamespace

    from app.core.config import Settings
    from app.providers.openai_provider import OpenAIProvider
    from app.schemas.chat import ChatMessage

    provider = OpenAIProvider()
    provider.settings = Settings(
        OPENAI_ENABLED=True,
        OPENAI_API_KEY="unused",
        OPENAI_BASE_URL="https://api.groq.com/openai/v1/",
        OPENAI_MODEL="openai/gpt-oss-120b",
    )
    client = provider._get_client()
    assert client is not None
    assert str(client.base_url).rstrip("/") == "https://api.groq.com/openai/v1"

    fn_call = SimpleNamespace(
        id="call-1",
        function=SimpleNamespace(name="get_daily_briefing", arguments="{}"),
    )
    first_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[fn_call]))]
    )
    second_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Daily briefing ready, Sir.", tool_calls=[]))]
    )

    mock_completions = MagicMock()
    mock_completions.create = AsyncMock(side_effect=[first_resp, second_resp])
    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=mock_completions))

    with patch.object(provider, "_get_client", return_value=fake_client):
        text, model_used, tools_used, actions = await provider.generate_with_tools(
            messages=[ChatMessage(role="user", content="Briefing please")],
            registry=build_default_tool_registry(),
            dispatcher=ToolDispatcher(build_default_tool_registry()),
        )
    assert text == "Daily briefing ready, Sir."
    assert model_used == "openai/gpt-oss-120b"
    assert tools_used == ["get_daily_briefing"]
    assert actions == []


@pytest.mark.asyncio
async def test_document_system_memory_and_task_action_tools(async_client):
    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    # 1. Reject dangerous file extensions and traversal
    bad_file = await dispatcher.dispatch(
        ToolCall(
            call_id="doc-bad",
            name="create_document",
            arguments={"filename": "../../evil.ps1", "content": "echo hi"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert bad_file.success is False
    assert bad_file.error_code == "INVALID_FILENAME"

    # 2. Valid CSV spreadsheet generation
    ok_csv = await dispatcher.dispatch(
        ToolCall(
            call_id="doc-ok",
            name="create_document",
            arguments={"filename": "numbers.csv", "content": "Number,Spelling\n1,One\n2,Two"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert ok_csv.success is True
    csv_data = json.loads(ok_csv.output)
    assert csv_data["action"] == "create_file"
    assert csv_data["filename"] == "numbers.csv"

    # 3. System actions: lock_screen requires confirmation; battery_status does not
    bat_res = await dispatcher.dispatch(
        ToolCall(
            call_id="sys-bat",
            name="desktop_system_action",
            arguments={"action": "battery_status"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert bat_res.success is True
    assert json.loads(bat_res.output)["requires_confirmation"] is False

    lock_res = await dispatcher.dispatch(
        ToolCall(
            call_id="sys-lock",
            name="desktop_system_action",
            arguments={"action": "lock_screen"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert lock_res.success is True
    assert json.loads(lock_res.output)["requires_confirmation"] is True

    # 4. Save memory blocks secrets; accepts preferences
    sec_mem = await dispatcher.dispatch(
        ToolCall(
            call_id="mem-bad",
            name="save_user_memory",
            arguments={"key": "token", "value": "sk-abcdefghijklmnopqrstuvwxyz12345"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert sec_mem.success is False
    assert sec_mem.error_code == "SECRET_BLOCKED"

    ok_mem = await dispatcher.dispatch(
        ToolCall(
            call_id="mem-ok",
            name="save_user_memory",
            arguments={"key": "coffee", "value": "Black coffee"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert ok_mem.success is True
    assert json.loads(ok_mem.output)["action"] == "save_memory"

    # 5. Add & Complete task matching
    await async_client.post("/api/tasks", json={"title": "Buy groceries"})
    add_res = await dispatcher.dispatch(
        ToolCall(
            call_id="t-add",
            name="add_user_task",
            arguments={"title": "Call Alex at 6 PM"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert add_res.success is True
    assert json.loads(add_res.output)["action"] == "add_task"

    comp_res = await dispatcher.dispatch(
        ToolCall(
            call_id="t-comp",
            name="complete_user_task",
            arguments={"task_query": "groceries"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert comp_res.success is True
    assert json.loads(comp_res.output)["action"] == "complete_task"


@pytest.mark.asyncio
async def test_media_gen_and_webpage_reader_tools(async_client):
    from app.core.config import get_settings

    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    # 1. Image generation tool emits keyless Pollinations URL
    img = await dispatcher.dispatch(
        ToolCall(
            call_id="img1",
            name="generate_image",
            arguments={"prompt": "Dark red futuristic core", "aspect_ratio": "landscape"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert img.success is True
    img_data = json.loads(img.output)
    assert img_data["action"] == "show_image"
    assert img_data["width"] == 1280
    assert img_data["url"].startswith("https://image.pollinations.ai/prompt/")

    # 2. Video tool returns video_kit without key, and generate_video with key
    settings = get_settings()
    orig_vkey = settings.POLLINATIONS_API_KEY
    settings.POLLINATIONS_API_KEY = None
    try:
        vid_kit = await dispatcher.dispatch(
            ToolCall(
                call_id="vid1",
                name="generate_video",
                arguments={"prompt": "Mars rover sunset", "duration_seconds": 4},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
        assert vid_kit.success is True
        vk_data = json.loads(vid_kit.output)
        assert vk_data["action"] == "video_studio"
        assert len(vk_data["scene_prompts"]) == 3
        assert vk_data["space_url"].startswith("https://huggingface.co/spaces/")

        # /api/media/image gracefully falls back (zero 402/502) when upstream Pollinations returns 402
        poll_402 = MagicMock()
        poll_402.status_code = 402
        poll_402.headers = {}
        mock_img_client = AsyncMock()
        mock_img_client.get.return_value = poll_402
        mock_img_client.__aenter__.return_value = mock_img_client
        mock_img_client.__aexit__.return_value = False

        orig_gem_en = settings.GEMINI_ENABLED
        settings.GEMINI_ENABLED = False
        try:
            with patch("app.api.routes_media.httpx.AsyncClient", return_value=mock_img_client):
                fb_img = await async_client.post(
                    "/api/media/image",
                    json={"prompt": "Space travel nebula", "width": 1280, "height": 720},
                )
            assert fb_img.status_code == 200
            assert fb_img.headers["content-type"].startswith("image/svg+xml")
            assert b"<svg" in fb_img.content
            assert b"width=\"1280\"" in fb_img.content
        finally:
            settings.GEMINI_ENABLED = orig_gem_en

        # /api/media/video returns 503 cleanly when key unconfigured
        no_key_res = await async_client.post(
            "/api/media/video",
            json={"prompt": "Mars rover", "duration": 4},
        )
        assert no_key_res.status_code == 503

        settings.POLLINATIONS_API_KEY = "test-video-key"
        vid_gen = await dispatcher.dispatch(
            ToolCall(
                call_id="vid2",
                name="generate_video",
                arguments={"prompt": "Mars rover sunset", "duration_seconds": 6},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
        assert vid_gen.success is True
        vg_data = json.loads(vid_gen.output)
        assert vg_data["action"] == "generate_video"
        assert vg_data["duration"] == 6
    finally:
        settings.POLLINATIONS_API_KEY = orig_vkey

    # 3. Webpage reader blocks localhost/private SSRF and parses public HTML cleanly
    ssrf = await dispatcher.dispatch(
        ToolCall(
            call_id="web-ssrf",
            name="read_webpage",
            arguments={"url": "https://127.0.0.1/admin"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert ssrf.success is False
    assert ssrf.error_code == "UNSAFE_URL"

    html_res = MagicMock()
    html_res.status_code = 200
    html_res.is_redirect = False
    html_res.headers = {}
    html_res.text = "<html><head><title>Test Doc</title><script>alert(1)</script></head><body><h1>Hello Sir</h1><p>Article body text.</p></body></html>"

    mock_web = AsyncMock()
    mock_web.get.return_value = html_res
    mock_web.__aenter__.return_value = mock_web
    mock_web.__aexit__.return_value = False

    with (
        patch("app.tools.builtin.web_reader_tool._is_public_https_url", return_value=True),
        patch("app.tools.builtin.web_reader_tool.httpx.AsyncClient", return_value=mock_web),
    ):
        page_out = await dispatcher.dispatch(
            ToolCall(
                call_id="web-ok",
                name="read_webpage",
                arguments={"url": "https://example.com/article"},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
    assert page_out.success is True
    p_data = json.loads(page_out.output)
    assert p_data["title"] == "Test Doc"
    assert "Article body text." in p_data["content"]
    assert "alert(1)" not in p_data["content"]


@pytest.mark.asyncio
async def test_email_calendar_qr_and_timezone_tools(async_client):
    from app.core.config import get_settings

    registry = build_default_tool_registry()
    dispatcher = ToolDispatcher(registry)

    # 1. QR Code generator blocks secrets and generates public QR image
    qr_bad = await dispatcher.dispatch(
        ToolCall(
            call_id="qr-bad",
            name="generate_qr_code",
            arguments={"data": "sk-1234567890abcdefghijklmnop"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert qr_bad.success is False
    assert qr_bad.error_code == "SECRET_BLOCKED"

    qr_ok = await dispatcher.dispatch(
        ToolCall(
            call_id="qr-ok",
            name="generate_qr_code",
            arguments={"data": "https://ambroseai.vercel.app"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert qr_ok.success is True
    assert json.loads(qr_ok.output)["action"] == "show_image"

    # 2. Timezone converter (IST -> EST)
    tz_res = await dispatcher.dispatch(
        ToolCall(
            call_id="tz1",
            name="convert_timezone",
            arguments={"from_tz": "IST", "to_tz": "EST", "time_iso": "2026-12-31T18:00"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert tz_res.success is True
    tz_data = json.loads(tz_res.output)
    assert tz_data["from_timezone"] == "Asia/Kolkata"
    assert tz_data["to_timezone"] == "America/New_York"

    # 3. Google Calendar pre-filled template URL
    cal_res = await dispatcher.dispatch(
        ToolCall(
            call_id="cal-w1",
            name="create_calendar_event",
            arguments={"title": "ULTRON Review", "start_iso": "2026-12-31T16:00", "duration_minutes": 45},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert cal_res.success is True
    assert "calendar.google.com/calendar/render" in json.loads(cal_res.output)["url"]

    # 4. Email fallback to Gmail compose when SMTP unconfigured, and confirmed SMTP when configured
    settings = get_settings()
    orig_u, orig_p = settings.SMTP_USER, settings.SMTP_APP_PASSWORD
    settings.SMTP_USER = None
    settings.SMTP_APP_PASSWORD = None
    try:
        mail_draft = await dispatcher.dispatch(
            ToolCall(
                call_id="em1",
                name="send_email",
                arguments={"to_email": "friend@example.com", "subject": "Hello", "body": "Hi from ULTRON"},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
        assert mail_draft.success is True
        assert "mail.google.com/mail" in json.loads(mail_draft.output)["url"]

        no_smtp = await async_client.post(
            "/api/actions/send-email",
            json={"to_email": "friend@example.com", "subject": "Hi", "body": "Test"},
        )
        assert no_smtp.status_code == 503

        settings.SMTP_USER = "me@gmail.com"
        settings.SMTP_APP_PASSWORD = "app-password-placeholder"
        mail_smtp = await dispatcher.dispatch(
            ToolCall(
                call_id="em2",
                name="send_email",
                arguments={"to_email": "friend@example.com", "subject": "Hello", "body": "Hi from ULTRON"},
                provider="gemini",
            ),
            tracker=TurnExecutionTracker(),
        )
        assert mail_smtp.success is True
        m_data = json.loads(mail_smtp.output)
        assert m_data["action"] == "send_email"
        assert m_data["requires_confirmation"] is True
    finally:
        settings.SMTP_USER = orig_u
        settings.SMTP_APP_PASSWORD = orig_p

    from app.api.routes_media import _sanitize_svg
    from app.core.personality import get_ambrose_system_prompt

    # Sanitizer strips dangerous tags/events while preserving dimensions
    dirty = '<svg onload="alert(1)"><script>evil()</script><rect width="10" height="10"/></svg>'
    cleaned = _sanitize_svg(dirty, 800, 600)
    assert cleaned is not None
    assert "<script" not in cleaned
    assert "onload" not in cleaned
    assert 'width="800"' in cleaned

    # Personality prompt grounds Gemini with current date/time and Hindi/Marathi fluency
    sys_prompt = get_ambrose_system_prompt()
    assert "Current time:" in sys_prompt
    assert "IST" in sys_prompt
    assert "Marathi" in sys_prompt
    assert "Hindi" in sys_prompt

    # Advanced Desktop System Actions & safety confirmation boundaries
    diag = await dispatcher.dispatch(
        ToolCall(
            call_id="sys-diag",
            name="desktop_system_action",
            arguments={"action": "system_diagnostics"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert diag.success is True
    diag_data = json.loads(diag.output)
    assert diag_data["requires_confirmation"] is False

    min_all = await dispatcher.dispatch(
        ToolCall(
            call_id="sys-min",
            name="desktop_system_action",
            arguments={"action": "minimize_all"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert min_all.success is True
    assert json.loads(min_all.output)["requires_confirmation"] is False

    sleep_req = await dispatcher.dispatch(
        ToolCall(
            call_id="sys-sleep",
            name="desktop_system_action",
            arguments={"action": "sleep_pc"},
            provider="gemini",
        ),
        tracker=TurnExecutionTracker(),
    )
    assert sleep_req.success is True
    assert json.loads(sleep_req.output)["requires_confirmation"] is True


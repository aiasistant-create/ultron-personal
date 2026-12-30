"""Live Weather Tool using Open-Meteo (Keyless, Read-Only)."""

import json
import re
import time
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, RiskLevel, ToolResult

CITY_PATTERN = re.compile(r"^[A-Za-z0-9\s,.'\-]{2,60}$")

WMO_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail",
}


def _safe_num(val: object) -> float | None:
    """Convert numeric weather strings safely to float."""
    if val is None:
        return None
    try:
        return float(str(val).strip())
    except ValueError:
        return None


def _first_val(items: object) -> str | None:
    """Extract wttr.in nested [{'value': '...'}] string if present."""
    if isinstance(items, list) and items and isinstance(items[0], dict):
        v = items[0].get("value")
        return str(v).strip() if v else None
    return None


class WeatherArgs(BaseModel):
    """Arguments for fetching current weather for a city."""

    model_config = ConfigDict(extra="forbid")

    city: str = Field(
        ...,
        min_length=2,
        max_length=60,
        description="City name (e.g. 'Pune', 'Mumbai', 'Delhi', 'London', 'New York').",
    )


class GetWeatherTool(BaseTool):
    """Fetch current live weather conditions for a city via Open-Meteo with wttr.in fallback."""

    name = "get_weather"
    description = (
        "Fetch real-time current temperature, feels-like temperature, humidity, wind speed, "
        "and sky condition for any city (free, no API key required)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = WeatherArgs
    timeout_seconds = 10.0

    async def _fetch_open_meteo(
        self, client: httpx.AsyncClient, city: str
    ) -> tuple[dict | None, str | None]:
        """Try Open-Meteo geocoding + forecast API."""
        try:
            geo_res = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "en", "format": "json"},
            )
            if geo_res.status_code != 200:
                return None, f"HTTP_{geo_res.status_code}"
            results = geo_res.json().get("results") or []
            if not results:
                return None, "CITY_NOT_FOUND"

            loc = results[0]
            wx_res = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": loc["latitude"],
                    "longitude": loc["longitude"],
                    "current": (
                        "temperature_2m,relative_humidity_2m,"
                        "apparent_temperature,weather_code,wind_speed_10m"
                    ),
                    "timezone": "auto",
                },
            )
        except httpx.HTTPError as exc:
            return None, f"NETWORK_ERROR:{type(exc).__name__}"

        if wx_res.status_code != 200:
            return None, f"HTTP_{wx_res.status_code}"

        current = wx_res.json().get("current") or {}
        code = current.get("weather_code")
        return {
            "city": loc.get("name", city),
            "region": loc.get("admin1"),
            "country": loc.get("country"),
            "condition": WMO_WEATHER_CODES.get(code, "Clear / Variable"),
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "humidity_percent": current.get("relative_humidity_2m"),
            "wind_speed_kmh": current.get("wind_speed_10m"),
            "observed_at": current.get("time"),
        }, None

    async def _fetch_wttr_in(self, client: httpx.AsyncClient, city: str) -> dict | None:
        """Fallback to wttr.in JSON API if Open-Meteo rate-limits cloud IPs."""
        url = f"https://wttr.in/{quote(city)}?format=j1"
        try:
            res = await client.get(url)
        except httpx.HTTPError:
            return None
        if res.status_code != 200:
            return None

        data = res.json()
        cc_list = data.get("current_condition") or []
        if not cc_list:
            return None
        cc = cc_list[0]
        area = (data.get("nearest_area") or [{}])[0]
        return {
            "city": _first_val(area.get("areaName")) or city,
            "region": _first_val(area.get("region")),
            "country": _first_val(area.get("country")),
            "condition": _first_val(cc.get("weatherDesc")) or "Clear / Variable",
            "temperature_c": _safe_num(cc.get("temp_C")),
            "feels_like_c": _safe_num(cc.get("FeelsLikeC")),
            "humidity_percent": _safe_num(cc.get("humidity")),
            "wind_speed_kmh": _safe_num(cc.get("windspeedKmph")),
            "observed_at": cc.get("observation_time"),
        }

    async def run(self, args: BaseModel, call_id: str) -> ToolResult:
        start = time.perf_counter()
        city = args.city.strip()
        if not CITY_PATTERN.match(city):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output="Invalid city name format.",
                error_code="INVALID_CITY",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        async with httpx.AsyncClient(
            timeout=4.5,
            headers={"User-Agent": "AMBROSE-Personal-Assistant/0.1"},
        ) as client:
            payload, err = await self._fetch_open_meteo(client, city)
            if payload is None and err != "CITY_NOT_FOUND":
                payload = await self._fetch_wttr_in(client, city)

        if payload is not None:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=True,
                output=json.dumps(payload, ensure_ascii=False),
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if err == "CITY_NOT_FOUND":
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"No location match found for '{city}'.",
                error_code="CITY_NOT_FOUND",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if err and err.startswith("NETWORK_ERROR:"):
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Weather service unreachable ({err.split(':', 1)[1]}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=False,
            output=f"Weather lookup failed ({err or 'UPSTREAM_ERROR'}) for '{city}'.",
            error_code="UPSTREAM_ERROR",
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )

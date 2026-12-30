"""Live Weather Tool using Open-Meteo (Keyless, Read-Only)."""

import json
import re
import time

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
    """Fetch current live weather conditions for a city via Open-Meteo."""

    name = "get_weather"
    description = (
        "Fetch real-time current temperature, feels-like temperature, humidity, wind speed, "
        "and sky condition for any city using Open-Meteo (free, no API key required)."
    )
    risk_level = RiskLevel.READ_ONLY
    args_schema = WeatherArgs
    timeout_seconds = 8.0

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

        try:
            async with httpx.AsyncClient(
                timeout=4.0,
                headers={"User-Agent": "Mozilla/5.0"},
            ) as client:
                geo_res = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": city, "count": 1, "language": "en", "format": "json"},
                )
                if geo_res.status_code != 200:
                    return ToolResult(
                        tool_name=self.name,
                        call_id=call_id,
                        success=False,
                        output=f"Geocoding service returned HTTP {geo_res.status_code}.",
                        error_code="UPSTREAM_ERROR",
                        execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
                    )
                results = geo_res.json().get("results") or []
                if not results:
                    return ToolResult(
                        tool_name=self.name,
                        call_id=call_id,
                        success=False,
                        output=f"No location match found for '{city}'.",
                        error_code="CITY_NOT_FOUND",
                        execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
                    )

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
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Weather service unreachable ({type(exc).__name__}).",
                error_code="NETWORK_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        if wx_res.status_code != 200:
            return ToolResult(
                tool_name=self.name,
                call_id=call_id,
                success=False,
                output=f"Weather forecast returned HTTP {wx_res.status_code}.",
                error_code="UPSTREAM_ERROR",
                execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        current = wx_res.json().get("current") or {}
        code = current.get("weather_code")
        payload = {
            "city": loc.get("name", city),
            "region": loc.get("admin1"),
            "country": loc.get("country"),
            "condition": WMO_WEATHER_CODES.get(code, "Clear / Variable"),
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "humidity_percent": current.get("relative_humidity_2m"),
            "wind_speed_kmh": current.get("wind_speed_10m"),
            "observed_at": current.get("time"),
        }
        return ToolResult(
            tool_name=self.name,
            call_id=call_id,
            success=True,
            output=json.dumps(payload, ensure_ascii=False),
            execution_time_ms=round((time.perf_counter() - start) * 1000, 2),
        )

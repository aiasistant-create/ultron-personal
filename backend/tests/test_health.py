"""Health and Diagnostics Endpoint Tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_root_endpoint(async_client: AsyncClient):
    """Test root greeting and status endpoint."""
    response = await async_client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["app"] == "AMBROSE"
    assert data["status"] == "online"
    assert "Sir" in data["greeting"]
    assert "AMBROSE is online" in data["greeting"]


@pytest.mark.asyncio
async def test_health_endpoint(async_client: AsyncClient):
    """Test full system health reporting."""
    response = await async_client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "operational"
    assert data["app_name"] == "AMBROSE"
    assert "providers" in data
    assert "ollama" in data["providers"]
    assert "openai" in data["providers"]
    assert "hardware" in data


@pytest.mark.asyncio
async def test_hardware_endpoint(async_client: AsyncClient):
    """Test hardware inspection endpoint returns GPU and recommendations."""
    response = await async_client.get("/api/health/hardware")
    assert response.status_code == 200
    data = response.json()
    assert "gpu_name" in data
    assert "vram_total_mb" in data
    assert len(data["recommended_models"]) > 0

    # Ensure models suited for 6GB are flagged as fits_vram = True
    fits_models = [m["name"] for m in data["recommended_models"] if m["fits_vram"]]
    assert "llama3.2:3b" in fits_models


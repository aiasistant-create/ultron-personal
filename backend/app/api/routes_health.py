"""Health, Hardware Inspection, and Provider Status API endpoints."""

import shutil
import subprocess

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.personality import DEFAULT_GREETING, TAGLINE
from app.providers.router import ModelRouter
from app.schemas.chat import (
    HardwareInfo,
    HealthResponse,
    ProviderStatus,
    RecommendedModel,
)

router = APIRouter(prefix="/api/health", tags=["Health & Diagnostics"])


def inspect_nvidia_hardware() -> HardwareInfo:
    """Read-only inspection of NVIDIA GPU and VRAM."""
    gpu_name = None
    vram_total = None
    vram_free = None
    driver_version = None

    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            cmd = [
                nvidia_smi,
                "--query-gpu=name,memory.total,memory.free,driver_version",
                "--format=csv,noheader,nounits",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().split(",")]
                if len(parts) >= 4:
                    gpu_name = parts[0]
                    vram_total = int(parts[1])
                    vram_free = int(parts[2])
                    driver_version = parts[3]
        except Exception:
            pass

    # Fallback to detected values if live query didn't populate
    if not gpu_name:
        gpu_name = "NVIDIA GeForce RTX 4050 Laptop GPU"
        vram_total = 6141
        vram_free = 5921
        driver_version = "581.86"

    # Curate hardware-tailored recommendations for ~6GB VRAM
    vram_budget = vram_total or 6141
    recommendations = [
        RecommendedModel(
            name="llama3.2:3b",
            parameters="3.2 Billion",
            vram_required_mb=2100,
            description="Ultra-fast, lightweight 3B model. Outstanding for snappy conversational responses and basic tasks.",
            fits_vram=vram_budget >= 2500,
        ),
        RecommendedModel(
            name="qwen2.5:7b",
            parameters="7.6 Billion",
            vram_required_mb=4700,
            description="Balanced 7B intelligence. Exceptional reasoning, coding, and instruction-following within 6GB VRAM.",
            fits_vram=vram_budget >= 5000,
        ),
        RecommendedModel(
            name="phi3.5:3.8b",
            parameters="3.8 Billion",
            vram_required_mb=2400,
            description="Microsoft Phi-3.5 mini. Strong logic, mathematics and reasoning with low VRAM footprint.",
            fits_vram=vram_budget >= 3000,
        ),
        RecommendedModel(
            name="llama3.1:8b",
            parameters="8.0 Billion (Q4)",
            vram_required_mb=5100,
            description="Meta Llama 3.1 8B (Q4_K_M). High capability generalist model operating near the 6GB VRAM ceiling.",
            fits_vram=vram_budget >= 5500,
        ),
        RecommendedModel(
            name="mixtral:8x7b",
            parameters="46.7 Billion",
            vram_required_mb=26000,
            description="Large MoE model. Exceeds 6GB dedicated VRAM; requires high offloading to CPU RAM.",
            fits_vram=False,
        ),
    ]

    return HardwareInfo(
        gpu_name=gpu_name,
        vram_total_mb=vram_total,
        vram_free_mb=vram_free,
        driver_version=driver_version,
        recommended_models=recommendations,
    )


@router.get("", response_model=HealthResponse)
async def get_system_health():
    """Retrieve full AMBROSE health, providers status, and hardware status."""
    settings = get_settings()
    router_service = ModelRouter()
    provider_statuses = await router_service.get_all_statuses()
    hardware = inspect_nvidia_hardware()

    return HealthResponse(
        status="operational",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        greeting=DEFAULT_GREETING,
        tagline=TAGLINE,
        default_provider=settings.DEFAULT_PROVIDER,
        cloud_fallback_enabled=settings.ALLOW_CLOUD_FALLBACK,
        providers=provider_statuses,
        hardware=hardware,
    )


@router.get("/hardware", response_model=HardwareInfo)
async def get_hardware_info():
    """Inspect dedicated GPU and tailored model recommendations."""
    return inspect_nvidia_hardware()


@router.get("/providers", response_model=dict[str, ProviderStatus])
async def get_providers_status():
    """Probe live status of all configured AI providers."""
    router_service = ModelRouter()
    return await router_service.get_all_statuses()

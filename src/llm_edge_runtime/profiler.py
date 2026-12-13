"""Hardware detection and the RAM governor (Eco / Balanced / Performance plans)."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass
from typing import Any, Optional

GOVERNOR_MODES = ("eco", "balanced", "performance")


@dataclass(frozen=True)
class HardwareProfile:
    os_name: str
    arch: str
    cpu_cores: int
    total_ram_gb: float
    free_ram_gb: float
    accelerator: str
    vram_gb: float
    is_apple_silicon: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RuntimePlan:
    mode: str
    ram_budget_gb: float
    os_reserve_gb: float
    num_ctx: int
    num_thread: int
    gpu_layers: int
    batch_size: int
    kv_cache_type: str
    flash_attn: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ModelPreset:
    id: str
    label: str
    quant: str
    min_ram_gb: float
    is_datanito_native: bool
    supports_vision: bool
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _detect_ram_gb() -> tuple[float, float]:
    system = platform.system()
    if system == "Darwin":
        try:
            total_gb = round(int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()) / (1024**3), 2)
            vm_out = subprocess.check_output(["vm_stat"], text=True)
            ps = 16384 if platform.machine() == "arm64" else 4096
            pages = 0
            for line in vm_out.splitlines():
                if any(k in line for k in ("Pages free:", "Pages inactive:", "Pages speculative:")):
                    val = line.split(":")[1].strip().rstrip(".")
                    if val.isdigit():
                        pages += int(val)
            return total_gb, max(1.0, min(round((pages * ps) / (1024**3), 2), total_gb))
        except Exception:
            pass
    if system == "Linux" and os.path.exists("/proc/meminfo"):
        tk, ak = 0, 0
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    tk = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    ak = int(line.split()[1])
        if tk > 0:
            return round(tk / (1024**2), 2), round((ak or tk * 0.5) / (1024**2), 2)
    return 8.0, 4.0


def _detect_accelerator(total_ram_gb: float) -> tuple[str, float, bool]:
    if platform.system() == "Darwin" and platform.machine().lower() in ("arm64", "aarch64"):
        return "Apple Silicon Unified Metal", round(total_ram_gb * 0.65, 2), True
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], text=True, timeout=2).strip()
            if out:
                name, mem_mb = out.splitlines()[0].split(",")
                return f"NVIDIA {name.strip()}", round(float(mem_mb.strip()) / 1024.0, 2), False
        except Exception:
            pass
    return "CPU / OpenMP", 0.0, False


def detect_hardware() -> HardwareProfile:
    total, free = _detect_ram_gb()
    accel, vram, apple = _detect_accelerator(total)
    return HardwareProfile(platform.system(), platform.machine(), os.cpu_count() or 4, total, free, accel, vram, apple)


def build_runtime_plan(hw: HardwareProfile, mode: str = "balanced", max_ram_gb: Optional[float] = None) -> RuntimePlan:
    """Compute a RAM-governed plan; ``mode`` clamps to a known governor value."""
    mode = (mode or "balanced").lower().strip()
    if mode not in GOVERNOR_MODES:
        mode = "balanced"
    if hw.total_ram_gb <= 8.5:
        os_res = 3.0 if mode != "performance" else 2.2
    elif hw.total_ram_gb <= 16.5:
        os_res = 4.0 if mode == "eco" else 3.2
    else:
        os_res = 4.5 if mode == "eco" else 3.5
    raw = max(1.5, hw.total_ram_gb - os_res)
    if mode == "eco":
        raw, ctx, bs, th = min(raw, max(2.2, hw.total_ram_gb * 0.48)), 2048, 256, max(2, hw.cpu_cores // 2)
    elif mode == "balanced":
        raw, ctx, bs, th = min(raw, max(3.0, hw.total_ram_gb * 0.62)), (4096 if hw.total_ram_gb <= 10 else 8192), 512, (max(2, hw.cpu_cores - 2) if hw.cpu_cores > 3 else hw.cpu_cores)
    else:  # performance
        raw, ctx, bs, th = raw, (8192 if hw.total_ram_gb <= 16 else 16384), 1024, (max(2, hw.cpu_cores - 1) if hw.cpu_cores > 2 else hw.cpu_cores)
    if max_ram_gb is not None and max_ram_gb > 0:
        raw = min(raw, float(max_ram_gb))
    gpu_layers = -1 if (hw.is_apple_silicon or hw.vram_gb >= 3.5) else 0
    return RuntimePlan(mode, round(raw, 2), round(os_res, 2), ctx, th, gpu_layers, bs, "q8_0", True)


def recommend_models(hw: HardwareProfile, plan: RuntimePlan) -> list[ModelPreset]:
    catalog = [
        ModelPreset("datanito-oss-1:1.5b-iq4_xs", "Datanito-OSS-1 1.5B (Ultra-Light, default)", "IQ4_XS", 1.5, True, True, "Default release: IQ4_XS + imatrix on Qwen3.5-2B, q8_0 KV cache, fits eco budgets. Trained toward JSON Schema and tool calling; vision is experimental and needs the projector."),
        ModelPreset("datanito-oss-1:3b-q4_k_m", "Datanito-OSS-1 3B (Balanced)", "Q4_K_M", 2.8, True, True, "Planned Q4_K_M on Qwen3.5-4B; JSON/tool-calling targets, vision via llama.cpp --mmproj. Not released yet."),
        ModelPreset("datanito-oss-1:7b-q4_k_m", "Datanito-OSS-1 7B (Large local)", "Q4_K_M", 5.5, True, True, "Planned Q4_K_M on Qwen3.5-9B for high-RAM edge servers. Not released yet."),
        ModelPreset("gemma4:e4b", "Gemma 4 E4B (Multimodal)", "Q4_K_M", 3.4, False, True, "Native vision & edge reasoning."),
        ModelPreset("qwen3:4b-instruct-q4_K_M", "Qwen 3 4B Instruct", "Q4_K_M", 3.2, False, False, "Apache-2.0 multilingual & tool-calling."),
        ModelPreset("llama3.2:3b-instruct-q4_K_M", "Llama 3.2 3B Instruct", "Q4_K_M", 2.8, False, False, "Fast edge inference under strict headroom."),
    ]
    return [m for m in catalog if m.min_ram_gb <= max(2.0, plan.ram_budget_gb + 0.5)]

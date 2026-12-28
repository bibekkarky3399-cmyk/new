"""Live resource readings. A reading that cannot be taken is None, never a guess."""
import shutil
import subprocess
import time
import psutil
from app.config import settings

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_gpu: tuple[float, dict | None] = (0.0, None)


def gpu() -> dict | None:
    global _gpu
    if time.monotonic() - _gpu[0] < 4 and _gpu[0]:
        return _gpu[1]
    value = None
    if tool := shutil.which("nvidia-smi"):
        try:
            out = subprocess.run([tool, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
            name, load, used, total, temp = [x.strip() for x in out.stdout.strip().splitlines()[0].split(",")]
            value = {"name": name, "percent": float(load), "memory_used_mb": float(used), "memory_total_mb": float(total), "temperature_c": float(temp)}
        except (subprocess.SubprocessError, OSError, ValueError, IndexError):
            value = None
    _gpu = (time.monotonic(), value)
    return value


psutil.cpu_percent(None)  # the first reading is meaningless; take it at import


def resources() -> dict:
    memory, disk = psutil.virtual_memory(), shutil.disk_usage(settings.storage_path)
    return {"cpu_percent": psutil.cpu_percent(None), "cpu_count": psutil.cpu_count(), "memory": {"percent": memory.percent, "used_gb": round(memory.used / 1e9, 1), "total_gb": round(memory.total / 1e9, 1)},
            "disk": {"percent": round(disk.used / disk.total * 100, 1), "free_gb": round(disk.free / 1e9, 1), "total_gb": round(disk.total / 1e9, 1)}, "gpu": gpu(), "app_memory_mb": round(psutil.Process().memory_info().rss / 1e6)}

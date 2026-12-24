"""Monitor térmico, de tensão (undervoltage) e RAM do Raspberry Pi Zero 2 W."""
import math
import os
import shutil
import subprocess
import time

THERMAL_PATH = "/sys/class/thermal/thermal_zone0/temp"
THROTTLED_SYSFS = "/sys/devices/platform/soc/soc:firmware/get_throttled"
MEMINFO_PATH = "/proc/meminfo"
DEFAULT_INTERVAL_S = 30.0
DEFAULT_MAX_TEMP_C = 70.0
DEFAULT_MIN_RAM_MB = 48.0
DEFAULT_COOLDOWN_S = 120.0


def _safe_float(val, default, min_val=None, max_val=None, allow_zero=False):
    """Converte parâmetro de configuração em float válido, caindo para default se inválido."""
    if isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    if not allow_zero and num <= 0.0:
        return default
    if min_val is not None and num < min_val:
        return default
    if max_val is not None and num > max_val:
        return default
    return num


def sanitize_health_cfg(cfg):
    """Saneia cfg['health'] garantindo limites seguros de intervalo, cooldown, temp e RAM."""
    h = (cfg.get("health") if isinstance(cfg, dict) else None) or {}
    if not isinstance(h, dict):
        h = {}
    return {
        "interval_s": _safe_float(h.get("interval_s", DEFAULT_INTERVAL_S), DEFAULT_INTERVAL_S, min_val=1.0, max_val=3600.0),
        "max_temp_c": _safe_float(h.get("max_temp_c", DEFAULT_MAX_TEMP_C), DEFAULT_MAX_TEMP_C, min_val=30.0, max_val=110.0),
        "min_ram_mb": _safe_float(h.get("min_ram_mb", DEFAULT_MIN_RAM_MB), DEFAULT_MIN_RAM_MB, min_val=8.0, max_val=512.0),
        "cooldown_s": _safe_float(h.get("cooldown_s", DEFAULT_COOLDOWN_S), DEFAULT_COOLDOWN_S, min_val=0.0, max_val=86400.0, allow_zero=True),
    }


def read_cpu_temp_c(path=THERMAL_PATH):
    if not isinstance(path, str) or not path.strip():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read().strip()
        val = float(raw)
        if not math.isfinite(val) or val < 0.0:
            return None
        temp_c = val / 1000.0 if val > 200 else val
        if temp_c > 150.0:
            return None
        return temp_c
    except (OSError, ValueError):
        return None


def read_mem_available_mb(path=MEMINFO_PATH):
    """Lê MemAvailable em /proc/meminfo e retorna em MB (float) ou None."""
    if not isinstance(path, str) or not path.strip():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        kb = float(parts[1])
                        if not math.isfinite(kb) or kb < 0.0:
                            return None
                        return round(kb / 1024.0, 1)
    except (OSError, ValueError):
        pass
    return None


def read_undervoltage(sysfs_path=THROTTLED_SYSFS):
    """Retorna True se o firmware do Pi sinalizar undervoltage atual (bit 0x1)."""
    if isinstance(sysfs_path, str) and sysfs_path.strip():
        try:
            if os.path.exists(sysfs_path):
                with open(sysfs_path, "r", encoding="utf-8") as f:
                    val = int(f.read().strip(), 16)
                if val >= 0:
                    return bool(val & 0x1)
        except (OSError, ValueError):
            pass
    if shutil.which("vcgencmd"):
        try:
            res = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=2)
            out = res.stdout or ""
            if getattr(res, "returncode", 0) == 0 and "0x" in out:
                tok = out.split("0x", 1)[1].split()
                if tok:
                    val = int(tok[0], 16)
                    if val >= 0:
                        return bool(val & 0x1)
        except Exception:
            pass
    return False


def watch_health(cfg, on_alert, stop_event=None):
    """Loop leve de monitoramento (executar em thread daemon) com cooldown independente por tipo."""
    params = sanitize_health_cfg(cfg)
    interval = params["interval_s"]
    max_temp = params["max_temp_c"]
    min_ram = params["min_ram_mb"]
    cooldown = params["cooldown_s"]
    last_alerts = {}

    while stop_event is None or not stop_event.is_set():
        now = time.monotonic()
        try:
            temp = read_cpu_temp_c()
            uv = read_undervoltage()
            mem = read_mem_available_mb()
        except Exception:
            temp, uv, mem = None, False, None
        checks = []
        if temp is not None and temp >= max_temp:
            checks.append(("temp", f"Atenção: temperatura alta no processador, {temp:.0f} graus."))
        if uv:
            checks.append(("undervoltage", "Atenção: queda de tensão detectada na bateria."))
        if mem is not None and mem <= min_ram:
            checks.append(("low_ram", f"Atenção: memória RAM baixa no sistema, {mem:.0f} megabytes livres."))
        for kind, msg in checks:
            prev = last_alerts.get(kind)
            if prev is None or (now - prev) >= cooldown:
                last_alerts[kind] = now
                if callable(on_alert):
                    try:
                        on_alert(kind, msg)
                    except Exception:
                        pass
        if stop_event is not None:
            if stop_event.wait(interval):
                break
        else:
            time.sleep(interval)

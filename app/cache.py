"""Cache local em disco para o modo offline.

Guarda a última resposta boa de cada serviço (clima, notícias, rotas,
geocodificação, rua) em JSON simples. É assim que o pingente continua
útil quando a internet cai: usa o dado salvo e avisa a idade dele.
"""
import json
import math
import os
import stat
import tempfile
import threading
import time

_LOCK = threading.Lock()
_FALLBACK = "/tmp/pingente-cache"
MAX_ENTRIES = 64
MAX_CACHE_FILE_BYTES = 1024 * 1024
MAX_CACHE_NAME_LEN = 64


def _base_dir(cfg):
    off = cfg.get("offline") if isinstance(cfg, dict) else None
    raw_d = off.get("cache_dir") if isinstance(off, dict) else None
    d = raw_d.strip() if isinstance(raw_d, str) and raw_d.strip() else "/opt/pingente/cache"
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except OSError:
        try:
            os.makedirs(_FALLBACK, exist_ok=True)
        except OSError:
            pass
        return _FALLBACK


def _path(cfg, name):
    raw_name = name if isinstance(name, str) else ""
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw_name)
    safe = safe.strip("_-")[:MAX_CACHE_NAME_LEN].strip("_-")
    if not safe:
        safe = "default"
    return os.path.join(_base_dir(cfg), safe + ".json")


def _load_unlocked(path, default=None):
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_CACHE_FILE_BYTES:
            return default
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_unlocked(path, data):
    tmp_path = None
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=parent,
            prefix=".cache.", suffix=".tmp", delete=False
        ) as f:
            tmp_path = f.name
            json.dump(data, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
        tmp_path = None
        return True
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return False


def load(cfg, name, default=None):
    with _LOCK:
        return _load_unlocked(_path(cfg, name), default)


def save(cfg, name, data):
    with _LOCK:
        return _save_unlocked(_path(cfg, name), data)


def _entry_ts(entry):
    """Extrai timestamp numérico de uma entrada do cache, retornando 0.0 se corrompido."""
    if not isinstance(entry, dict):
        return 0.0
    raw = entry.get("t", 0.0)
    if isinstance(raw, bool):
        return 0.0
    try:
        ts = float(raw)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(ts) or math.isinf(ts):
        return 0.0
    return ts


def put(cfg, name, key, value, **meta):
    """Guarda um valor com carimbo de tempo de forma atômica e limita MAX_ENTRIES."""
    if key is None:
        return False
    k = str(key)
    if not k.strip():
        return False
    path = _path(cfg, name)
    with _LOCK:
        db = _load_unlocked(path, {})
        if not isinstance(db, dict):
            db = {}
        entry = {mk: mv for mk, mv in meta.items() if mk not in ("v", "t")}
        entry["v"] = value
        entry["t"] = time.time()
        db[k] = entry
        if len(db) > MAX_ENTRIES:
            ordered = sorted(db.items(), key=lambda kv: _entry_ts(kv[1]))
            for old_k, _ in ordered[: len(db) - MAX_ENTRIES]:
                db.pop(old_k, None)
        return _save_unlocked(path, db)


def get(cfg, name, key):
    """Devolve a entrada {'v': valor, 't': timestamp, ...} ou None."""
    db = load(cfg, name, {})
    if not isinstance(db, dict):
        return None
    entry = db.get(str(key))
    return entry if isinstance(entry, dict) else None


# Nomes usados pelos módulos
cache_get = get
cache_put = put


def idade(ts):
    """Texto curto em português para a idade de um timestamp."""
    if isinstance(ts, bool) or ts is None:
        return "há algum tempo"
    try:
        val = float(ts)
        if not math.isfinite(val):
            return "há algum tempo"
        s = max(0, int(time.time() - val))
    except (TypeError, ValueError, OverflowError):
        return "há algum tempo"
    if s < 60:
        return "há poucos segundos"
    if s < 3600:
        m = s // 60
        return f"há {m} minuto" + ("s" if m > 1 else "")
    if s < 86400:
        h = s // 3600
        return f"há {h} hora" + ("s" if h > 1 else "")
    d = s // 86400
    return f"há {d} dia" + ("s" if d > 1 else "")

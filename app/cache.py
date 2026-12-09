"""Cache local em disco para o modo offline.

Guarda a última resposta boa de cada serviço (clima, notícias, rotas,
geocodificação, rua) em JSON simples. É assim que o pingente continua
útil quando a internet cai: usa o dado salvo e avisa a idade dele.
"""
import json
import os
import threading
import time

_LOCK = threading.Lock()
_FALLBACK = "/tmp/pingente-cache"


def _base_dir(cfg):
    off = cfg.get("offline") if isinstance(cfg, dict) else None
    d = (off or {}).get("cache_dir") if isinstance(off, dict) else None
    d = d or "/opt/pingente/cache"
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
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
    return os.path.join(_base_dir(cfg), safe + ".json")


def load(cfg, name, default=None):
    try:
        with _LOCK, open(_path(cfg, name), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(cfg, name, data):
    path = _path(cfg, name)
    tmp = path + ".tmp"
    try:
        with _LOCK:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass


def put(cfg, name, key, value, **meta):
    """Guarda um valor com carimbo de tempo. Retorna True se conseguiu."""
    db = load(cfg, name, {})
    if not isinstance(db, dict):
        db = {}
    entry = {"v": value, "t": time.time()}
    entry.update(meta)
    db[str(key)] = entry
    save(cfg, name, db)
    return True


def get(cfg, name, key):
    """Devolve a entrada {'v': valor, 't': timestamp, ...} ou None."""
    db = load(cfg, name, {})
    if not isinstance(db, dict):
        return None
    return db.get(str(key))


# Nomes usados pelos módulos
cache_get = get
cache_put = put


def idade(ts):
    """Texto curto em português para a idade de um timestamp."""
    try:
        s = max(0, int(time.time() - float(ts)))
    except (TypeError, ValueError):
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

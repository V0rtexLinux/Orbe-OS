"""Memória persistente leve do Orbe-OS (histórico recente + preferências)."""
import json
import math
import os
import re
import stat
import tempfile
import threading
import time

DEFAULT_MEMORY_PATH = "/opt/pingente/memory.json"
DEFAULT_MAX_TURNS = 8
MAX_TURNS_LIMIT = 64
MAX_MEMORY_FILE_BYTES = 512 * 1024
MAX_PREFS = 32
MAX_TURN_CHARS = 500
MAX_PREF_KEY_CHARS = 64
MAX_PREF_VAL_CHARS = 200
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _clean_text(val, max_len):
    if val is None:
        return ""
    s = _CTRL_RE.sub(" ", str(val))
    return " ".join(s.split())[:max_len]


def _sanitize_max_turns(val):
    if isinstance(val, bool):
        return DEFAULT_MAX_TURNS
    try:
        n = int(val)
    except (TypeError, ValueError):
        return DEFAULT_MAX_TURNS
    return max(1, min(n, MAX_TURNS_LIMIT))


class OrbeMemory:
    def __init__(self, path=None, max_turns=DEFAULT_MAX_TURNS):
        p = path if (isinstance(path, str) and path.strip()) else os.environ.get("PINGENTE_MEMORY", "")
        self.path = p.strip() if (isinstance(p, str) and p.strip()) else DEFAULT_MEMORY_PATH
        self.max_turns = _sanitize_max_turns(max_turns)
        self.lock = threading.Lock()
        self.data = {"turns": [], "prefs": {}}
        self._load()

    def _load(self):
        try:
            if os.path.exists(self.path):
                st = os.stat(self.path)
                if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_MEMORY_FILE_BYTES:
                    return
                with open(self.path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    raw_turns = raw.get("turns")
                    clean_turns = []
                    if isinstance(raw_turns, list):
                        for item in raw_turns:
                            if not isinstance(item, dict):
                                continue
                            u = _clean_text(item.get("user"), MAX_TURN_CHARS)
                            a = _clean_text(item.get("assistant"), MAX_TURN_CHARS)
                            t_val = item.get("t", 0)
                            if isinstance(t_val, bool):
                                t_int = 0
                            else:
                                try:
                                    t_f = float(t_val)
                                    t_int = int(t_f) if math.isfinite(t_f) else 0
                                except (TypeError, ValueError, OverflowError):
                                    t_int = 0
                            clean_turns.append({"t": t_int, "user": u, "assistant": a})
                    self.data["turns"] = clean_turns[-self.max_turns:]

                    raw_prefs = raw.get("prefs")
                    clean_prefs = {}
                    seen_fold = {}
                    if isinstance(raw_prefs, dict):
                        for k, v in raw_prefs.items():
                            if not isinstance(k, str) or not isinstance(v, str):
                                continue
                            ks = _clean_text(k, MAX_PREF_KEY_CHARS)
                            vs = _clean_text(v, MAX_PREF_VAL_CHARS)
                            if not ks or not vs:
                                continue
                            kf = ks.casefold()
                            if kf in seen_fold:
                                del clean_prefs[seen_fold[kf]]
                            elif len(clean_prefs) >= MAX_PREFS:
                                break
                            clean_prefs[ks] = vs
                            seen_fold[kf] = ks
                    self.data["prefs"] = clean_prefs
        except Exception:
            pass

    def _save(self):
        tmp_path = None
        try:
            parent = os.path.dirname(os.path.abspath(self.path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=parent,
                prefix=".memory.", suffix=".tmp", delete=False
            ) as f:
                tmp_path = f.name
                json.dump(self.data, f, ensure_ascii=False, indent=2, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.path)
            tmp_path = None
            return True
        except (OSError, TypeError, ValueError):
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            return False

    def add_turn(self, user_text, assistant_text):
        with self.lock:
            self.data["turns"].append({
                "t": int(time.time()),
                "user": _clean_text(user_text, MAX_TURN_CHARS),
                "assistant": _clean_text(assistant_text, MAX_TURN_CHARS),
            })
            self.data["turns"] = self.data["turns"][-self.max_turns:]
            self._save()

    def recent_messages(self, limit=None):
        with self.lock:
            if limit is None:
                n = self.max_turns
            elif isinstance(limit, bool):
                n = self.max_turns
            else:
                try:
                    n = int(limit)
                except (TypeError, ValueError):
                    n = self.max_turns
            if n <= 0:
                return []
            turns = self.data["turns"][-n:]
            msgs = []
            for t in turns:
                if not isinstance(t, dict):
                    continue
                u = t.get("user")
                if isinstance(u, str) and u.strip():
                    msgs.append({"role": "user", "content": u})
                a = t.get("assistant")
                if isinstance(a, str) and a.strip():
                    msgs.append({"role": "assistant", "content": a})
            return msgs

    def set_pref(self, key, value):
        if not isinstance(key, str) or not isinstance(value, str):
            return False
        ks = _clean_text(key, MAX_PREF_KEY_CHARS)
        vs = _clean_text(value, MAX_PREF_VAL_CHARS)
        if not ks or not vs:
            return False
        with self.lock:
            ks_low = ks.casefold()
            existing_key = None
            for existing in self.data["prefs"]:
                if existing.casefold() == ks_low:
                    existing_key = existing
                    break
            if existing_key is not None and existing_key != ks:
                del self.data["prefs"][existing_key]
            elif existing_key is None and len(self.data["prefs"]) >= MAX_PREFS:
                oldest = next(iter(self.data["prefs"]))
                del self.data["prefs"][oldest]
            self.data["prefs"][ks] = vs
            return self._save()

    def delete_pref(self, key):
        if not isinstance(key, str):
            return False
        ks = key.strip()[:MAX_PREF_KEY_CHARS]
        if not ks:
            return False
        with self.lock:
            target = None
            if ks in self.data["prefs"]:
                target = ks
            else:
                ks_low = ks.casefold()
                for existing in self.data["prefs"]:
                    if existing.casefold() == ks_low:
                        target = existing
                        break
            if target is None:
                return False
            del self.data["prefs"][target]
            return self._save()

    def get_prefs(self):
        with self.lock:
            return dict(self.data["prefs"])

    def summary(self):
        prefs = self.get_prefs()
        if not prefs:
            return ""
        parts = [f"{k}: {v}" for k, v in prefs.items()]
        return "Preferências salvas do usuário: " + "; ".join(parts) + "."

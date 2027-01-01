"""Ponte serial resiliente entre Pi Zero 2 W e tela ESP32-S3 AMOLED (/dev/ttyACM0)."""
import collections
import errno
import json
import math
import os
import re
import select
try:
    import termios
except ImportError:
    termios = None
import threading
import time

DEFAULT_DEVICES = ["/dev/ttyACM0", "/dev/ttyUSB0"]
DEFAULT_TIMEOUT_S = 2.0
MAX_TIMEOUT_S = 30.0
RECONNECT_INTERVAL_S = 3.0
MAX_PENDING_EVENTS = 64
MAX_RX_BUF_BYTES = 16384
MAX_TX_BYTES = 4096
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _sanitize_devices(val):
    if isinstance(val, (list, tuple)):
        devs = []
        seen = set()
        for d in val:
            if not isinstance(d, str):
                continue
            cleaned = _CTRL_RE.sub("", d).strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                devs.append(cleaned)
        if devs:
            return devs
    return list(DEFAULT_DEVICES)


def _sanitize_timeout(val):
    if isinstance(val, bool):
        return DEFAULT_TIMEOUT_S
    try:
        t = float(val)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_S
    if not math.isfinite(t) or t <= 0:
        return DEFAULT_TIMEOUT_S
    return min(t, MAX_TIMEOUT_S)


class ScreenSerial:
    def __init__(self, cfg):
        s = cfg.get("screen") if isinstance(cfg, dict) else None
        if not isinstance(s, dict):
            s = {}
        self.devices = _sanitize_devices(s.get("devices"))
        self.timeout = _sanitize_timeout(s.get("timeout", DEFAULT_TIMEOUT_S))
        self.fd = None
        self.lock = threading.Lock()
        self._stop_event = threading.Event()
        self._last_state = None
        self._reconnect_thread = None
        self._rx_buf = b""
        self._pending_events = collections.deque(maxlen=MAX_PENDING_EVENTS)

    def _close_locked(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        self._rx_buf = b""

    def close(self):
        """Encerra a ponte serial e interrompe o worker de reconexão."""
        self._stop_event.set()
        with self.lock:
            self._close_locked()
            t = self._reconnect_thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.0)

    def _open(self):
        if termios is None:
            return False
        if self._stop_event.is_set():
            return False
        if self.fd is not None:
            return True
        for path in self.devices:
            fd = None
            try:
                fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
                a = termios.tcgetattr(fd)
                a[2] = (a[2] & ~(termios.CSIZE | termios.PARENB | termios.CSTOPB)) | termios.CS8 | termios.CREAD | termios.CLOCAL
                a[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG)
                a[6][termios.VMIN] = 0
                a[6][termios.VTIME] = 1
                termios.cfsetispeed(a, termios.B115200)
                termios.cfsetospeed(a, termios.B115200)
                termios.tcsetattr(fd, termios.TCSANOW, a)
                try:
                    termios.tcflush(fd, termios.TCIOFLUSH)
                except (OSError, termios.error):
                    pass
                self.fd = fd
                self._rx_buf = b""
                return True
            except (OSError, termios.error):
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
        return False

    def _ensure_reconnect_worker(self):
        if self._stop_event.is_set():
            return
        if self._reconnect_thread and self._reconnect_thread.is_alive():
            return

        def worker():
            while not self._stop_event.is_set():
                if self._stop_event.wait(RECONNECT_INTERVAL_S):
                    return
                with self.lock:
                    if self._stop_event.is_set() or self.fd is not None:
                        return
                    if self._open():
                        st = dict(self._last_state) if isinstance(self._last_state, dict) else None
                        break
            else:
                return
            if st and not self._stop_event.is_set():
                self.send("eyes", st)

        self._reconnect_thread = threading.Thread(target=worker, daemon=True)
        self._reconnect_thread.start()

    def _write_all_locked(self, payload, deadline):
        view = memoryview(payload)
        sent = 0
        total = len(payload)
        while sent < total:
            try:
                n = os.write(self.fd, view[sent:])
                if n <= 0:
                    raise OSError("short write")
                sent += n
            except BlockingIOError:
                rem = deadline - time.monotonic()
                if rem <= 0 or not select.select([], [self.fd], [], min(0.1, rem))[1]:
                    raise OSError("write timeout")
            except OSError as e:
                if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    rem = deadline - time.monotonic()
                    if rem <= 0 or not select.select([], [self.fd], [], min(0.1, rem))[1]:
                        raise OSError("write timeout")
                else:
                    raise

    def _append_rx_locked(self, chunk):
        self._rx_buf += chunk
        if len(self._rx_buf) > MAX_RX_BUF_BYTES:
            if b"\n" not in self._rx_buf:
                self._rx_buf = b""
            else:
                self._rx_buf = self._rx_buf[-MAX_RX_BUF_BYTES:]

    def _drain_lines_locked(self):
        if b"\n" not in self._rx_buf:
            if len(self._rx_buf) > MAX_RX_BUF_BYTES:
                self._rx_buf = b""
            return []
        parts = self._rx_buf.split(b"\n")
        self._rx_buf = parts[-1]
        if len(self._rx_buf) > MAX_RX_BUF_BYTES:
            self._rx_buf = b""
        return [p.strip() for p in parts[:-1] if p.strip()]

    def send(self, screen, data=None):
        if not isinstance(screen, str) or not screen.strip():
            return {"error": "invalid_payload"}
        if data is not None and not isinstance(data, dict):
            return {"error": "invalid_payload"}
        try:
            payload = (
                json.dumps({"screen": screen, "data": data or {}}, separators=(",", ":"), allow_nan=False) + "\n"
            ).encode()
        except (TypeError, ValueError):
            return {"error": "invalid_payload"}
        if len(payload) > MAX_TX_BYTES:
            return {"error": "payload_too_large"}

        with self.lock:
            if self._stop_event.is_set():
                return {"error": "screen_closed"}
            if screen == "eyes" and isinstance(data, dict):
                if self._last_state is None:
                    self._last_state = dict(data)
                else:
                    self._last_state.update(data)
            if not self._open():
                self._ensure_reconnect_worker()
                return {"error": "screen_disconnected"}
            try:
                end = time.monotonic() + self.timeout
                self._write_all_locked(payload, end)
                def _pop_reply():
                    first_reply = None
                    for line in self._drain_lines_locked():
                        try:
                            msg = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(msg, dict) and "event" in msg:
                            self._pending_events.append(msg)
                        elif first_reply is None:
                            first_reply = msg
                    return first_reply

                while time.monotonic() < end:
                    reply = _pop_reply()
                    if reply is not None:
                        return reply
                    rem = end - time.monotonic()
                    if rem <= 0:
                        break
                    if select.select([self.fd], [], [], min(0.1, rem))[0]:
                        try:
                            chunk = os.read(self.fd, 4096)
                        except OSError as e:
                            if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                                continue
                            raise
                        if not chunk:
                            self._close_locked()
                            self._ensure_reconnect_worker()
                            return {"error": "screen_io"}
                        self._append_rx_locked(chunk)
                        reply = _pop_reply()
                        if reply is not None:
                            return reply
                return {"error": "screen_timeout"}
            except (OSError, ValueError, json.JSONDecodeError):
                self._close_locked()
                self._ensure_reconnect_worker()
                return {"error": "screen_io"}

    def set_state(self, state, **extra):
        """Atalho para estados expressivos dos olhos."""
        if not isinstance(state, str) or not state.strip():
            return {"error": "invalid_payload"}
        data = {"state": state.strip()}
        data.update(extra)
        return self.send("eyes", data)

    def set_online(self, is_online):
        """Atualiza o indicador discreto online/offline na base da tela circular."""
        return self.send("eyes", {"online": bool(is_online)})

    def poll_event(self):
        """Leitura nao bloqueante de eventos assincronos do ESP32-S3."""
        with self.lock:
            if self._pending_events:
                return self._pending_events.popleft()
            if self._stop_event.is_set():
                return None
            if self.fd is None:
                if self._reconnect_thread and self._reconnect_thread.is_alive():
                    return None
                if not self._open():
                    self._ensure_reconnect_worker()
                    return None
            try:
                if select.select([self.fd], [], [], 0)[0]:
                    raw = os.read(self.fd, 4096)
                    if not raw:
                        self._close_locked()
                        self._ensure_reconnect_worker()
                        return None
                    self._append_rx_locked(raw)
                    for line in self._drain_lines_locked():
                        try:
                            msg = json.loads(line)
                            if isinstance(msg, dict) and "event" in msg:
                                self._pending_events.append(msg)
                        except ValueError:
                            continue
            except OSError as e:
                if e.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                    self._close_locked()
                    self._ensure_reconnect_worker()
            if self._pending_events:
                return self._pending_events.popleft()
        return None

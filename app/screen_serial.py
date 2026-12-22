import json, os, select, termios, threading, time

class ScreenSerial:
    def __init__(self, cfg):
        s = cfg.get("screen", {})
        self.devices = s.get("devices", ["/dev/ttyACM0", "/dev/ttyUSB0"])
        self.timeout = float(s.get("timeout", 2.0)); self.fd = None; self.lock = threading.Lock()
    def _open(self):
        if self.fd is not None: return True
        for path in self.devices:
            try:
                fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
                a = termios.tcgetattr(fd); a[2] = (a[2] & ~(termios.CSIZE|termios.PARENB|termios.CSTOPB)) | termios.CS8 | termios.CREAD | termios.CLOCAL
                a[3] &= ~(termios.ICANON|termios.ECHO|termios.ISIG); a[6][termios.VMIN] = 0; a[6][termios.VTIME] = 1
                termios.cfsetispeed(a, termios.B115200); termios.cfsetospeed(a, termios.B115200); termios.tcsetattr(fd, termios.TCSANOW, a)
                self.fd = fd; return True
            except OSError: pass
        return False
    def send(self, screen, data=None):
        with self.lock:
            if not self._open(): return {"error":"screen_disconnected"}
            try:
                os.write(self.fd, (json.dumps({"screen":screen,"data":data or {}}, separators=(",",":"))+"\n").encode())
                end, buf = time.monotonic()+self.timeout, b""
                while time.monotonic() < end:
                    if select.select([self.fd], [], [], .1)[0]:
                        buf += os.read(self.fd, 4096)
                        if b"\n" in buf: return json.loads(buf.split(b"\n",1)[0])
                return {"error":"screen_timeout"}
            except (OSError, ValueError, json.JSONDecodeError):
                try: os.close(self.fd)
                except OSError: pass
                self.fd = None; return {"error":"screen_io"}

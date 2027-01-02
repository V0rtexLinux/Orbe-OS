#!/usr/bin/env python3
"""orbe-bridge: Orbe <-> Grok Bot. Todas as conexões externas são de saída."""
from __future__ import annotations

import argparse
import array
import asyncio
import base64
import binascii
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import sys
import time
import uuid
import wave
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, FormData, WSMsgType, web

ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger("orbe-bridge")
RATE = 16000
BYTES_PER_SEC = RATE * 2
MAX_RECORD_BYTES = BYTES_PER_SEC * 16
MODELS_DIR = ROOT / "models"
PIPER_VOICES_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
PIPER_VOICES_API = "https://huggingface.co/api/models/rhasspy/piper-voices/tree/main"
GROQ_STT_URL_DEFAULT = "https://api.groq.com/openai/v1"
DEFAULT_PIPER_VOICE = "pt_BR-faber-medium"
# SHA-256 oficiais do repositório rhasspy/piper-voices (LFS oid do .onnx).
PINNED_PIPER_HASHES = {
    "pt_BR-faber-medium": {
        "onnx": "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc",
        "json": "6b6801319e5a70aa4d75c63343515f55d1cd671ecd1ac511586bc16216812261",
    },
}
FACES = ("idle", "neutral", "listening", "thinking", "speaking", "happy", "curious",
         "yawn", "sleep", "error", "sad", "angry", "surprised", "sleepy", "looking",
         "dizzy", "waiting", "squeeze", "unimpressed", "shifty", "judgy", "confused", "love", "tickle")
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


class BridgeError(Exception):
    pass


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise BridgeError(f"Linha {number} inválida em {path.name}")
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def valid_id(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value))


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


@dataclass
class Config:
    devices: dict[str, str] = field(default_factory=dict)
    webhook_url: str = ""
    webhook_secret: str = ""
    mcp_secret: str = ""
    speech: str = "xai"
    xai_key: str = ""
    xai_base: str = "https://api.x.ai/v1"
    voice: str = "eve"
    groq_key: str = ""
    groq_base: str = GROQ_STT_URL_DEFAULT
    groq_stt_model: str = "whisper-large-v3-turbo"
    piper_voice: str = DEFAULT_PIPER_VOICE
    port: int = 8787
    servos: bool = False
    reply_timeout: float = 180.0
    body_gap: float = 8.0

    @classmethod
    def load(cls, path: Path = ROOT / ".env") -> "Config":
        v = read_env(path)
        v.update({k: val for k, val in os.environ.items()
                  if k.startswith("ORBE_") or k in ("XAI_API_KEY", "GROQ_API_KEY")})
        device = v.get("ORBE_DEVICE_ID", "orbe").strip()
        devices = {device: v.get("ORBE_DEVICE_TOKEN", "").strip()}
        extra = v.get("ORBE_EXTRA_DEVICES", "").strip()
        if extra:
            for item in extra.split(","):
                if ":" not in item:
                    raise BridgeError("ORBE_EXTRA_DEVICES deve ser id:token,id2:token2")
                k, token = (x.strip() for x in item.split(":", 1))
                if k in devices:
                    raise BridgeError("Identificador de dispositivo repetido")
                devices[k] = token
        try:
            c = cls(
                devices=devices,
                webhook_url=v.get("ORBE_WEBHOOK_URL", "").strip(),
                webhook_secret=v.get("ORBE_WEBHOOK_SECRET", "").strip(),
                mcp_secret=v.get("ORBE_MCP_SECRET", "").strip(),
                speech=v.get("ORBE_SPEECH", "groq_piper").strip().lower(),
                xai_key=v.get("XAI_API_KEY", "").strip(),
                xai_base=v.get("ORBE_XAI_BASE_URL", "https://api.x.ai/v1").strip().rstrip("/"),
                voice=v.get("ORBE_TTS_VOICE", "eve").strip() or "eve",
                groq_key=v.get("GROQ_API_KEY", "").strip(),
                groq_base=v.get("ORBE_GROQ_BASE_URL", GROQ_STT_URL_DEFAULT).strip().rstrip("/"),
                groq_stt_model=v.get("ORBE_GROQ_STT_MODEL", "whisper-large-v3-turbo").strip()
                or "whisper-large-v3-turbo",
                piper_voice=(v.get("ORBE_PIPER_VOICE", DEFAULT_PIPER_VOICE).strip()
                             or DEFAULT_PIPER_VOICE),
                port=int(v.get("ORBE_PORT", "8787")),
                servos=v.get("ORBE_ENABLE_SERVOS", "0").strip() == "1",
                reply_timeout=float(v.get("ORBE_REPLY_TIMEOUT", "180")),
                body_gap=float(v.get("ORBE_BODY_GAP", "8")),
            )
        except ValueError as e:
            raise BridgeError("ORBE_PORT ou ORBE_REPLY_TIMEOUT inválido") from e
        c.validate()
        return c

    def validate(self, allow_local_http: bool = False) -> None:
        def secret(name: str, value: str, minimum: int = 32) -> None:
            if len(value) < minimum or any(ord(ch) <= 32 or ord(ch) >= 127 for ch in value):
                raise BridgeError(f"{name} ausente ou inválido (mínimo {minimum} caracteres)")
        if not self.devices:
            raise BridgeError("Nenhum dispositivo configurado")
        for k, token in self.devices.items():
            if not valid_id(k):
                raise BridgeError("Identificador de dispositivo inválido")
            secret(f"Token do dispositivo {k}", token)
        secret("ORBE_MCP_SECRET", self.mcp_secret)
        secret("ORBE_WEBHOOK_SECRET", self.webhook_secret, 16)
        tokens = list(self.devices.values()) + [self.mcp_secret, self.webhook_secret]
        if len(set(tokens)) != len(tokens):
            raise BridgeError("Use segredos diferentes para dispositivos, webhook e MCP")
        if self.speech not in ("xai", "mock", "groq_piper"):
            raise BridgeError("ORBE_SPEECH deve ser groq_piper, xai ou mock")
        if self.speech == "xai" and not self.xai_key:
            raise BridgeError("XAI_API_KEY ausente em bridge/.env")
        if self.speech == "groq_piper" and not self.groq_key:
            raise BridgeError("GROQ_API_KEY ausente em bridge/.env")
        if self.speech == "groq_piper":
            self.piper_voice = normalize_piper_voice(self.piper_voice)
            if not self.groq_stt_model or any(ord(ch) <= 32 for ch in self.groq_stt_model):
                raise BridgeError("ORBE_GROQ_STT_MODEL inválido")
        urls = [("ORBE_WEBHOOK_URL", self.webhook_url)]
        if self.speech == "xai":
            urls.append(("ORBE_XAI_BASE_URL", self.xai_base))
        if self.speech == "groq_piper":
            urls.append(("ORBE_GROQ_BASE_URL", self.groq_base))
        for name, url in urls:
            u = urlsplit(url)
            local = allow_local_http and u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")
            if not u.hostname or u.username or u.password or (u.scheme != "https" and not local):
                raise BridgeError(f"{name} deve ser uma URL HTTPS")
        if not 1 <= self.port <= 65535 or self.reply_timeout <= 0:
            raise BridgeError("Porta ou tempo de resposta inválido")


def wav_bytes(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return out.getvalue()


def normalize_piper_voice(name: str) -> str:
    value = (name or "").strip() or DEFAULT_PIPER_VOICE
    if value in ("faber-medium", "faber", "pt_BR-faber-medium"):
        return DEFAULT_PIPER_VOICE
    if not re.fullmatch(r"[a-z]{2}_[A-Z]{2}-[A-Za-z0-9_]+-[a-z0-9_]+", value):
        raise BridgeError("ORBE_PIPER_VOICE inválida")
    return value


def piper_voice_relpath(voice_id: str) -> str:
    locale, speaker, quality = voice_id.split("-", 2)
    family = locale.split("_", 1)[0]
    return f"{family}/{locale}/{speaker}/{quality}/{voice_id}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resample_pcm16(pcm: bytes, src_rate: int, dst_rate: int = RATE) -> bytes:
    if src_rate <= 0 or dst_rate <= 0:
        raise BridgeError("Taxa de amostragem inválida")
    if len(pcm) % 2:
        raise BridgeError("Áudio PCM inválido da síntese de voz")
    if src_rate == dst_rate or not pcm:
        return pcm
    src = array.array("h")
    src.frombytes(pcm)
    n_src = len(src)
    n_dst = max(1, int(round(n_src * dst_rate / src_rate)))
    dst = array.array("h")
    if n_src == 1 or n_dst == 1:
        dst.extend([src[0]] * n_dst)
        return dst.tobytes()
    last = n_src - 1
    span = n_dst - 1
    for i in range(n_dst):
        pos = i * last / span
        left = int(pos)
        frac = pos - left
        a = src[left]
        b = src[left + 1] if left < last else a
        dst.append(int(a + (b - a) * frac))
    return dst.tobytes()


def pcm_from_wav(data: bytes) -> tuple[bytes, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            pcm = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as e:
        raise BridgeError("WAV inválido da síntese de voz") from e
    if channels != 1 or width != 2 or rate <= 0:
        raise BridgeError("Formato WAV inesperado da síntese de voz")
    if not pcm or len(pcm) % 2:
        raise BridgeError("Áudio PCM inválido da síntese de voz")
    return resample_pcm16(pcm, rate, RATE), rate


def import_piper_voice():
    try:
        from piper_tts import PiperVoice
        return PiperVoice
    except ImportError:
        try:
            from piper import PiperVoice
            return PiperVoice
        except ImportError as e:
            raise BridgeError(
                "Pacote piper-tts ausente. No Windows: "
                r".\.venv\Scripts\python.exe -m pip install piper-tts==1.9.3"
            ) from e


def synthesize_piper_wav(voice, text: str) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav_file:
        voice.synthesize_wav(text, wav_file)
    return out.getvalue()



BODY_TEXT = {
    "heat_near": "Senti cosquinha: um calor chegou perto de mim.",
    "too_hot": "Estou quente demais. Afaste a fonte de calor. Solde somente comigo desligado.",
    "part_added": "Notei uma peca nova.",
    "part_removed": "Uma peca saiu.",
    "boot_diff": "Meu corpo mudou desde a ultima vez.",
    "power_vbus_in": "Entrou energia externa.",
    "power_vbus_out": "A energia externa saiu.",
    "power_battery_in": "A bateria foi conectada.",
    "power_battery_out": "A bateria foi desconectada.",
    "power_charge_start": "Comecei a carregar.",
    "power_charge_stop": "Parei de carregar.",
    "power_battery_low": "Minha bateria esta baixa.",
    "imu_shake": "Alguem me chacoalhou.",
    "imu_tap": "Levei uma batidinha.",
    "imu_vibration": "Senti vibracao de parafusadeira.",
    "imu_flip": "Me viraram.",
    "imu_pickup": "Me pegaram.",
    "touch_poke": "Me cutucaram na tela.",
    "touch_hold": "Seguraram minha tela.",
    "connection_made": "Uma conexao foi feita.",
    "connection_lost": "Uma conexao se soltou.",
    "connection_wrong": "Tem uma conexao errada.",
}
CRITICAL_BODY = {"too_hot", "connection_wrong"}


def body_description(event: dict) -> str:
    name = str(event.get("name", ""))
    text = event.get("text")
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    if name == "connection_made":
        pin = data.get("pin", "um pino")
        part = data.get("part", "uma peca")
        gpio = data.get("gpio")
        where = f" no GPIO{gpio}" if isinstance(gpio, int) else ""
        base = f"Senti {pin} de {part}{where}!"
        nxt = data.get("next")
        if isinstance(nxt, str) and nxt:
            base += " " + nxt
        return base
    if name == "connection_wrong":
        reason = data.get("reason", "ligacao diferente do plano")
        return f"Atencao: conexao errada, {reason}. Pare e confira antes de continuar."
    if name == "boot_diff" and isinstance(data.get("diff"), str) and data["diff"]:
        return "Desde a ultima vez, " + data["diff"] + "."
    if isinstance(text, str) and text and name not in BODY_TEXT:
        return text[:300]
    return BODY_TEXT.get(name, "Senti alguma coisa no meu corpo.")


class Speech:
    def __init__(self, cfg: Config, session: ClientSession):
        self.cfg, self.session = cfg, session
        self._piper = None
        self._piper_lock = asyncio.Lock()

    async def prepare(self) -> None:
        if self.cfg.speech != "groq_piper":
            return
        try:
            import_piper_voice()
        except BridgeError as e:
            LOG.error("Piper indisponível: %s", e)
            raise
        try:
            await self.ensure_piper()
            LOG.info("Piper pronto com a voz %s", self.cfg.piper_voice)
        except Exception as e:
            LOG.warning("Piper ainda não está pronto (%s). A voz será preparada na primeira fala.",
                        e if isinstance(e, BridgeError) else type(e).__name__)

    async def post(self, endpoint: str, **kwargs):
        try:
            async with self.session.post(
                f"{self.cfg.xai_base}/{endpoint}",
                headers={"Authorization": f"Bearer {self.cfg.xai_key}"},
                allow_redirects=False,
                timeout=ClientTimeout(total=60),
                **kwargs,
            ) as r:
                if r.status < 200 or r.status >= 300:
                    raise BridgeError(f"Serviço de fala {endpoint}: HTTP {r.status}")
                data = await r.read()
                return data, r.headers.get("Content-Type", "").lower()
        except (ClientError, asyncio.TimeoutError) as e:
            raise BridgeError(f"Serviço de fala {endpoint} indisponível") from e

    async def groq_transcribe(self, pcm: bytes) -> str:
        form = FormData()
        form.add_field("model", self.cfg.groq_stt_model)
        form.add_field("language", "pt")
        form.add_field("response_format", "json")
        form.add_field("temperature", "0")
        form.add_field("prompt", "Orbe")
        form.add_field("file", wav_bytes(pcm), filename="orbe.wav", content_type="audio/wav")
        try:
            async with self.session.post(
                f"{self.cfg.groq_base}/audio/transcriptions",
                data=form,
                headers={"Authorization": f"Bearer {self.cfg.groq_key}"},
                allow_redirects=False,
                timeout=ClientTimeout(total=60),
            ) as r:
                retry_after = (r.headers.get("retry-after") or r.headers.get("Retry-After") or "").strip()
                if r.status == 429:
                    wait = retry_after or "alguns"
                    LOG.warning(
                        "Groq STT: HTTP 429, retry-after=%s. Plano gratuito: cerca de 10 req/min e 100/dia.",
                        retry_after or "ausente",
                    )
                    raise BridgeError(f"Limite da Groq atingido; tente novamente em {wait} s")
                if r.status < 200 or r.status >= 300:
                    raise BridgeError(f"Serviço de fala groq: HTTP {r.status}")
                data = await r.read()
        except BridgeError:
            raise
        except (ClientError, asyncio.TimeoutError) as e:
            raise BridgeError("Serviço de fala groq indisponível") from e
        try:
            text = json.loads(data)["text"]
            if not isinstance(text, str):
                raise ValueError()
            return text.strip()
        except (ValueError, KeyError, TypeError) as e:
            raise BridgeError("Resposta inválida da transcrição") from e

    async def piper_hashes(self, voice_id: str) -> dict[str, str]:
        pinned = PINNED_PIPER_HASHES.get(voice_id)
        if pinned:
            return pinned
        locale, speaker, quality = voice_id.split("-", 2)
        family = locale.split("_", 1)[0]
        url = f"{PIPER_VOICES_API}/{family}/{locale}/{speaker}/{quality}"
        try:
            async with self.session.get(url, timeout=ClientTimeout(total=30)) as r:
                if r.status != 200:
                    raise BridgeError(f"Não foi possível consultar a voz Piper {voice_id}")
                items = await r.json()
        except BridgeError:
            raise
        except (ClientError, asyncio.TimeoutError, ValueError) as e:
            raise BridgeError(f"Não foi possível consultar a voz Piper {voice_id}") from e
        hashes: dict[str, str] = {}
        if not isinstance(items, list):
            raise BridgeError(f"Catálogo Piper inválido para {voice_id}")
        for item in items:
            if not isinstance(item, dict):
                continue
            path = str(item.get("path", ""))
            if path.endswith(".onnx") and isinstance(item.get("lfs"), dict):
                oid = item["lfs"].get("oid")
                if isinstance(oid, str) and len(oid) == 64:
                    hashes["onnx"] = oid
            elif path.endswith(".onnx.json"):
                oid = item.get("oid")
                # O JSON pequeno não usa LFS; o SHA-256 será conferido após o download se conhecido.
                if isinstance(item.get("lfs"), dict) and isinstance(item["lfs"].get("oid"), str):
                    hashes["json"] = item["lfs"]["oid"]
        if "onnx" not in hashes:
            raise BridgeError(f"Voz Piper {voice_id} não encontrada no repositório oficial")
        return hashes

    async def download_voice_file(self, url: str, dest: Path, expected: str | None) -> None:
        if dest.exists() and (not expected or sha256_file(dest) == expected):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        digest = hashlib.sha256()
        try:
            async with self.session.get(url, timeout=ClientTimeout(total=300)) as r:
                if r.status != 200:
                    raise BridgeError(f"Download da voz Piper falhou: HTTP {r.status}")
                with tmp.open("wb") as f:
                    async for chunk in r.content.iter_chunked(1 << 16):
                        digest.update(chunk)
                        f.write(chunk)
        except BridgeError:
            tmp.unlink(missing_ok=True)
            raise
        except (ClientError, asyncio.TimeoutError, OSError) as e:
            tmp.unlink(missing_ok=True)
            raise BridgeError("Download da voz Piper indisponível") from e
        if expected and digest.hexdigest() != expected:
            tmp.unlink(missing_ok=True)
            raise BridgeError("Checksum inválido do modelo Piper")
        tmp.replace(dest)

    async def ensure_voice_files(self) -> tuple[Path, Path]:
        voice_id = normalize_piper_voice(self.cfg.piper_voice)
        rel = piper_voice_relpath(voice_id)
        onnx = MODELS_DIR / f"{voice_id}.onnx"
        config = MODELS_DIR / f"{voice_id}.onnx.json"
        hashes = await self.piper_hashes(voice_id)
        LOG.info("Preparando voz Piper %s em %s", voice_id, MODELS_DIR)
        await self.download_voice_file(f"{PIPER_VOICES_BASE}/{rel}.onnx", onnx, hashes.get("onnx"))
        await self.download_voice_file(f"{PIPER_VOICES_BASE}/{rel}.onnx.json", config, hashes.get("json"))
        return onnx, config

    async def ensure_piper(self):
        if self._piper is not None:
            return self._piper
        async with self._piper_lock:
            if self._piper is not None:
                return self._piper
            PiperVoice = import_piper_voice()
            onnx, config = await self.ensure_voice_files()
            try:
                self._piper = await asyncio.to_thread(PiperVoice.load, str(onnx), str(config))
            except Exception as e:
                raise BridgeError("Falha ao carregar o modelo Piper") from e
            return self._piper

    async def tts_piper(self, text: str) -> bytes:
        voice = await self.ensure_piper()
        chunks = split_text(text)
        result = bytearray()
        for chunk in chunks:
            try:
                wav = await asyncio.to_thread(synthesize_piper_wav, voice, chunk)
            except BridgeError:
                raise
            except Exception as e:
                raise BridgeError("Falha na síntese Piper") from e
            pcm, _ = pcm_from_wav(wav)
            result += pcm
            if len(result) > BYTES_PER_SEC * 120:
                raise BridgeError("Resposta de voz muito longa")
        if not result:
            raise BridgeError("Áudio PCM inválido da síntese de voz")
        return bytes(result)

    async def stt(self, pcm: bytes) -> str:
        if self.cfg.speech == "mock":
            return "Olá, Orbe. Este é um teste."
        if self.cfg.speech == "groq_piper":
            if not self.cfg.groq_key:
                LOG.error("GROQ_API_KEY ausente; a transcrição Groq não pode continuar")
                raise BridgeError("GROQ_API_KEY ausente em bridge/.env")
            return await self.groq_transcribe(pcm)
        form = FormData()
        form.add_field("model", "grok-voice-transcribe-2.0")
        form.add_field("language", "pt-BR")
        form.add_field("format", "true")
        form.add_field("keyterm", "Orbe")
        form.add_field("file", wav_bytes(pcm), filename="orbe.wav", content_type="audio/wav")
        data, _ = await self.post("stt", data=form)
        try:
            text = json.loads(data)["text"]
            if not isinstance(text, str):
                raise ValueError()
            return text.strip()
        except (ValueError, KeyError, TypeError) as e:
            raise BridgeError("Resposta inválida da transcrição") from e

    async def tts(self, text: str) -> bytes:
        if self.cfg.speech == "mock":
            import math
            n = min(RATE, 3200 + 800 * len(text.split()))
            out = bytearray()
            for i in range(n):
                out += int(6000 * math.sin(2 * math.pi * 440 * i / RATE)).to_bytes(2, "little", signed=True)
            return bytes(out)
        if self.cfg.speech == "groq_piper":
            try:
                return await self.tts_piper(text)
            except BridgeError as e:
                LOG.error("Piper TTS indisponível: %s", e)
                raise
        chunks = split_text(text)
        result = bytearray()
        for chunk in chunks:
            data, content = await self.post("tts", json={
                "text": chunk,
                "voice_id": self.cfg.voice,
                "language": "pt-BR",
                "output_format": {"codec": "pcm", "sample_rate": RATE},
            })
            if "json" in content:
                try:
                    obj = json.loads(data)
                    data = base64.b64decode(obj["audio"], validate=True)
                except (ValueError, KeyError, TypeError, binascii.Error) as e:
                    raise BridgeError("Resposta inválida da síntese de voz") from e
            if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
                try:
                    with wave.open(io.BytesIO(data), "rb") as w:
                        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                            raise BridgeError("Formato WAV inesperado da síntese de voz")
                        data = w.readframes(w.getnframes())
                except (wave.Error, EOFError) as e:
                    raise BridgeError("WAV inválido da síntese de voz") from e
            if not data or len(data) % 2:
                raise BridgeError("Áudio PCM inválido da síntese de voz")
            result += data
            if len(result) > BYTES_PER_SEC * 120:
                raise BridgeError("Resposta de voz muito longa")
        return bytes(result)


def split_text(text: str, limit: int = 700) -> list[str]:
    text = " ".join(text.split())
    chunks = []
    while len(text) > limit:
        cut = -1
        for m in re.finditer(r"[.!?](?:\s|$)", text[:limit]):
            cut = m.start() + 1
        if cut < limit // 3:
            cut = text.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        chunks.append(text)
    return chunks


@dataclass
class Clip:
    text: str
    face: str
    done: asyncio.Future | None = None


class Device:
    def __init__(self, bridge: "Bridge", ws: web.WebSocketResponse, device_id: str, servos: bool):
        self.bridge, self.ws, self.id = bridge, ws, device_id
        self.servos = servos
        self.recording = False
        self.audio = bytearray()
        self.emergency = False
        self.generation = 0
        self.face = "idle"
        self.last_activity = time.monotonic()
        self.queue: asyncio.Queue[Clip] = asyncio.Queue(maxsize=5)
        self.worker = asyncio.create_task(self.play_loop())
        self.current: asyncio.Task | None = None
        self.played: dict[int, asyncio.Future] = {}
        self.servos_pending: dict[int, asyncio.Future] = {}
        self.counter = 0
        self.send_lock = asyncio.Lock()
        self.transcription: asyncio.Task | None = None
        self.timeout: asyncio.Task | None = None
        self.closed = False
        self.assembly = False
        self.body_pending: list[dict] = []
        self.body_last = 0.0
        self.body_task: asyncio.Task | None = None

    def next_id(self) -> int:
        self.counter += 1
        return self.counter

    async def send(self, data: dict | bytes) -> None:
        if self.closed or self.ws.closed:
            raise BridgeError("Dispositivo desconectado")
        try:
            async with self.send_lock:
                if isinstance(data, bytes):
                    await asyncio.wait_for(self.ws.send_bytes(data), 10)
                else:
                    await asyncio.wait_for(self.ws.send_json(data), 10)
        except (ConnectionError, RuntimeError, asyncio.TimeoutError) as e:
            raise BridgeError("Falha ao enviar para o dispositivo") from e

    async def set_face(self, state: str) -> None:
        if self.emergency:
            raise BridgeError("Emergência ativa no dispositivo")
        await self.send({"type": "face", "state": state})
        self.face = state
        self.last_activity = time.monotonic()

    async def interrupt(self, notify: bool = True) -> None:
        """Interrompe fala e processamento da gravação anterior."""
        self.generation += 1
        tasks = []
        if self.transcription and not self.transcription.done():
            tasks.append(self.transcription)
        if self.current and not self.current.done():
            tasks.append(self.current)
        for t in tasks:
            t.cancel()
        while not self.queue.empty():
            self.queue.get_nowait()
        if self.timeout:
            self.timeout.cancel()
            self.timeout = None
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if notify and not self.closed:
            await self.send({"type": "stop"})

    async def play_loop(self) -> None:
        while True:
            clip = await self.queue.get()
            self.current = asyncio.create_task(self.play(clip))
            try:
                await self.current
            except asyncio.CancelledError:
                if self.closed or asyncio.current_task().cancelling():
                    self.current.cancel()
                    raise
            finally:
                self.current = None

    async def play(self, clip: Clip) -> None:
        try:
            pcm = await self.bridge.speech.tts(clip.text)
            if self.emergency:
                return
            # Se a conversão terminou enquanto há outra gravação, não reproduzir.
            if self.recording:
                return
            pid = self.next_id()
            fut = asyncio.get_running_loop().create_future()
            self.played[pid] = fut
            await self.send({"type": "play.start", "id": pid, "face": clip.face})
            self.face = "speaking"
            start = time.monotonic()
            chunk = 4096
            lead = BYTES_PER_SEC  # Envia no máximo cerca de 1 s à frente.
            for off in range(0, len(pcm), chunk):
                part = pcm[off:off + chunk]
                if off > lead:
                    wait = start + (off - lead) / BYTES_PER_SEC - time.monotonic()
                    if wait > 0:
                        await asyncio.sleep(wait)
                await self.send(part)
                self.last_activity = time.monotonic()
            await self.send({"type": "play.end", "id": pid})
            try:
                await asyncio.wait_for(fut, 5 + len(pcm) / BYTES_PER_SEC)
            finally:
                self.played.pop(pid, None)
            if self.queue.empty() and not self.recording and not self.emergency:
                final = "idle" if clip.face == "speaking" else clip.face
                await self.set_face(final)
                await self.send({"type": "status", "text": ""})
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG.warning("Falha na reprodução (%s): %s", self.id, type(e).__name__)
            if not self.closed and not self.emergency:
                try:
                    await self.send({"type": "stop"})
                    await self.send({"type": "face", "state": "error"})
                    await self.send({"type": "status", "text": "Erro ao reproduzir resposta"})
                except BridgeError:
                    pass

    async def close(self) -> None:
        self.closed = True
        self.generation += 1
        current = asyncio.current_task()
        tasks = [t for t in (self.transcription, self.current, self.worker, self.timeout)
                 if t and t is not current and not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for table in (self.played, self.servos_pending):
            for f in table.values():
                if not f.done():
                    f.cancel()


class Bridge:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.devices: dict[str, Device] = {}
        self.requests: OrderedDict[str, tuple[Device, int]] = OrderedDict()
        self.calls: deque[float] = deque()
        self.session: ClientSession | None = None
        self.speech: Speech | None = None

    async def startup(self, app: web.Application) -> None:
        self.session = ClientSession(timeout=ClientTimeout(total=60))
        self.speech = Speech(self.cfg, self.session)
        await self.speech.prepare()
        self.watchdog_task = asyncio.create_task(self.watchdog())

    async def cleanup(self, app: web.Application) -> None:
        task = getattr(self, "watchdog_task", None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        for d in list(self.devices.values()):
            await d.close()
            await d.ws.close()
        self.devices.clear()
        if self.session:
            await self.session.close()

    async def watchdog(self) -> None:
        while True:
            await asyncio.sleep(min(5.0, self.cfg.reply_timeout))
            for d in list(self.devices.values()):
                if d.face == "thinking" and time.monotonic() - d.last_activity > self.cfg.reply_timeout:
                    try:
                        await d.set_face("error")
                        await d.send({"type": "status", "text": "O Orbe nao respondeu"})
                    except BridgeError:
                        pass

    def resolve(self, args: dict) -> Device:
        device_id = args.get("device_id")
        rid = args.get("request_id")
        if rid is not None:
            if not isinstance(rid, str) or rid not in self.requests:
                raise BridgeError("request_id desconhecido ou expirado")
            d, generation = self.requests[rid]
            if self.devices.get(d.id) is not d or d.closed:
                raise BridgeError("Dispositivo desconectado")
            if generation != d.generation:
                raise BridgeError("Este pedido foi cancelado ou substituído")
            if device_id is not None and device_id != d.id:
                raise BridgeError("device_id não corresponde ao pedido")
        elif device_id is not None:
            if not isinstance(device_id, str) or device_id not in self.devices:
                raise BridgeError("Dispositivo desconectado")
            d = self.devices[device_id]
        elif len(self.devices) == 1:
            d = next(iter(self.devices.values()))
        elif not self.devices:
            raise BridgeError("Nenhum dispositivo conectado")
        else:
            raise BridgeError("Há vários dispositivos; informe device_id ou request_id")
        if d.emergency:
            raise BridgeError("Emergência ativa no dispositivo")
        return d

    async def transcribe(self, d: Device, pcm: bytes, generation: int) -> None:
        try:
            text = await self.speech.stt(pcm)
            if generation != d.generation or d.closed:
                return
            if not text:
                await d.set_face("waiting")
                await d.send({"type": "status", "text": "Nao entendi. Tente novamente"})
                return
            now = time.monotonic()
            while self.calls and now - self.calls[0] > 3600:
                self.calls.popleft()
            if len(self.calls) >= 120:
                raise BridgeError("Limite de conversas por hora atingido")
            self.calls.append(now)
            rid = uuid.uuid4().hex
            self.requests[rid] = (d, generation)
            while len(self.requests) > 200:
                self.requests.popitem(last=False)
            payload = {
                "kind": "speech",
                "request_id": rid,
                "device_id": d.id,
                "device_name": "Orbe",
                "text": text[:4000],
                "language": "pt-BR",
            }
            try:
                async with self.session.post(
                    self.cfg.webhook_url,
                    json=payload,
                    headers={"Authorization": f"Bearer {self.cfg.webhook_secret}",
                             "X-Orbe-Request-Id": rid},
                    allow_redirects=False,
                    timeout=ClientTimeout(total=20),
                ) as r:
                    if not 200 <= r.status < 300:
                        self.requests.pop(rid, None)
                        raise BridgeError(f"Webhook: HTTP {r.status}")
            except (ClientError, asyncio.TimeoutError) as e:
                raise BridgeError("Webhook indisponível") from e
            LOG.info("Transcrição enviada ao Orbe (%s), pedido %s", d.id, rid)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG.warning("Falha ao processar fala (%s): %s", d.id,
                        str(e) if isinstance(e, BridgeError) else type(e).__name__)
            if generation == d.generation and not d.closed and not d.emergency:
                try:
                    await d.set_face("error")
                    status = "Erro na conversa. Tente novamente"
                    spoken = ""
                    if isinstance(e, BridgeError) and "Limite da Groq" in str(e):
                        status = "Limite Groq. Tente novamente"
                        spoken = ("O limite gratuito da Groq foi atingido. "
                                  "Tente de novo daqui a pouco.")
                    elif isinstance(e, BridgeError) and "GROQ_API_KEY" in str(e):
                        status = "Falta a chave Groq"
                        spoken = "Falta a chave da Groq na ponte do Orbe."
                    await d.send({"type": "status", "text": status})
                    if spoken and not d.queue.full():
                        d.queue.put_nowait(Clip(spoken, "error"))
                except BridgeError:
                    pass


    async def on_body(self, d: Device, m: dict) -> None:
        name = m.get("name")
        if not isinstance(name, str) or not name or len(name) > 40:
            return
        critical = name in CRITICAL_BODY or m.get("critical") is True
        assembly = d.assembly or m.get("assembly") is True
        if not assembly and not critical:
            return
        item = {
            "name": name,
            "text": m.get("text") if isinstance(m.get("text"), str) else "",
            "data": m.get("data") if isinstance(m.get("data"), dict) else {},
            "critical": critical,
        }
        if len(d.body_pending) < 20:
            d.body_pending.append(item)
        if critical:
            await self.flush_body(d, force=True)
            return
        if d.body_task is None or d.body_task.done():
            d.body_task = asyncio.create_task(self.body_later(d))

    async def body_later(self, d: Device) -> None:
        while d.body_pending and not d.closed:
            wait = self.cfg.body_gap - (time.monotonic() - d.body_last)
            if wait > 0:
                await asyncio.sleep(wait)
            if d.recording or d.face == "speaking":
                await asyncio.sleep(0.5)
                continue
            await self.flush_body(d)
            if not d.body_pending:
                return

    async def flush_body(self, d: Device, force: bool = False) -> None:
        if not d.body_pending or d.closed:
            return
        if not force and (d.recording or d.face == "speaking"):
            return
        events = d.body_pending
        d.body_pending = []
        d.body_last = time.monotonic()
        rid = uuid.uuid4().hex
        self.requests[rid] = (d, d.generation)
        while len(self.requests) > 200:
            self.requests.popitem(last=False)
        descriptions = [body_description(e) for e in events]
        payload = {
            "kind": "body_event",
            "request_id": rid,
            "device_id": d.id,
            "device_name": "Orbe",
            "language": "pt-BR",
            "assembly_mode": d.assembly,
            "text": " ".join(descriptions)[:1500],
            "events": events,
        }
        try:
            async with self.session.post(
                self.cfg.webhook_url,
                json=payload,
                headers={"Authorization": f"Bearer {self.cfg.webhook_secret}",
                         "X-Orbe-Request-Id": rid},
                allow_redirects=False,
                timeout=ClientTimeout(total=20),
            ) as r:
                if not 200 <= r.status < 300:
                    self.requests.pop(rid, None)
                    LOG.warning("Webhook de evento do corpo: HTTP %s", r.status)
        except (ClientError, asyncio.TimeoutError):
            self.requests.pop(rid, None)
            LOG.warning("Webhook de evento do corpo indisponivel")

    async def device_ws(self, request: web.Request) -> web.WebSocketResponse:
        device_id = request.headers.get("X-Orbe-Device", "")
        auth = request.headers.get("Authorization", "")
        token = self.cfg.devices.get(device_id)
        if token is None or not same(auth, "Bearer " + token):
            raise web.HTTPUnauthorized(text="unauthorized")
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=65536, timeout=10)
        await ws.prepare(request)
        d: Device | None = None
        try:
            first = await ws.receive(timeout=8)
            if first.type != WSMsgType.TEXT:
                await ws.close(code=1008, message=b"hello required")
                return ws
            hello = json.loads(first.data)
            if not isinstance(hello, dict) or hello.get("type") != "hello" or hello.get("device_id") != device_id:
                await ws.close(code=1008, message=b"invalid hello")
                return ws
            old = self.devices.get(device_id)
            if old:
                await old.close()
                await old.ws.close(code=1000, message=b"replaced")
            d = Device(self, ws, device_id, hello.get("servos") is True)
            d.assembly = hello.get("assembly") is True
            self.devices[device_id] = d
            await d.send({"type": "welcome"})
            LOG.info("Dispositivo conectado: %s", device_id)

            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    if not d.recording or d.emergency:
                        continue
                    if len(msg.data) % 2 or len(d.audio) + len(msg.data) > MAX_RECORD_BYTES:
                        d.recording = False
                        d.audio.clear()
                        await d.set_face("error")
                        await d.send({"type": "status", "text": "Gravacao invalida ou muito longa"})
                        continue
                    d.audio.extend(msg.data)
                    continue
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    m = json.loads(msg.data)
                except ValueError:
                    await ws.close(code=1008, message=b"invalid json")
                    break
                if not isinstance(m, dict):
                    await ws.close(code=1008, message=b"invalid message")
                    break
                t = m.get("type")
                if t == "ping":
                    await d.send({"type": "pong"})
                elif t == "listen.start":
                    if d.emergency:
                        continue
                    await d.interrupt(notify=False)
                    d.recording = True
                    d.audio.clear()
                    d.face = "listening"
                    d.last_activity = time.monotonic()
                elif t == "listen.end":
                    if not d.recording:
                        continue
                    d.recording = False
                    pcm = bytes(d.audio)
                    d.audio.clear()
                    if d.emergency or len(pcm) < BYTES_PER_SEC // 5:
                        await d.set_face("idle") if not d.emergency else None
                        continue
                    await d.set_face("thinking")
                    d.transcription = asyncio.create_task(self.transcribe(d, pcm, d.generation))
                elif t in ("listen.cancel", "stop"):
                    d.recording = False
                    d.audio.clear()
                    await d.interrupt(notify=True)
                    if not d.emergency:
                        await d.set_face("idle")
                elif t == "played":
                    pid = m.get("id")
                    f = d.played.get(pid) if isinstance(pid, int) else None
                    if f and not f.done():
                        f.set_result(True)
                elif t == "servo.result":
                    pid = m.get("id")
                    f = d.servos_pending.get(pid) if isinstance(pid, int) else None
                    if f and not f.done():
                        f.set_result(m)
                elif t == "body_event":
                    await self.on_body(d, m)
                elif t == "assembly_mode":
                    if isinstance(m.get("enabled"), bool):
                        d.assembly = m["enabled"]
                elif t == "emergency":
                    active = m.get("active")
                    if isinstance(active, bool):
                        d.emergency = active
                        if active:
                            d.recording = False
                            d.audio.clear()
                            await d.interrupt(notify=True)
        except (asyncio.TimeoutError, ValueError, BridgeError):
            if not ws.closed:
                await ws.close(code=1008, message=b"invalid session")
        finally:
            if d:
                if self.devices.get(device_id) is d:
                    self.devices.pop(device_id, None)
                await d.close()
                LOG.info("Dispositivo desconectado: %s", device_id)
        return ws

    def tools(self) -> list[dict]:
        routing = {
            "request_id": {"type": "string", "description": "request_id recebido no webhook"},
            "device_id": {"type": "string", "description": "Dispositivo de destino; opcional"},
        }
        def tool(name, description, props, required):
            return {"name": name, "description": description,
                    "inputSchema": {"type": "object", "properties": {**props, **routing},
                                    "required": required, "additionalProperties": False}}
        tools = [
            tool("orbe_say", "Fala um texto em português pelo alto-falante do Orbe.",
                 {"text": {"type": "string", "minLength": 1, "maxLength": 2000},
                  "face": {"type": "string", "enum": list(FACES),
                           "description": "Expressão ao terminar de falar. Use waiting se fez uma pergunta."}},
                 ["text"]),
            tool("orbe_face", "Muda a expressão do rosto do Orbe.",
                 {"state": {"type": "string", "enum": list(FACES)}}, ["state"]),
            tool("orbe_status", "Mostra um texto curto acima do rosto do Orbe. Texto vazio apaga.",
                 {"text": {"type": "string", "maxLength": 120}}, ["text"]),
        ]
        tools.append(tool(
            "orbe_assembly_mode",
            "Liga ou desliga o modo montagem e a fiacao guiada do Orbe.",
            {"enabled": {"type": "boolean"},
             "wiring": {"type": "boolean", "description": "Opcional: liga a fiacao guiada"}},
            ["enabled"]))
        if self.cfg.servos:
            tools.append(tool(
                "orbe_servo", "Move um servo do Orbe, limitado a -30..30 graus.",
                {"channel": {"type": "integer", "enum": [0, 1]},
                 "action": {"type": "string", "enum": ["wiggle", "center", "angle"], "default": "wiggle"},
                 "angle_deg": {"type": "number", "description": "Será limitado a -30..30 graus"}},
                ["channel"]))
        return tools

    async def call_tool(self, name: str, args: dict):
        tools = {t["name"]: t for t in self.tools()}
        if name not in tools:
            raise BridgeError("Ferramenta desconhecida ou desativada")
        schema = tools[name]["inputSchema"]
        if not isinstance(args, dict):
            raise BridgeError("arguments deve ser um objeto")
        for k in schema["required"]:
            if k not in args:
                raise BridgeError(f"Campo obrigatório: {k}")
        for k in args:
            if k not in schema["properties"]:
                raise BridgeError(f"Campo desconhecido: {k}")
        d = self.resolve(args)

        def text_arg(key: str, maximum: int, empty: bool = False) -> str:
            value = args[key]
            if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()):
                raise BridgeError(f"{key} inválido")
            return value.strip()

        if name == "orbe_say":
            text = text_arg("text", 2000)
            face = args.get("face", "waiting")
            if face not in FACES:
                raise BridgeError("face inválida")
            if d.recording:
                raise BridgeError("O usuário está falando; aguarde")
            if d.queue.full():
                raise BridgeError("Fila de fala cheia")
            d.last_activity = time.monotonic()
            d.face = "thinking" if d.face != "speaking" else d.face
            d.queue.put_nowait(Clip(text, face))
            return {"ok": True, "queued": True, "device_id": d.id}
        if name == "orbe_face":
            state = args["state"]
            if state not in FACES:
                raise BridgeError("state inválido")
            if d.recording:
                raise BridgeError("O usuário está falando; aguarde")
            await d.set_face(state)
            return {"ok": True, "device_id": d.id}
        if name == "orbe_status":
            text = text_arg("text", 120, empty=True)
            # Firmware recebe ASCII: a fonte da faixa não contém acentos.
            import unicodedata
            ascii_ = "".join(c for c in unicodedata.normalize("NFKD", text)
                             if not unicodedata.combining(c))
            ascii_ = "".join(c if 32 <= ord(c) <= 126 else " " for c in ascii_)
            await d.send({"type": "status", "text": ascii_[:120]})
            d.last_activity = time.monotonic()
            return {"ok": True, "device_id": d.id}
        if name == "orbe_assembly_mode":
            enabled = args["enabled"]
            if not isinstance(enabled, bool):
                raise BridgeError("enabled deve ser booleano")
            msg = {"type": "assembly_mode", "enabled": enabled}
            if "wiring" in args:
                if not isinstance(args["wiring"], bool):
                    raise BridgeError("wiring deve ser booleano")
                msg["wiring"] = args["wiring"]
            await d.send(msg)
            d.assembly = enabled
            return {"ok": True, "assembly_mode": enabled, "device_id": d.id}
        if name == "orbe_servo":
            if not d.servos:
                raise BridgeError("Servos desativados no firmware deste dispositivo")
            ch = args["channel"]
            if type(ch) is not int or ch not in (0, 1):
                raise BridgeError("channel deve ser 0 ou 1")
            action = args.get("action", "wiggle")
            if action not in ("wiggle", "center", "angle"):
                raise BridgeError("action inválida")
            angle = args.get("angle_deg", 0)
            import math
            if type(angle) not in (int, float) or not math.isfinite(angle):
                raise BridgeError("angle_deg inválido")
            angle = max(-30, min(30, round(angle)))
            sid = d.next_id()
            fut = asyncio.get_running_loop().create_future()
            d.servos_pending[sid] = fut
            try:
                await d.send({"type": "servo", "id": sid, "channel": ch,
                              "action": action, "angle_deg": angle})
                result = await asyncio.wait_for(fut, 5)
            except asyncio.TimeoutError as e:
                raise BridgeError("O dispositivo não confirmou o comando do servo") from e
            finally:
                d.servos_pending.pop(sid, None)
            if not result.get("ok"):
                raise BridgeError("Dispositivo recusou o servo: " + str(result.get("error", "erro"))[:100])
            return {"ok": True, "channel": ch, "action": action, "angle_deg": angle}
        raise BridgeError("Ferramenta desconhecida")

    async def mcp(self, request: web.Request) -> web.StreamResponse:
        if not same(request.headers.get("Authorization", ""), "Bearer " + self.cfg.mcp_secret):
            return web.json_response({"error": "unauthorized"}, status=401,
                                     headers={"WWW-Authenticate": "Bearer"})
        origin = request.headers.get("Origin")
        if origin:
            # MCP é para clientes de servidor; recusa páginas de navegador de outra origem.
            if urlsplit(origin).netloc != request.host:
                return web.json_response({"error": "origin_not_allowed"}, status=403)
        if request.method != "POST":
            return web.Response(status=405, headers={"Allow": "POST"})
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            return web.json_response(rpc_error(None, -32700, "Parse error"), status=400)

        if isinstance(body, list):
            if not body or len(body) > 20:
                return web.json_response(rpc_error(None, -32600, "Invalid Request"), status=400)
            results = [r for item in body if (r := await self.rpc(item)) is not None]
            return web.json_response(results) if results else web.Response(status=202)
        result = await self.rpc(body)
        return web.json_response(result) if result is not None else web.Response(status=202)

    async def rpc(self, item):
        if not isinstance(item, dict) or item.get("jsonrpc") != "2.0" or not isinstance(item.get("method"), str):
            return rpc_error(None, -32600, "Invalid Request")
        method = item["method"]
        if "id" not in item:
            return None
        rid = item["id"]
        params = item.get("params") or {}
        if not isinstance(params, dict):
            return rpc_error(rid, -32602, "Invalid params")
        if method == "initialize":
            requested = params.get("protocolVersion")
            result = {
                "protocolVersion": requested if requested in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "orbe-bridge", "version": "1.0.0"},
                "instructions": "Controle do robô Orbe. Fale em português do Brasil e use o request_id do webhook.",
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": self.tools()}
        elif method == "tools/call":
            name = params.get("name")
            try:
                data = await self.call_tool(name, params.get("arguments", {}))
                result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                          "structuredContent": data, "isError": False}
            except (BridgeError, TypeError) as e:
                result = {"content": [{"type": "text", "text": str(e) or "Erro"}], "isError": True}
        else:
            return rpc_error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    def app(self) -> web.Application:
        app = web.Application(client_max_size=64 * 1024)
        app.on_startup.append(self.startup)
        app.on_shutdown.append(self.cleanup)
        async def health(_):
            return web.json_response({"ok": True, "service": "orbe-bridge"})
        app.router.add_get("/healthz", health)
        app.router.add_get("/device", self.device_ws)
        app.router.add_route("*", "/mcp", self.mcp)
        return app


def rpc_error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def init_env(path: Path) -> None:
    if path.exists():
        raise BridgeError(f"{path} já existe; nada foi alterado")
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in ("ORBE_DEVICE_TOKEN", "ORBE_MCP_SECRET"):
        template = template.replace(f"{key}=\n", f"{key}={secrets.token_urlsafe(32)}\n")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(template)
    print(f"Criado {path}. Preencha a URL e o segredo do webhook e a chave Groq.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bridge do Orbe para o Grok Bot")
    parser.add_argument("command", nargs="?", choices=("run", "init", "pair"), default="run")
    parser.add_argument("--env", type=Path, default=ROOT / ".env")
    parser.add_argument("--host", help="Nome público da bridge, para gerar secrets.h do dispositivo")
    parser.add_argument("--device", default="orbe")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command == "init":
            init_env(args.env)
            return 0
        cfg = Config.load(args.env)
        if args.command == "pair":
            host = (args.host or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9.-]{1,127}", host):
                raise BridgeError("Informe --host nome-publico, sem https://")
            if args.device not in cfg.devices:
                raise BridgeError("Dispositivo desconhecido")
            out = ROOT.parent / "firmware" / "orbe_eyes" / "secrets.h"
            if out.exists():
                raise BridgeError(f"{out} já existe; edite-o manualmente")
            text = ('#pragma once\n// Gerado localmente. Não enviar ao Git.\n'
                    f'#define BRIDGE_HOST_S {json.dumps(host)}\n'
                    '#define BRIDGE_PORT_S 443\n'
                    f'#define DEVICE_ID_S {json.dumps(args.device)}\n'
                    f'#define DEVICE_TOKEN_S {json.dumps(cfg.devices[args.device])}\n')
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"Criado {out}. Somente o token de pareamento foi copiado.")
            return 0
        # Somente localhost: o acesso externo entra pelo Cloudflare Tunnel.
        web.run_app(Bridge(cfg).app(), host="127.0.0.1", port=cfg.port, access_log=None)
        return 0
    except BridgeError as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

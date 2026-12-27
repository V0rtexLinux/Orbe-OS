"""Memória Episódica Local + Contexto Proativo para o Orbe-OS.

Plataforma alvo: Raspberry Pi Zero 2 W (Python 3, SQLite stdlib, zero dependência pesada).
Armazena episódios (provas, tarefas, pessoas, projetos) com busca lexical/TF leve
e disparo proativo respeitando o perfil de hardware (dock, relogio, pingente, clip).
"""

import contextlib
import math
import os
import re
import sqlite3
import time
from datetime import datetime, timezone

# Constantes no topo (limites de segurança e memória para Pi Zero 2 W — 512 MB RAM)
DB_PADRAO_NOME = "memoria_episodica.db"
MAX_EPISODIOS = 2000
MAX_TITULO_LEN = 120
MAX_CONTEUDO_LEN = 800
MAX_RESULTADOS_BUSCA = 10
CATEGORIAS_VALIDAS = ("prova", "tarefa", "projeto", "pessoa", "rotina", "geral")
PRIORIDADES_VALIDAS = ("baixa", "normal", "alta")
_TOKEN_RE = re.compile(r"[a-z0-9à-ú]+", re.IGNORECASE)
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _limpar(texto, limite):
    if not isinstance(texto, str):
        return ""
    return _CTRL_RE.sub(" ", texto).strip()[:limite]


def _tokenizar(texto):
    return [t.lower() for t in _TOKEN_RE.findall(texto or "") if len(t) >= 2]


def _resolver_db_path(ctx):
    cfg = getattr(ctx, "cfg", None) or {}
    caminho = cfg.get("memoria_episodica_db")
    if caminho:
        return os.path.expanduser(caminho)
    data_dir = cfg.get("data_dir") or os.path.expanduser("~/robotica/Orbe-OS/data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, DB_PADRAO_NOME)


@contextlib.contextmanager
def _conectar(db_path):
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS episodios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT NOT NULL,
            conteudo TEXT NOT NULL,
            categoria TEXT NOT NULL DEFAULT 'geral',
            tags TEXT NOT NULL DEFAULT '',
            lembrar_em INTEGER,
            prioridade TEXT NOT NULL DEFAULT 'normal',
            notificado INTEGER NOT NULL DEFAULT 0,
            criado_em INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_episodios_lembrar ON episodios (notificado, lembrar_em)"
    )
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _parse_iso_epoch(valor):
    if not valor:
        return None
    if isinstance(valor, (int, float)):
        return int(valor)
    s = str(valor).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _pontuar_bm25_leve(query_tokens, doc_tokens):
    if not query_tokens or not doc_tokens:
        return 0.0
    freq = {}
    for tok in doc_tokens:
        freq[tok] = freq.get(tok, 0) + 1
    score = 0.0
    doc_len = max(1, len(doc_tokens))
    for qt in set(query_tokens):
        tf = freq.get(qt, 0)
        if tf > 0:
            score += (tf / (tf + 1.2)) * (1.0 + 1.0 / math.log2(doc_len + 2.0))
    return score


def register(ctx):
    """Registra ferramentas de memória episódica e contexto proativo."""

    def registrar_episodio(
        titulo,
        conteudo,
        categoria="geral",
        tags="",
        lembrar_em="",
        prioridade="normal",
    ):
        t = _limpar(titulo, MAX_TITULO_LEN)
        c = _limpar(conteudo, MAX_CONTEUDO_LEN)
        if not t or not c:
            return "erro: titulo e conteudo são obrigatórios."
        cat = (categoria or "geral").strip().lower()
        if cat not in CATEGORIAS_VALIDAS:
            cat = "geral"
        prio = (prioridade or "normal").strip().lower()
        if prio not in PRIORIDADES_VALIDAS:
            prio = "normal"
        tags_limpas = _limpar(tags, 200)
        try:
            lembrar_ts = _parse_iso_epoch(lembrar_em)
        except ValueError:
            return "erro: lembrar_em deve estar em ISO-8601 (ex.: 2026-12-26T18:00:00-03:00)."

        agora = int(time.time())
        db_path = _resolver_db_path(ctx)
        with _conectar(db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM episodios").fetchone()[0]
            if total >= MAX_EPISODIOS:
                conn.execute(
                    """
                    DELETE FROM episodios WHERE id IN (
                        SELECT id FROM episodios ORDER BY criado_em ASC LIMIT ?
                    )
                    """,
                    (total - MAX_EPISODIOS + 1,),
                )
            cur = conn.execute(
                """
                INSERT INTO episodios (titulo, conteudo, categoria, tags, lembrar_em, prioridade, notificado, criado_em)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (t, c, cat, tags_limpas, lembrar_ts, prio, agora),
            )
            ep_id = cur.lastrowid
        extra = f" | lembrete agendado ({lembrar_em})" if lembrar_ts else ""
        return f"Episódio #{ep_id} salvo [{cat}/{prio}]: {t}{extra}."

    def buscar_memoria_episodica(consulta, categoria="", limite=5):
        q = _limpar(consulta, 200)
        if not q:
            return "erro: informe uma consulta para buscar."
        try:
            lim = max(1, min(int(limite), MAX_RESULTADOS_BUSCA))
        except (TypeError, ValueError):
            lim = 5
        cat = (categoria or "").strip().lower()
        q_tokens = _tokenizar(q)
        db_path = _resolver_db_path(ctx)
        with _conectar(db_path) as conn:
            if cat and cat in CATEGORIAS_VALIDAS:
                rows = conn.execute(
                    "SELECT * FROM episodios WHERE categoria = ? ORDER BY criado_em DESC LIMIT 500",
                    (cat,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM episodios ORDER BY criado_em DESC LIMIT 500"
                ).fetchall()

        ranqueados = []
        for r in rows:
            texto = f"{r['titulo']} {r['conteudo']} {r['tags']} {r['categoria']}"
            score = _pontuar_bm25_leve(q_tokens, _tokenizar(texto))
            if score > 0:
                if r["prioridade"] == "alta":
                    score *= 1.25
                ranqueados.append((score, r))
        ranqueados.sort(key=lambda item: (item[0], item[1]["criado_em"]), reverse=True)
        if not ranqueados:
            return f"Nenhum episódio encontrado para '{q}'."
        linhas = []
        for _, r in ranqueados[:lim]:
            linhas.append(f"#{r['id']} [{r['categoria']}/{r['prioridade']}] {r['titulo']}: {r['conteudo']}")
        return "\n".join(linhas)

    def verificar_lembretes_proativos(agora_epoch=None, marcar_notificado=True):
        """Retorna lembretes vencidos respeitando o perfil atual (ex.: foco no dock)."""
        agora = int(agora_epoch) if agora_epoch is not None else int(time.time())
        state = getattr(ctx, "state", None)
        perfil = (state.get("perfil_hardware", "pingente") if isinstance(state, dict) else "pingente")
        modo = (state.get("modo_operacional", "normal") if isinstance(state, dict) else "normal")

        db_path = _resolver_db_path(ctx)
        with _conectar(db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM episodios
                WHERE notificado = 0 AND lembrar_em IS NOT NULL AND lembrar_em <= ?
                ORDER BY lembrar_em ASC LIMIT 10
                """,
                (agora,),
            ).fetchall()

            pendentes = []
            ids_notificar = []
            for r in rows:
                # Em modo foco/estudo no dock, só interrompe com prioridade alta ou categoria prova/tarefa
                if modo == "foco" and r["prioridade"] != "alta" and r["categoria"] not in ("prova", "tarefa"):
                    continue
                pendentes.append(r)
                ids_notificar.append(r["id"])

            if marcar_notificado and ids_notificar:
                placeholders = ",".join("?" for _ in ids_notificar)
                conn.execute(
                    f"UPDATE episodios SET notificado = 1 WHERE id IN ({placeholders})",
                    ids_notificar,
                )

        if not pendentes:
            return f"Sem lembretes proativos pendentes (perfil={perfil}, modo={modo})."
        linhas = [f"Lembretes proativos ({len(pendentes)}):"]
        for r in pendentes:
            linhas.append(f"- #{r['id']} [{r['categoria']}/{r['prioridade']}] {r['titulo']}: {r['conteudo']}")
        return "\n".join(linhas)

    return [
        {
            "name": "registrar_episodio",
            "description": "Salva um episódio na memória local SQLite (provas, tarefas, projetos, pessoas) com lembrete opcional.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string"},
                    "conteudo": {"type": "string"},
                    "categoria": {"type": "string", "enum": list(CATEGORIAS_VALIDAS)},
                    "tags": {"type": "string"},
                    "lembrar_em": {"type": "string"},
                    "prioridade": {"type": "string", "enum": list(PRIORIDADES_VALIDAS)},
                },
                "required": ["titulo", "conteudo"],
            },
            "run": registrar_episodio,
        },
        {
            "name": "buscar_memoria_episodica",
            "description": "Busca episódios salvos na memória local por relevância lexical.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string"},
                    "categoria": {"type": "string"},
                    "limite": {"type": "integer"},
                },
                "required": ["consulta"],
            },
            "run": buscar_memoria_episodica,
        },
        {
            "name": "verificar_lembretes_proativos",
            "description": "Verifica e dispara lembretes episódicos vencidos respeitando o modo atual (foco/normal).",
            "parameters": {
                "type": "object",
                "properties": {
                    "marcar_notificado": {"type": "boolean"},
                },
            },
            "run": verificar_lembretes_proativos,
        },
    ]

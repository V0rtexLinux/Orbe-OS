"""Sistema de Plugins / Skills Hot-Swap com Sandbox Estática para o Orbe-OS.

Permite carregar, listar, executar e descarregar skills em Python sem alterar app/core.py.
Segurança:
- Validação AST antes de importar: bloqueia imports perigosos (os, subprocess, shutil,
  socket, ctypes, sys, pathlib) e chamadas diretas a eval/exec/compile/__import__/open.
- Declaração obrigatória de PERMISSIONS; permissões sensíveis exigem confirmado=True.
- Limite de tamanho de arquivo (32 KB) e isolamento de exceções.
"""

import ast
import importlib.util
import os
import re

# Constantes de segurança
MAX_PLUGIN_BYTES = 32 * 1024
NOME_PLUGIN_RE = re.compile(r"^[a-zA-Z0-9_]{2,40}$")
IMPORTS_PROIBIDOS = frozenset(
    {"os", "subprocess", "shutil", "socket", "ctypes", "sys", "pathlib", "importlib", "pty"}
)
CHAMADAS_PROIBIDAS = frozenset({"eval", "exec", "compile", "__import__", "open", "globals", "locals"})
PERMISSOES_SENSIVEIS = frozenset({"rede", "hardware", "comunicacao"})


def auditar_codigo_plugin(codigo_fonte):
    """Audita AST do plugin. Retorna lista de violações (vazia = aprovado)."""
    violacoes = []
    try:
        arvore = ast.parse(codigo_fonte)
    except SyntaxError as exc:
        return [f"erro_sintaxe: linha {exc.lineno}"]

    for node in ast.walk(arvore):
        if isinstance(node, ast.Import):
            for alias in node.names:
                raiz = alias.name.split(".")[0]
                if raiz in IMPORTS_PROIBIDOS:
                    violacoes.append(f"import_proibido:{raiz}")
        elif isinstance(node, ast.ImportFrom):
            raiz = (node.module or "").split(".")[0]
            if raiz in IMPORTS_PROIBIDOS:
                violacoes.append(f"import_proibido:{raiz}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in CHAMADAS_PROIBIDAS:
                violacoes.append(f"chamada_proibida:{node.func.id}")
    return violacoes


class GerenciadorPluginsHotSwap:
    """Gerencia ciclo de vida de plugins carregados dinamicamente."""

    def __init__(self, plugins_dir):
        self.plugins_dir = os.path.abspath(os.path.expanduser(plugins_dir))
        os.makedirs(self.plugins_dir, exist_ok=True)
        self._carregados = {}

    def carregar(self, nome):
        if not isinstance(nome, str) or not NOME_PLUGIN_RE.match(nome):
            return False, "nome de plugin inválido (use 2-40 chars alfanuméricos/_)."
        caminho = os.path.abspath(os.path.join(self.plugins_dir, f"{nome}.py"))
        if not caminho.startswith(self.plugins_dir + os.sep) or not os.path.isfile(caminho):
            return False, f"plugin '{nome}' não encontrado em {self.plugins_dir}."
        if os.path.getsize(caminho) > MAX_PLUGIN_BYTES:
            return False, f"plugin '{nome}' excede o limite de {MAX_PLUGIN_BYTES} bytes."

        with open(caminho, "r", encoding="utf-8") as fh:
            codigo = fh.read()
        violacoes = auditar_codigo_plugin(codigo)
        if violacoes:
            return False, f"plugin '{nome}' bloqueado pela sandbox: {', '.join(violacoes)}."

        spec = importlib.util.spec_from_file_location(f"orbe_plugin_{nome}", caminho)
        if spec is None or spec.loader is None:
            return False, f"falha ao criar spec para '{nome}'."
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception as exc:
            return False, f"erro ao carregar '{nome}': {exc}"

        run_fn = getattr(mod, "run", None)
        if not callable(run_fn):
            return False, f"plugin '{nome}' precisa expor uma função run(args)."
        perms = set(getattr(mod, "PERMISSIONS", []) or [])
        self._carregados[nome] = {
            "modulo": mod,
            "run": run_fn,
            "permissions": sorted(perms),
            "descricao": str(getattr(mod, "DESCRIPTION", "") or ""),
        }
        return True, f"Plugin '{nome}' carregado (permissões={sorted(perms)})."

    def descarregar(self, nome):
        if nome in self._carregados:
            del self._carregados[nome]
            return True, f"Plugin '{nome}' descarregado."
        return False, f"Plugin '{nome}' não está carregado."

    def listar(self):
        return {
            nome: {"permissions": info["permissions"], "descricao": info["descricao"]}
            for nome, info in self._carregados.items()
        }

    def executar(self, nome, args=None, confirmado=False):
        if nome not in self._carregados:
            return False, f"plugin '{nome}' não está carregado."
        info = self._carregados[nome]
        sensiveis = sorted(PERMISSOES_SENSIVEIS.intersection(info["permissions"]))
        if sensiveis and not confirmado:
            return (
                False,
                f"confirmação obrigatória: plugin '{nome}' usa permissões sensíveis ({', '.join(sensiveis)}).",
            )
        try:
            saida = info["run"](args if isinstance(args, dict) else {})
            return True, str(saida)
        except Exception as exc:
            return False, f"erro ao executar plugin '{nome}': {exc}"


def register(ctx):
    """Registra ferramentas de gerenciamento de plugins hot-swap."""
    cfg = getattr(ctx, "cfg", None) or {}
    plugins_dir = cfg.get("plugins_dir") or os.path.expanduser("~/robotica/Orbe-OS/plugins")
    mgr = GerenciadorPluginsHotSwap(plugins_dir)

    def carregar_plugin(nome):
        _, msg = mgr.carregar(nome)
        return msg

    def descarregar_plugin(nome):
        _, msg = mgr.descarregar(nome)
        return msg

    def listar_plugins():
        ativos = mgr.listar()
        if not ativos:
            return "Nenhum plugin hot-swap carregado."
        return "\n".join(
            f"- {n}: {d['descricao'] or 'sem descrição'} (perms={d['permissions']})"
            for n, d in ativos.items()
        )

    def executar_plugin(nome, args=None, confirmado=False):
        _, msg = mgr.executar(nome, args=args, confirmado=bool(confirmado))
        return msg

    return [
        {
            "name": "carregar_plugin",
            "description": "Carrega uma skill externa (hot-swap) após auditoria estática de sandbox.",
            "parameters": {
                "type": "object",
                "properties": {"nome": {"type": "string"}},
                "required": ["nome"],
            },
            "run": carregar_plugin,
        },
        {
            "name": "descarregar_plugin",
            "description": "Descarrega um plugin hot-swap ativo da memória.",
            "parameters": {
                "type": "object",
                "properties": {"nome": {"type": "string"}},
                "required": ["nome"],
            },
            "run": descarregar_plugin,
        },
        {
            "name": "listar_plugins",
            "description": "Lista os plugins hot-swap carregados e suas permissões.",
            "parameters": {"type": "object", "properties": {}},
            "run": listar_plugins,
        },
        {
            "name": "executar_plugin",
            "description": "Executa um plugin hot-swap carregado (exige confirmado=true para permissões sensíveis).",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string"},
                    "args": {"type": "object"},
                    "confirmado": {"type": "boolean"},
                },
                "required": ["nome"],
            },
            "run": executar_plugin,
        },
    ]

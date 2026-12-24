import ast
import math
import operator as op
import re

MAX_EXPONENT = 100
MAX_EXPR_LEN = 200
MAX_AST_NODES = 64
MAX_ABS_VALUE = 1e100
OPS = {
    ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
    ast.Pow: op.pow, ast.Mod: op.mod, ast.FloorDiv: op.floordiv,
    ast.USub: op.neg, ast.UAdd: op.pos,
}
FUN = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "ln": math.log, "log": math.log10, "abs": abs, "round": round,
}
CONST = {"pi": math.pi, "e": math.e}


def _check_real(val):
    if isinstance(val, complex) or isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError("resultado não real")
    if not math.isfinite(val):
        raise ValueError("resultado indefinido")
    if abs(val) > MAX_ABS_VALUE:
        raise OverflowError("resultado muito grande")
    return val


def ev(n):
    if isinstance(n, ast.Expression):
        return _check_real(ev(n.body))
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.Name) and n.id in CONST:
        return CONST[n.id]
    if isinstance(n, ast.UnaryOp):
        fn = OPS.get(type(n.op))
        if fn is None:
            raise ValueError("operador não suportado")
        return _check_real(fn(ev(n.operand)))
    if isinstance(n, ast.BinOp):
        fn = OPS.get(type(n.op))
        if fn is None:
            raise ValueError("operador não suportado")
        a, b = ev(n.left), ev(n.right)
        if isinstance(n.op, ast.Pow):
            if abs(b) > MAX_EXPONENT:
                raise ValueError("expoente muito grande")
            if abs(a) > MAX_ABS_VALUE:
                raise OverflowError("base muito grande")
            if a != 0 and b > 0 and abs(a) > 1.0 and (b * math.log10(abs(a))) > 100.0:
                raise OverflowError("potência muito grande")
            if 0 < abs(a) < 1.0 and b < 0 and (b * math.log10(abs(a))) > 100.0:
                raise OverflowError("potência muito grande")
        return _check_real(fn(a, b))
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUN:
        if n.keywords:
            raise ValueError("argumentos nomeados não permitidos")
        args = [ev(a) for a in n.args]
        if n.func.id == "round" and len(args) == 2:
            nd = args[1]
            if isinstance(nd, bool) or not isinstance(nd, int) or nd < -20 or nd > 20:
                raise ValueError("ndigits inválido")
        return _check_real(FUN[n.func.id](*args))
    raise ValueError("expressão não permitida")


def _normalize_decimal_commas(expr):
    """Converte vírgula decimal (ex.: 3,5) sem corromper separadores de argumentos em round(x,2)."""
    out = []
    i, n = 0, len(expr)
    round_depth = 0
    paren_stack = []
    while i < n:
        ch = expr[i]
        if ch == "(":
            # Verifica se o token imediatamente anterior é 'round'
            j = i - 1
            while j >= 0 and expr[j].isspace():
                j -= 1
            k = j
            while k >= 0 and (expr[k].isalnum() or expr[k] == "_"):
                k -= 1
            ident = expr[k + 1:j + 1]
            is_round = (ident == "round")
            paren_stack.append(is_round)
            if is_round:
                round_depth += 1
            out.append(ch)
        elif ch == ")":
            if paren_stack:
                if paren_stack.pop():
                    round_depth -= 1
            out.append(ch)
        elif ch == "," and round_depth == 0 and i > 0 and i + 1 < n and expr[i - 1].isdigit() and expr[i + 1].isdigit():
            # Não converte se o número à esquerda já tiver ponto decimal
            j = i - 1
            while j >= 0 and expr[j].isdigit():
                j -= 1
            if j >= 0 and expr[j] == ".":
                out.append(ch)
            else:
                out.append(".")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def register(ctx):
    def calcular(expressao, **_):
        if not isinstance(expressao, str) or not expressao.strip():
            return "erro: expressão vazia"
        if len(expressao) > MAX_EXPR_LEN:
            return "erro: expressão muito longa"
        e = expressao.replace("^", "**").replace("×", "*").replace("÷", "/")
        e = _normalize_decimal_commas(e)
        try:
            tree = ast.parse(e, mode="eval")
            if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
                return "erro: expressão muito complexa"
            r = ev(tree)
            if not math.isfinite(r):
                return "erro: resultado indefinido"
            return str(round(r, 6))
        except ZeroDivisionError:
            return "erro: divisão por zero"
        except OverflowError:
            return "erro: resultado muito grande"
        except (ValueError, SyntaxError, TypeError) as e:
            if "indefinido" in str(e):
                return "erro: resultado indefinido"
            return "erro: expressão inválida ou não permitida"

    return [{"name": "calcular", "description": "Calcula uma expressão matemática (+ - * / ^ sqrt sin cos tan ln log pi).",
             "parameters": {"type": "object", "properties": {"expressao": {"type": "string"}}, "required": ["expressao"]},
             "run": calcular}]

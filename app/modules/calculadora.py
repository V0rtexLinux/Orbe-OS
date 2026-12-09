import ast, math, operator as op
OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow,
       ast.Mod: op.mod, ast.FloorDiv: op.floordiv, ast.USub: op.neg, ast.UAdd: op.pos}
FUN = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "ln": math.log,
       "log": math.log10, "abs": abs, "round": round}
CONST = {"pi": math.pi, "e": math.e}


def ev(n):
    if isinstance(n, ast.Expression): return ev(n.body)
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
    if isinstance(n, ast.Name) and n.id in CONST: return CONST[n.id]
    if isinstance(n, ast.UnaryOp): return OPS[type(n.op)](ev(n.operand))
    if isinstance(n, ast.BinOp):
        a, b = ev(n.left), ev(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 100: raise ValueError("expoente muito grande")
        return OPS[type(n.op)](a, b)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUN:
        return FUN[n.func.id](*[ev(a) for a in n.args])
    raise ValueError("expressão não permitida")


def register(ctx):
    def calcular(expressao, **_):
        e = expressao.replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", ".")
        r = ev(ast.parse(e, mode="eval"))
        return str(round(r, 6))
    return [{"name": "calcular", "description": "Calcula uma expressão matemática (+ - * / ^ sqrt sin cos tan ln log pi).",
             "parameters": {"type": "object", "properties": {"expressao": {"type": "string"}}, "required": ["expressao"]},
             "run": calcular}]

"""Parámetros con nombre y sus cuentas («alto / 8»), sin Qt. Se leen con `ast`: nunca se ejecuta nada."""
from __future__ import annotations

import ast
import math

FUNCS = {"min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "round": round,
         "sin": lambda a: math.sin(math.radians(a)), "cos": lambda a: math.cos(math.radians(a)),
         "tan": lambda a: math.tan(math.radians(a))}
CONSTS = {"pi": math.pi}


class ParamError(ValueError):
    pass


def _pow(a, b):
    if abs(b) > 64 or abs(a) > 1e9:
        raise ParamError("potencia demasiado grande")
    return a ** b


OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
       ast.Div: lambda a, b: a / b, ast.Pow: _pow}


def evaluate(text: str, names=None) -> float:
    """El valor de una cuenta; `names(nombre)` da el de cada parámetro. `ParamError` si no se puede."""
    s = str(text).strip()
    if len(s) > 500:
        raise ParamError("cuenta demasiado larga")
    try:
        tree = ast.parse(s.replace("×", "*").replace("÷", "/").replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise ParamError(f"«{s}» no es una cuenta") from None

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id in CONSTS:
                return CONSTS[n.id]
            if names is None:
                raise ParamError(f"no existe «{n.id}»")
            return float(names(n.id))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            return ev(n.operand) if isinstance(n.op, ast.UAdd) else -ev(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.left), ev(n.right))
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and n.args
                and not n.keywords):
            return float(FUNCS[n.func.id](*[ev(a) for a in n.args]))
        raise ParamError(f"«{s}» no es una cuenta")

    try:
        v = ev(tree)
    except ParamError:
        raise
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        raise ParamError(f"«{s}» no se puede calcular") from None
    if isinstance(v, complex) or not math.isfinite(v):
        raise ParamError(f"«{s}» no da un número")
    return float(v)


def resolve(params: dict) -> dict[str, float]:
    """{nombre: {"value" | "expr"}} → {nombre: número}. `ParamError` con el que falla (también en círculo)."""
    out: dict[str, float] = {}
    busy: list[str] = []

    def get(name):
        if name in out:
            return out[name]
        if name not in params:
            raise ParamError(f"no existe «{name}»")
        if name in busy:
            raise ParamError("en círculo: " + " → ".join(busy[busy.index(name):] + [name]))
        busy.append(name)
        p = params[name]
        out[name] = evaluate(p["expr"], get) if "expr" in p else evaluate(repr(float(p["value"])))
        busy.pop()
        return out[name]

    for k in params:
        get(k)
    return out


def number(v, values: dict[str, float]) -> float:
    """Un dato de la receta (número, «cuenta» o {"expr": …}) → número."""
    if isinstance(v, dict):
        v = v.get("expr", v.get("value"))
    if isinstance(v, bool) or v is None:
        raise ParamError("falta el valor")

    def name(k):
        if k not in values:
            raise ParamError(f"no existe «{k}»")
        return values[k]
    return evaluate(v if isinstance(v, str) else repr(float(v)), name)

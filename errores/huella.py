"""Pilas limpias y huella de un error (§3.3 y §4 de docs/registro_errores.md). Sin Qt.

Nunca se leen variables locales ni argumentos: de cada marco solo archivo, línea, función (`co_qualname`) y, si es
código de PhootFlow o de una biblioteca, la línea de código fuente."""
from __future__ import annotations

import hashlib
import linecache
import re

from . import limpiar as L

MAX_FRAMES = 60
TOP, BOTTOM = 20, 40
MAX_CHAINED = 3
MAX_GROUP = 5
APP_FRAMES = 8
WRAPPERS = frozenset({"actions.bind:_run", "ai_core.jobs:_worker"})


def type_name(exc_type) -> str:
    try:
        mod = getattr(exc_type, "__module__", "") or ""
        name = getattr(exc_type, "__qualname__", None) or getattr(exc_type, "__name__", "Exception")
        return name if mod in ("builtins", "__main__", "") else "%s.%s" % (mod, name)
    except Exception:
        return "Exception"


def frames_from_tb(tb) -> list[dict]:
    """Marcos de fuera hacia dentro, ya limpios, como mucho `MAX_FRAMES` (los de arriba y los de abajo)."""
    out = []
    while tb is not None:
        try:
            code = tb.tb_frame.f_code
            raw = code.co_filename
            f = L.clean_path(raw) if raw and not raw.startswith("<") else raw or "?"
            fr = {"f": f, "l": tb.tb_lineno, "fn": getattr(code, "co_qualname", code.co_name)}
            if L.kind_of(f) in ("app", "lib"):
                c = linecache.getline(raw, tb.tb_lineno).strip()
                if c:
                    fr["c"] = L.clean_code(c)
            out.append(fr)
        except Exception:
            out.append({"f": "?", "l": 0, "fn": "?"})
        tb = tb.tb_next
    if len(out) > MAX_FRAMES:
        out = out[:TOP] + [{"omitidos": len(out) - TOP - BOTTOM}] + out[-BOTTOM:]
    return out


def module_of(f: str) -> str:
    if f.startswith("<py>/"):
        f = f[5:]
    f = re.sub(r"\.pyw?$", "", f.replace("\\", "/"))
    f = re.sub(r"/__init__$", "", f)
    return f.replace("/", ".")


def key_frames(pila: list[dict]) -> list[str]:
    """`módulo:función` que definen el error (§4)."""
    fr = [x for x in pila if "f" in x]
    keys = []
    for x in fr:
        k = "%s:%s" % (module_of(x["f"]), x.get("fn", "?"))
        if k in WRAPPERS or k.startswith("errores.") or k.startswith("errores:"):
            continue
        keys.append((L.kind_of(x["f"]), k))
    app_idx = [i for i, (kind, _) in enumerate(keys) if kind == "app"]
    if app_idx:
        sel = [keys[i][1] for i in app_idx][-APP_FRAMES:]
        last = app_idx[-1]
        lib = next((k for kind, k in keys[last + 1:] if kind == "lib"), None)
        if lib:
            sel.append(lib)
    else:
        sel = [k for _, k in keys][-3:]
    dedup = []
    for k in sel:
        if not dedup or dedup[-1] != k:
            dedup.append(k)
    return dedup


def normalize_msg(msg: str) -> str:
    msg = re.sub(r"0x[0-9a-fA-F]+", "0x", msg or "")
    return re.sub(r"\d+", "N", msg)


def fingerprint(tipo: str, pila: list[dict] | None = None, msg: str | None = None) -> str:
    parts = [tipo]
    if pila:
        parts += key_frames(pila)
    if msg is not None and not pila:
        parts.append(normalize_msg(msg))
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]


def with_version(huella: str, version_principal: str) -> str:
    return hashlib.sha256(("%s\n%s" % (huella, version_principal)).encode()).hexdigest()[:32]


def describe(exc) -> dict:
    """Tipo, mensaje limpio, pila y causas (hasta 3) de una excepción ya lanzada."""
    tipo = type_name(type(exc))
    privado = bool(getattr(exc, "__phootflow_privado__", False))
    d = {"tipo": tipo, "mensaje": "<privado>" if privado else L.clean_text(_msg(exc)),
         "pila": frames_from_tb(exc.__traceback__)}
    causas, seen, cur = [], {id(exc)}, exc
    while len(causas) < MAX_CHAINED:
        nxt = cur.__cause__ or (None if cur.__suppress_context__ else cur.__context__)
        if nxt is None or id(nxt) in seen:
            break
        seen.add(id(nxt))
        causas.append({"tipo": type_name(type(nxt)),
                       "mensaje": "<privado>" if privado else L.clean_text(_msg(nxt)),
                       "pila": frames_from_tb(nxt.__traceback__)})
        cur = nxt
    d["causas"] = causas
    subs = getattr(exc, "exceptions", None)
    if isinstance(subs, (list, tuple)) and isinstance(exc, BaseException) and hasattr(exc, "derive"):
        d["grupo"] = [{"tipo": type_name(type(s)), "mensaje": L.clean_text(_msg(s)),
                       "pila": frames_from_tb(s.__traceback__)} for s in list(subs)[:MAX_GROUP]]
    return d


def _msg(exc) -> str:
    try:
        return str(exc)
    except Exception:
        return "<sin texto>"


# ---------------------------------------------------------------- cierre nativo (salida de faulthandler)
_CODES = {"access violation": "0xC0000005", "stack overflow": "0xC00000FD", "illegal instruction": "0xC000001D",
          "integer divide by zero": "0xC0000094", "in page error": "0xC0000006",
          "segmentation fault": "SIGSEGV", "aborted": "SIGABRT", "floating point exception": "SIGFPE",
          "bus error": "SIGBUS"}
_FRAME = re.compile(r'^\s*File "(.*)", line (\d+) in (.+)$')
_THREAD = re.compile(r"^(Current thread|Thread) (0x[0-9a-fA-F]+)")


def parse_native(text: str) -> dict | None:
    """Volcado de faulthandler → {tipo, mensaje, pila, hilos}; None si no hay un fallo."""
    if not text or not re.search(r"(fatal exception|Fatal Python error)", text, re.I):
        return None
    first = next((ln for ln in text.splitlines() if re.search(r"fatal", ln, re.I)), "")
    code = None
    m = re.search(r"code (0x[0-9a-fA-F]+)", first)
    if m:
        code = "0x" + m.group(1)[2:].upper()
    else:
        low = first.lower()
        code = next((v for k, v in _CODES.items() if k in low), "?")
    blocks, cur = [], None
    for ln in text.splitlines():
        t = _THREAD.match(ln.strip())
        if t:
            cur = {"actual": t.group(1).startswith("Current"), "marcos": []}
            blocks.append(cur)
            continue
        f = _FRAME.match(ln)
        if f and cur is not None:
            fn = L.clean_path(f.group(1))
            cur["marcos"].append({"f": fn, "l": int(f.group(2)), "fn": f.group(3).strip()})
    if not blocks:
        bad = {"marcos": []}
    else:
        bad = next((b for b in blocks if b["actual"]), blocks[0])
    pila = list(reversed(bad["marcos"]))[-MAX_FRAMES:]
    hilos = [["%s:%s" % (module_of(x["f"]), x["fn"]) for x in reversed(b["marcos"])][-10:]
             for b in blocks if b is not bad]
    return {"tipo": "NativeCrash:%s" % code, "mensaje": L.clean_text(first.strip()), "pila": pila,
            "causas": [], "hilos": hilos[:8]}

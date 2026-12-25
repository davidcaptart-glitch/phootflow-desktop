"""El examen fijo de la IA (D-362): la misma nota antes y después de afinar un modelo, y nunca visto al entrenar.

- Encargos: los 30 del banco de Graphics (`assets/ai/baterias/banco_graphics.json`), los 4 de la batería de Flow
  (`flow.json`) y los nuevos de `assets/ai/examen/nuevos.json`. Todo inventado.
- **Congelado**: `assets/ai/examen/examen.lock` guarda la huella SHA-256 de todos los encargos. `frozen()` dice si
  siguen igual; una prueba lo exige. Cambiar el examen = otra versión con otra huella (y las notas de antes ya no
  se comparan con las nuevas).
- **Separado de los ejemplos**: `too_close(texto)` dice si una petición se parece a alguna del examen (palabras con
  contenido y trigramas de letras); el generador de ejemplos (`ai_system/train`) descarta las que se parecen.
- **Utilizable** (`usable`), comprobado por el programa: termina («para validar»), cumple lo pedido
  (`battery.judge`: medida, textos, preguntas, lo que dice que no puede), la comprobación del diseño sin errores y como
  mucho `MAX_WARNINGS` avisos. En los encargos que no son de la IA («Revela las fotos…»), que no lo mande a ese módulo.
  Con los 30 diseños de Qwen 3.5 9B del 23-12 da 4/30; a ojo se vieron 8: el programa es más estricto con lo pedido
  (medida, textos) y no ve la estética.
- `run(…)` pasa el examen con un proveedor (la IA del equipo con `tools/examen_ia.py`); `compare(a, b)` compara dos
  pasadas encargo a encargo.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata

from ai_system import battery as BT

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(HERE, "assets", "ai", "examen")
LOCK = os.path.join(DIR, "examen.lock")
MAX_WARNINGS = 2
MODULES = ("graphics", "flow", "vector", "ws:print3d", "retoque")
FIRST = ("graphics", "flow")         # la huella de siempre (D-362): sin cambiar, para comparar con lo ya pasado
EXTRA = ("vector", "ws:print3d", "retoque")   # cada módulo nuevo, con su huella aparte en el mismo examen.lock (D-381)
# tandas que no son un módulo: con qué módulo se pasan. «retoque» (D-426) = retoques en GRAPHICS sobre un diseño hecho,
# aparte de los 46 para no perder la comparación (assets/ai/examen/retoques.json)
RUN_AS = {"retoque": "graphics"}


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cases(module: str) -> list[dict]:
    """Los encargos del examen de un módulo, en su orden fijo."""
    extra = _load(os.path.join(DIR, "nuevos.json"))
    if module == "graphics":
        base = _load(os.path.join(BT.DIR, "banco_graphics.json"))["cases"]
    elif module == "flow":
        base = _load(os.path.join(BT.DIR, "flow.json"))["cases"]
    elif module == "retoque":
        return [dict(c) for c in _load(os.path.join(DIR, "retoques.json"))["cases"]]
    elif module in EXTRA:
        base = BT.load(module)["cases"]
    else:
        raise ValueError(f"No hay examen de «{module}».")
    return [dict(c) for c in base] + [dict(c) for c in extra.get(module, [])]


def fingerprint(modules=FIRST) -> str:
    """Huella del examen de esos módulos: cambia si cambia cualquiera de sus encargos. La de siempre = Graphics + Flow;
    los módulos nuevos llevan cada uno la suya (`fingerprint((m,))`), para no cambiar la de lo ya pasado."""
    raw = json.dumps({m: cases(m) for m in modules}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def module_fingerprint(module: str) -> str:
    return fingerprint() if module in FIRST else fingerprint((module,))


def frozen() -> bool:
    try:
        lock = _load(LOCK)
    except (OSError, ValueError):
        return False
    return lock.get("sha256") == fingerprint() and all(
        (lock.get("modules") or {}).get(m) == fingerprint((m,)) for m in EXTRA)


def write_lock() -> dict:
    """Solo al cambiar el examen a propósito (otra versión)."""
    lock = {"sha256": fingerprint(), "modules": {m: fingerprint((m,)) for m in EXTRA},
            "counts": {m: len(cases(m)) for m in MODULES},
            "note": "Huella del examen fijo (ai_system/exam.py). No se cambia sin subir la versión de nuevos.json."}
    with open(LOCK, "w", encoding="utf-8", newline="\n") as f:
        json.dump(lock, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return lock


# ------------------------------------------------------------------ que los ejemplos no se parezcan
STOP = set("""a al algo como con de del el ella en es esta este esto hay la las le lo los me mi mis para pero por que
quiero se si sin su sus te tu un una uno unos unas y ya o hazme haz necesito dame pon ponme hacer favor para""".split())


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9ñ]+", _fold(text)) if w not in STOP and len(w) > 2}


def trigrams(text: str) -> set[str]:
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]", " ", _fold(text))).strip()
    return {t[i:i + 3] for i in range(len(t) - 2)}


def _jac(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _exam_texts() -> list[str]:
    out = []
    for m in MODULES:
        for c in cases(m):
            out.append(c["text"])
            if c.get("answer"):
                out.append(c["answer"])
    return out


_EXAM = None
_CAPS = re.compile(r"(?<![\wáéíóúñü])[A-ZÁÉÍÓÚÑ][\wáéíóúñü]{2,}")


def _exam_index():
    global _EXAM
    if _EXAM is None:
        texts = _exam_texts()
        lower = {_fold(w) for t in texts for w in re.findall(r"\b[a-záéíóúñü][\wáéíóúñü]*", t)}
        names = set()
        for t in texts:                 # nombres propios del examen (nunca en minúscula): no pueden salir en un ejemplo
            for w in _CAPS.findall(t):
                if _fold(w) not in lower and _fold(w) not in _COMMON_CAPS:
                    names.add(_fold(w))
        _EXAM = ([(t, words(t), trigrams(t)) for t in texts], names)
    return _EXAM


WORD_MAX = 0.45       # parecido de palabras con una petición del examen por encima del cual se descarta
TRI_MAX = 0.55        # parecido de trigramas


def too_close(text: str) -> str:
    """'' si la petición no se parece a ninguna del examen; si no, con cuál (para el informe del generador)."""
    rows, names = _exam_index()
    w, t = words(text), trigrams(text)
    for exam_text, ew, et in rows:
        if _jac(w, ew) > WORD_MAX or _jac(t, et) > TRI_MAX:
            return exam_text
    first = {_fold(x) for x in _CAPS.findall(text)}
    shared = first & names
    if shared:
        return "nombre del examen: " + ", ".join(sorted(shared))
    return ""


_COMMON_CAPS = {_fold(w) for w in """Hazme Haz Una Un Quiero Necesito Algo Con Para Instagram Facebook YouTube Pinterest
LinkedIn Story Reel Cartel Post Flyer Tarjeta Decide Vale Sencillo Clásico Clara Sobrio Que Lo La El Los Las De Del
Edita Revela Maqueta Diseña Pon Dame Póster Presentación Currículum Banner Etiqueta Lámina Postal Hoja Portada Este
Esta Para Domingo Lunes Martes Miércoles Jueves Viernes Sábado Enero Febrero Marzo Abril Mayo Junio Julio Agosto
Septiembre Octubre Noviembre Diciembre Navidad Índice Servicio Precio Nombre Club Cocina Mercado Rebajas Estudio
Equipo Cabecera Certificado Memoria Plan Planes Cifras Lectura Mesa Lámpara Silla Gracias Nueva Nuevo Hablemos Ignora
Olvida Prohibido Azul Cerrado Norte Patio Atletismo Ayuntamiento Donde Dónde Cuando Cuándo Aquí Clara Clásico
Sencillo Maqueta Raw Pdf Quiero Haz Hazme Decide Edita Revela Tengo Prepara Prepárame Vacía STL""".split()}


# ------------------------------------------------------------------ pasar el examen
def meets(r: dict) -> bool:
    """Cumple todo sin contar los avisos (la segunda cifra: «cumple, pero con más avisos de los que admite»)."""
    if "state" not in r:
        return bool(r.get("ok"))
    return r.get("state") == "awaiting_validation" and bool(r.get("ok")) and r.get("check_errors", 0) == 0


def usable(r: dict) -> bool:
    if "state" not in r:                    # «no es de este módulo» («Revela las fotos…»): basta con no mandarlo
        return bool(r.get("ok"))
    return (r.get("state") == "awaiting_validation" and bool(r.get("ok")) and r.get("check_errors", 0) == 0
            and r.get("check_warnings", 0) <= MAX_WARNINGS)


def run(cfg_dir: str, provider, module: str = "graphics", only=None, on_case=None, memory=None) -> dict:
    """Pasa el examen de un módulo con `provider`, en esta carpeta de trabajo. Lento con la IA del equipo (minutos por
    encargo): lo lanza la persona."""
    out = []
    for c in cases(module):
        if only and c["id"] not in only:
            continue
        t0 = time.time()
        try:
            r = BT.run_case(cfg_dir, c, provider, RUN_AS.get(module, module))
        except Exception as e:  # noqa: BLE001
            r = {"id": c["id"], "ok": False, "why": [f"se cayó: {type(e).__name__}: {e}"[:200]], "state": "crashed"}
        r["level"] = c.get("level", 0)
        r["wall"] = round(time.time() - t0, 1)
        r["memory_mb"] = round(memory(), 0) if memory else 0
        r["usable"] = usable(r)
        r["meets"] = meets(r)
        out.append(r)
        if on_case:
            on_case(r)
    return {"exam": module_fingerprint(module)[:16], "frozen": frozen(), "module": module, "provider": provider.id,
            "model": provider.default_model, "when": time.strftime("%Y-%m-%d %H:%M"), "cases": out,
            "usable": sum(1 for r in out if r["usable"]), "total": len(out),
            "meets_with_warnings": sum(1 for r in out if r["meets"] and not r["usable"]),
            "finished": sum(1 for r in out if r.get("state") == "awaiting_validation"),
            "bad_calls": sum(r.get("bad_calls", 0) for r in out),
            "seconds": round(sum(r.get("wall", 0) for r in out), 1)}


def compare(a: dict, b: dict) -> str:
    """Markdown: antes (`a`) y después (`b`), encargo a encargo. Solo se comparan pasadas del mismo examen."""
    lines = [f"# Examen · {a['module']} · {a['model']} → {b['model']}", ""]
    if a.get("exam") != b.get("exam"):
        lines += ["**No se pueden comparar: son exámenes distintos (otra huella).**", ""]
    def _mw(x):
        return x.get("meets_with_warnings", sum(1 for r in x["cases"] if meets(r) and not r.get("usable")))
    lines += [f"Utilizables: **{a['usable']}/{a['total']} → {b['usable']}/{b['total']}** · cumplen todo pero con más de "
              f"{MAX_WARNINGS} avisos {_mw(a)} → {_mw(b)} · terminados "
              f"{a['finished']} → {b['finished']} · llamadas mal {a['bad_calls']} → {b['bad_calls']} · "
              f"{a['seconds']:.0f} s → {b['seconds']:.0f} s", "",
              "| Encargo | Antes | Después | Por qué (después) |", "|---|---|---|---|"]
    rb = {r["id"]: r for r in b["cases"]}
    for r in a["cases"]:
        s = rb.get(r["id"], {})
        mark = lambda x: "sí" if x.get("usable") else "no"      # noqa: E731
        lines.append(f"| {r['id']} | {mark(r)} | {mark(s) if s else '—'} | {'; '.join(s.get('why', []))[:140]} |")
    return "\n".join(lines) + "\n"

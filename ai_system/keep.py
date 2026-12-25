"""D-426: la IA no toca lo que nadie le ha pedido cambiar. Para cualquier modelo, al retocar un diseño que ya existe.

`props(d)` = lo que no debe cambiar sin motivo de cada elemento (por id): color, efecto, fuente, imagen, texto, si se
ve, y el fondo de la página. Lo que hay que mover o encoger para que quepa (sitio, tamaño, tamaño de letra) no cuenta.
`drift(antes, ahora, textos)` = lo cambiado que la petición no nombra: cada `Change` dice qué era y cómo estaba, para
que el modelo lo devuelva o lo explique en una frase que vea la persona.

Sin Qt. Reglas de palabras generales: nada aquí reconoce encargos concretos.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from ai_system.literals import fold

COLOR = ("color", "fill", "stroke", "grad")
EFFECT = ("tfx", "fx_list", "adj", "art", "edge", "bw", "cc", "opacity", "radius", "stroke_w", "upper", "bold",
          "italic", "shape")
FONT = ("font",)
IMAGE = ("path", "src", "paths")
# qué palabras de la petición dan permiso para cambiar cada cosa (sin tildes ni mayúsculas)
ASK = {
    "color": ("color", "colores", "paleta", "marca", "fondo", "rojo", "azul", "verde", "amarillo", "negro", "blanco",
              "gris", "naranja", "morado", "violeta", "rosa", "dorado", "plateado", "oscuro", "claro", "contraste"),
    "efecto": ("efecto", "efectos", "sombra", "difumin", "desenfoc", "desenfoque", "brillo", "resplandor", "neon",
               "contorno", "3d", "degradado", "transparen", "opacidad", "redonde", "esquina", "negrita", "cursiva",
               "mayuscula", "borde", "blanco y negro"),
    "fuente": ("fuente", "letra", "tipografia", "tipo de letra"),
    "imagen": ("foto", "fotos", "imagen", "imagenes", "logo", "logos", "escudo", "dibujo", "icono"),
    "texto": ("escribe", "redacta", "reescribe", "traduce", "corrige", "idioma", "frase", "eslogan", "cambia el texto",
              "cambia el titulo", "otro texto", "otro titulo", "nuevo texto", "nuevo titulo", "fecha", "hora",
              "precio", "telefono", "direccion", "nombre"),       # nombrar el título para agrandarlo no es reescribirlo
    "quitado": ("quita", "quitar", "borra", "borrar", "elimina", "eliminar", "oculta", "ocultar", "sobra"),
    "añadido": (),
}
WHAT = {"color": "el color", "efecto": "el efecto", "fuente": "la fuente", "imagen": "la imagen", "texto": "el texto",
        "quitado": "se ha quitado u ocultado"}


@dataclass(frozen=True)
class Change:
    id: str
    name: str               # «Título», «fondo de la página 1»
    what: str               # color / efecto / fuente / imagen / texto / quitado
    before: str             # cómo estaba (para devolverlo)
    after: str

    def text(self) -> str:
        if self.what == "quitado":
            return f"«{self.name}» (id {self.id}) {WHAT['quitado']}: estaba a la vista"
        return f"{WHAT[self.what]} de «{self.name}» (id {self.id}): antes {self.before}, ahora {self.after}"


def _short(v) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True)
    return (s[:80] + "…") if len(s) > 80 else s


def _txt(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _elements(d: dict):
    pages = d.get("pages") or []
    if pages:
        for i, pg in enumerate(pages):
            for e in pg.get("elements", []) or []:
                yield i, e
    else:
        for e in d.get("elements", []) or []:
            yield 0, e


def props(d: dict | None) -> dict:
    """{id: {"name", "page", "color", "efecto", "fuente", "imagen", "texto", "visible"}} y el fondo de cada página."""
    out = {}
    if not isinstance(d, dict):
        return out
    pages = d.get("pages") or [{"bg": d.get("bg")}]
    for i, pg in enumerate(pages):
        bg = pg.get("bg", d.get("bg") if i == 0 else None)
        if bg is not None:
            out[f"bg:{i}"] = {"name": f"fondo de la página {i + 1}", "page": i, "color": _short(bg), "visible": True}

    def walk(page, e):
        if not isinstance(e, dict) or not e.get("id"):
            return
        p = {"name": str(e.get("name") or _txt(e.get("text"))[:30] or e.get("type", "elemento")), "page": page,
             "visible": not e.get("hidden") and e.get("visible", True) is not False}
        for group, keys in (("color", COLOR), ("efecto", EFFECT), ("fuente", FONT), ("imagen", IMAGE)):
            vals = {k: e[k] for k in keys if k in e}
            if group == "efecto" and "fx" in e and e.get("type") != "image":      # en imágenes, fx es el encuadre
                vals["fx"] = e["fx"]
            if vals:
                p[group] = _short(vals if len(vals) > 1 else next(iter(vals.values())))
        if "text" in e:
            p["texto"] = _txt(e["text"])
        out[str(e["id"])] = p
        for c in e.get("children", []) or []:
            walk(page, c)

    for page, e in _elements(d):
        walk(page, e)
    return out


def allowed(texts) -> set:
    t = " " + fold(" ".join(x for x in texts if isinstance(x, str))).lower() + " "
    return {k for k, words in ASK.items() if any(w in t for w in words)}


def drift(before: dict, now: dict, texts) -> list[Change]:
    """Lo que cambió desde `before` (de `props`) y la petición (`texts`: lo que dijo la persona) no nombra."""
    if not before:
        return []
    ok = allowed(texts)
    from ai_system import literals as LT
    lits = LT.from_person([x for x in texts if isinstance(x, str)])
    out = []
    for eid, b in before.items():
        n = now.get(eid)
        if n is None or (b.get("visible") and not n.get("visible")):
            if b.get("visible") and "quitado" not in ok:
                out.append(Change(eid, b["name"], "quitado", "a la vista", "fuera"))
            continue
        for what in ("color", "efecto", "fuente", "imagen", "texto"):
            if b.get(what) == n.get(what) or what in ok:
                continue
            if what == "texto" and lits and LT.missing(lits, [n.get("texto", "")]) != lits \
                    and LT.missing(lits, [b.get("texto", "")]) == lits:
                continue                                    # ahora lleva un dato que pidió la persona
            out.append(Change(eid, b["name"], what, _short(b.get(what, "—")), _short(n.get(what, "—"))))
    return out

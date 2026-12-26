"""SIGNAGE STUDIO · La revisión antes de fabricar, en tarjetas que se entienden (sin ventanas). Lo que se comprueba es de `produce.check`; aquí se junta lo que
es lo mismo, se dice en qué lado y se apunta dónde se arregla.

`cards(...)` → [{"kind": "bad" | "warn", "title", "more", "button", "go": (qué, cara, id del elemento)}]; lo que impide fabricar va delante."""
from __future__ import annotations

import production as PR
from signage import placing as PL
from signage.measure_page import BASIC_FACE

READ_M = 10.0                     # criterio nuestro, no una norma: lo que no se lee ni a 10 m, en un vehículo casi nadie lo lee
UNVERIFIED = ("unverified_geometry", "unverified_joint")
COUNT = ("cero", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve")


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def the(face: str) -> str:
    n = BASIC_FACE[face].lower()
    return ("la " if face == "rear" else "el ") + n


def at(face: str) -> str:
    return f"En {the(face)}"


def of(face: str) -> str:
    return "de la trasera" if face == "rear" else "del " + BASIC_FACE[face].lower()


def _cap(t: str) -> str:
    return t[0].upper() + t[1:]


def _one(n: int, one: str, many: str) -> str:
    return f"{COUNT[n] if n < len(COUNT) else n} {one if n == 1 else many}"


def cards(v: dict, sheets: dict, got: dict) -> list[dict]:
    out: list[dict] = []

    def add(bad: bool, title: str, more: str, button: str, what: str, face: str = "", el: str = "") -> None:
        out.append({"kind": "bad" if bad else "warn", "title": title, "more": more, "button": button, "go": (what, face, el)})
    lost = [f for f, x in got.items() if any(i["code"] in UNVERIFIED for i in x.issues)]
    if lost:
        if v.get("survey"):
            more = f"En {_and([the(f) for f in lost])} hay diseño en partes sin comprobar. Hasta acabar de medirlas solo salen como prueba."
        else:
            more = f"{_cap(_and([the(f) for f in lost]))} {'siguen' if len(lost) > 1 else 'sigue'} siendo del modelo genérico. " \
                   f"Hasta {'medirlos' if len(lost) > 1 else 'medirlo'} solo {'salen' if len(lost) > 1 else 'sale'} como prueba."
        add(True, "Las medidas del vehículo no están comprobadas", more, "Medir", "measure", lost[0])
    seen: set = set()
    for f, x in got.items():
        d = sheets[f]
        els = {e["id"]: e for e in d["elements"]}
        for i in x.issues:
            code, bad, el = i["code"], i["level"] == PR.ERROR, i.get("element")
            if i["level"] == PR.INFO or code in UNVERIFIED or code in ("in_no_print", "over_gap"):
                continue
            if code in ("panels", "overlap", "vehicle_changed", "icc", "not_approved"):
                if code in seen:
                    continue
                seen.add(code)
            if code == "panels":
                add(True, "Falta el ancho útil del rollo" if i["message"].startswith("Falta") else "Los paños no salen con esas medidas",
                    "Lo pone tu taller: sin él no se puede partir." if i["message"].startswith("Falta") else i["message"], "Poner", "panels", f)
            elif code == "overlap":
                add(True, "Falta el solape entre paños", "Sale más de uno y lo decide el taller.", "Poner", "panels", f)
            elif code == "vehicle_changed":
                add(True, "El vehículo del catálogo ha cambiado", i["message"], "Ver", "vehicle")
            elif code == "icc":
                add(bad, "No se puede usar el perfil de color de la imprenta" if bad else "Falta el perfil de color de la imprenta",
                    i["message"] if bad else "Los colores pueden cambiar un poco.", "Elegir…", "icc")
            elif code == "not_approved":
                add(False, "El cliente aún no ha aprobado esta propuesta", "Si la cambia después, lo impreso ya no vale.", "Enseñar", "client")
            elif code == "over_join":
                add(False, f"{at(f)}, «{PL.said(els[el])}» queda partido entre dos paños" if el in els else i["message"], "Se verá la unión en medio.", "Ver", "panels", f)
            elif code == "image_missing":
                add(True, i["message"], f"{at(f)}. Se ha movido o borrado.", "Buscarla", "design", f)
            elif code == "stale_sheet":
                add(True, f"La lámina {of(f)} es de otra versión del vehículo", "Rehaz la plantilla y revísala.", "Ver", "design", f)
            else:
                add(bad, i["message"], f"{at(f)}.", "Ver", "move3d" if el else "design", f, el or "")
        for h in PL.hits(d, v, f)[:2]:
            solid = h["zone"] == "no_print"
            size = f"{max(h['dm2'], 0.1):.1f}".replace(".", ",")
            add(solid, f"{at(f)}, «{PL.said(h['el'])}» cae sobre {h['what']}", f"Pisa una zona donde no se imprime ({size} dm²)." if solid else "Ahí no se ve entero.",
                "Ver", "move3d", f, h["el"]["id"])
        cross = PL.crosses(d, v, f)
        if cross:
            es = {e["id"]: e for e, _g in cross}
            gs = list(dict.fromkeys(g["name"].replace("la junta de la ", "La de la ").replace("la junta entre", "La que hay entre") for _e, g in cross))
            text = all(e.get("type") == "text" for e in es.values())
            add(False, f"{at(f)}, {_one(len(es), 'texto cruza' if text else 'elemento cruza', 'textos cruzan' if text else 'elementos cruzan')} una junta",
                " ".join(_cap(g) + "." for g in gs[:2]), "Ver", "move3d", f, next(iter(es)))
        small = min((e for e in d["elements"] if PL.matters(e, d) and e.get("type") == "text" and not PL.SH.is_template(e)), key=PL.reads_to, default=None)
        if small is not None and PL.reads_to(small) < READ_M:
            n = PL.name(small)
            who = f"La web {of(f)}" if "web" in n.lower() or "www." in small.get("text", "").lower() else f"«{PL.said(small)}», {of(f).replace('del ', 'en el ').replace('de la', 'en la')},"
            add(False, f"{who} solo se lee hasta unos {PL.reads_to(small):.0f} m", f"Sus letras miden {PL.cap_mm(small):.0f} mm.", "Ver", "move3d", f, small["id"])
    return sorted(out, key=lambda c: c["kind"] != "bad")


def summary(cs: list[dict]) -> str:
    bad, warn = sum(c["kind"] == "bad" for c in cs), sum(c["kind"] == "warn" for c in cs)
    a = "" if not bad else f"{bad} {'cosa impide' if bad == 1 else 'cosas impiden'} fabricar"
    b = "" if not warn else f"{warn} {'aviso' if warn == 1 else 'avisos'}"
    return " · ".join(x for x in (a, b) if x) or "Todo listo"


def files_state(cs: list[dict]) -> str:
    """Lo que falta para los archivos del taller, en dos palabras; "" = nada."""
    what = {c["go"][0] for c in cs if c["kind"] == "bad"}
    return "Falta medir" if "measure" in what else "Faltan los paños" if "panels" in what else "Falta corregir" if what else ""

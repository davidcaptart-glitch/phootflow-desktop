"""Uso → medida y formato de entrega (D-252), sin Qt y sin red.

Sale de lo que ya existe en PhootFlow, nunca de lo que recuerde el modelo:
- los tamaños de Graphics (`graphics_engine.PRESETS`): los que acepta `graphics.doc.new` por su nombre;
- los productos de imprenta y gran formato (`production.CATEGORIES`, `SIGN_GROUPS`, `ORIENTATIVE`): medida, sangrado
  y margen de seguridad; los que no son una norma se dicen orientativos (los decide el taller);
- los perfiles de entrega para pantalla (`flow_render.DELIVERY`): Instagram, historias, WhatsApp, correo, web.

`for_use(texto)` devuelve las opciones que encajan con el uso, con quién decide lo que no decide PhootFlow (la
imprenta, el taller). La IA lo consulta con la herramienta `graphics_formats`; la batería mide si acierta.
"""
from __future__ import annotations

import unicodedata

# palabras del uso → familias (sin tildes, minúsculas)
USES = {
    "screen_social": ("instagram", "insta", "redes", "movil", "historia", "historias", "story", "reel", "facebook",
                      "linkedin", "publicacion", "post", "tiktok", "pinterest", "youtube"),
    "screen_message": ("whatsapp", "correo", "email", "mail", "mensaje", "web", "pagina", "newsletter"),
    "print_small": ("imprimir", "imprenta", "flyer", "folleto", "octavilla", "postal", "invitacion", "tarjeta",
                    "papel", "repartir", "buzon", "mesa", "menu", "carta"),
    "print_wall": ("cartel", "poster", "calle", "pared", "pegar", "pegado", "escaparate", "tablon", "farola",
                   "mupi", "parada"),
    "print_large": ("lona", "valla", "roll", "rollup", "photocall", "gran formato", "fachada", "rotulo", "vinilo",
                    "stand", "feria"),
    "screen_slides": ("presentacion", "proyector", "pantalla", "diapositiva", "charla"),
}
# qué tamaños de Graphics y qué productos sirven para cada familia
GRAPHICS = {
    "screen_social": ("Instagram vertical 4:5", "Instagram cuadrado", "Story / Reel", "Publicación de Facebook",
                      "Post de LinkedIn"),
    "screen_message": ("Cabecera de email", "Banner web", "Instagram cuadrado"),
    "print_small": ("A5 (flyer)", "A6 (postal)", "Flyer DL", "A4 vertical", "Tarjeta de visita"),
    "print_wall": ("Póster A3", "Póster A2", "A4 vertical"),
    "print_large": ("Roll up 85 × 200",),
    "screen_slides": ("Presentación 16:9", "Presentación 4:3"),
}
DELIVER = {
    "screen_social": ("ig_post", "ig_square", "story"),
    "screen_message": ("whatsapp", "email", "web"),
    "screen_slides": ("web_hd",),
}
PRINT = {"print_small", "print_wall", "print_large"}
PRINT_NOTE = ("PDF de imprenta con sangrado y marcas de corte. El papel, el sangrado exacto y si quieren CMYK los "
              "decide la imprenta: confírmalo con ella.")


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def families(text: str) -> list[str]:
    """Las familias de uso que nombra el texto, en el orden en que aparecen."""
    t = " " + _plain(text) + " "
    hits = []
    for fam, words in USES.items():
        pos = [t.find(" " + w) for w in words if (" " + w) in t]
        if pos:
            hits.append((min(pos), fam))
    return [f for _p, f in sorted(hits)]


def _graphics(name: str) -> dict | None:
    import graphics_engine as G
    p = G.preset_info(name)
    if p is None:
        return None
    grp, n, w, h, unit = p
    return {"size": n, "w": w, "h": h, "unit": unit, "group": grp}


def _delivery(key: str) -> dict | None:
    try:
        import flow_render as FR
        prof = FR.DELIVERY.get(key)
    except Exception:  # noqa: BLE001
        return None
    return {"key": key, "name": prof["name"]} if prof else None


def _products(fam: str) -> list[dict]:
    try:
        import production as PR
    except Exception:  # noqa: BLE001
        return []
    groups = {"print_wall": "Cartelería", "print_large": "Rotulación y gran formato"}
    if fam not in groups:
        return []
    out = []
    for p in PR.sign_products(groups[fam]):
        out.append({"name": p["name"], "w_mm": p["w_mm"], "h_mm": p["h_mm"], "bleed_mm": p["bleed_mm"],
                    "safe_mm": p["safe_mm"],
                    "who_decides": ("el taller: " + p["orientative"]) if p["orientative"] else ""})
    return out


def for_use(text: str) -> dict:
    """Las opciones de medida y entrega que encajan con el uso descrito. Si no se sabe el uso, lo dice: hay que
    preguntarlo («¿lo vas a imprimir o es para el móvil?»), no suponerlo."""
    fams = families(text)
    if not fams:
        return {"known": False,
                "ask": "No sé aún dónde se va a ver. Pregunta, sin jerga: «¿lo vas a imprimir o es para el móvil?».",
                "uses": list(USES)}
    out = {"known": True, "uses": []}
    for fam in fams:
        item = {"use": fam, "print": fam in PRINT,
                "graphics_sizes": [x for x in (_graphics(n) for n in GRAPHICS.get(fam, ())) if x],
                "deliver": ([PRINT_NOTE] if fam in PRINT else
                            [d["name"] for d in (_delivery(k) for k in DELIVER.get(fam, ())) if d])}
        prods = _products(fam)
        if prods:
            item["products"] = prods
            item["note"] = ("Si la medida no está en graphics_sizes, créalo a medida (width, height, unit «mm») con la "
                            "del producto.")
        out["uses"].append(item)
    if len(fams) > 1 and any(f in PRINT for f in fams) and any(f not in PRINT for f in fams):
        out["mixed"] = ("Pide papel y pantalla a la vez: son dos piezas (una para imprimir y otra para el móvil) o "
                        "hay que preguntar cuál es la principal.")
    return out

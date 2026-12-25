"""La medida que pide la persona, para cualquier modelo (D-424): si el encargo o lo que contesta nombra una medida del
catálogo («post de LinkedIn», «banner web», «cartel A4»), o al menos dice si es para imprimir o para la pantalla
(«un cartel para la puerta», «un post para Instagram»), la pone el programa y no el modelo.

Sin Qt: recibe la lista de medidas (grupo, nombre, ancho, alto, unidad), la de `graphics_engine.PRESETS`.
Reglas generales, de palabras: nada aquí reconoce encargos concretos.

`wanted(textos, presets)` → `Want(names, default, why)` o None. Manda el último texto que decide (la respuesta de la
persona gana a la petición); un texto que nombra dos cosas distintas («un cartel que sirva de post») no decide.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ai_system.literals import fold

# frase → (medidas que valen, la que se pone). De más concreta a menos: gana la frase más larga que aparece.
PHRASES = {
    "post de linkedin": (("Post de LinkedIn",), "Post de LinkedIn"),
    "publicacion de linkedin": (("Post de LinkedIn",), "Post de LinkedIn"),
    "post para linkedin": (("Post de LinkedIn",), "Post de LinkedIn"),
    "banner de linkedin": (("Banner de LinkedIn",), "Banner de LinkedIn"),
    "portada de linkedin": (("Banner de LinkedIn",), "Banner de LinkedIn"),
    "post de facebook": (("Publicación de Facebook",), "Publicación de Facebook"),
    "post para facebook": (("Publicación de Facebook",), "Publicación de Facebook"),
    "publicacion de facebook": (("Publicación de Facebook",), "Publicación de Facebook"),
    "portada de facebook": (("Portada de Facebook",), "Portada de Facebook"),
    "miniatura de youtube": (("Miniatura de YouTube",), "Miniatura de YouTube"),
    "miniatura para youtube": (("Miniatura de YouTube",), "Miniatura de YouTube"),
    "pin de pinterest": (("Pinterest",), "Pinterest"),
    "post de instagram": (("Instagram cuadrado", "Instagram vertical 4:5"), "Instagram cuadrado"),
    "post para instagram": (("Instagram cuadrado", "Instagram vertical 4:5"), "Instagram cuadrado"),
    "publicacion de instagram": (("Instagram cuadrado", "Instagram vertical 4:5"), "Instagram cuadrado"),
    "historia de instagram": (("Story / Reel",), "Story / Reel"),
    "story": (("Story / Reel",), "Story / Reel"),
    "stories": (("Story / Reel",), "Story / Reel"),
    "reel": (("Story / Reel",), "Story / Reel"),
    "banner web": (("Banner web",), "Banner web"),
    "banner para la web": (("Banner web",), "Banner web"),
    "banner de la web": (("Banner web",), "Banner web"),
    "cabecera de email": (("Cabecera de email",), "Cabecera de email"),
    "cabecera para el email": (("Cabecera de email",), "Cabecera de email"),
    "cabecera de correo": (("Cabecera de email",), "Cabecera de email"),
    "boletin de correo": (("Cabecera de email",), "Cabecera de email"),
    "newsletter": (("Cabecera de email",), "Cabecera de email"),
    "tarjeta de visita": (("Tarjeta de visita",), "Tarjeta de visita"),
    "certificado": (("Certificado A4 horizontal", "A4 horizontal", "A4 vertical", "Documento A4"),
                    "Certificado A4 horizontal"),
    "curriculum": (("Currículum A4", "Documento A4", "A4 vertical"), "Currículum A4"),
    "roll up": (("Roll up 85 × 200",), "Roll up 85 × 200"),
    "roll-up": (("Roll up 85 × 200",), "Roll up 85 × 200"),
    "a4 horizontal": (("A4 horizontal", "Certificado A4 horizontal"), "A4 horizontal"),
    "a4 vertical": (("A4 vertical", "Documento A4", "Currículum A4"), "A4 vertical"),
    "cartel a4": (("A4 vertical",), "A4 vertical"),
    "cartel a3": (("Póster A3",), "Póster A3"),
    "poster a3": (("Póster A3",), "Póster A3"),
    "cartel a2": (("Póster A2",), "Póster A2"),
    "poster a2": (("Póster A2",), "Póster A2"),
    "flyer": (("A5 (flyer)", "Flyer DL", "A6 (postal)"), "A5 (flyer)"),
    "folleto": (("A5 (flyer)", "Flyer DL", "A4 vertical"), "A5 (flyer)"),
    "octavilla": (("A5 (flyer)", "Flyer DL", "A6 (postal)"), "A5 (flyer)"),
    "postal": (("A6 (postal)", "10 × 15 cm"), "A6 (postal)"),
    "diapositivas": (("Presentación 16:9", "Presentación 4:3", "Pantalla 4:3"), "Presentación 16:9"),
    "cartel": (("A4 vertical", "Póster A3", "Póster A2", "Cartel 40 × 30 cm"), "Póster A3"),
    "poster": (("A4 vertical", "Póster A3", "Póster A2", "Cartel 40 × 30 cm"), "Póster A3"),
}
# solo el medio: papel o pantalla (las medidas en mm o en px del catálogo)
PRINT = ("papel", "imprimir", "impreso", "imprenta", "para pegar", "para colgar", "para firmar")
SCREEN = ("para instagram", "en instagram", "redes sociales", "whatsapp", "para la web", "en la web", "por email", "por correo",
          "pantalla", "online")
INSIDE = ("Logo",)          # nombres del catálogo que casi siempre son algo que va dentro («un cartel con el logo»)
PRINT_DEFAULT, SCREEN_DEFAULT = "A4 vertical", "Instagram cuadrado"


@dataclass(frozen=True)
class Want:
    names: tuple            # las medidas que valen
    default: str            # la que pone el programa si la del modelo no vale
    why: str                # lo que lo dice («post de LinkedIn»)


def _has(text: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def _one(text: str, presets) -> Want | None:
    t = fold(text).lower()
    names = {p[1] for p in presets}
    hits = [(len(ph), ph) for ph in PHRASES if _has(t, ph)]
    for p in presets:                                       # el nombre tal cual del catálogo
        ph = fold(p[1]).lower()
        if len(ph) > 3 and p[1] not in INSIDE and _has(t, ph):
            hits.append((len(ph) + 1, "=" + p[1]))
    if hits:
        hits.sort(reverse=True)
        found = []
        for _n, ph in hits:
            if ph.startswith("="):
                w = Want((ph[1:],), ph[1:], ph[1:])
            else:
                ok, d = PHRASES[ph]
                w = Want(tuple(x for x in ok if x in names), d, ph)
            if w.default not in names:
                continue
            if any(set(w.names) & set(f.names) or w.default in f.names or f.default in w.names for f in found):
                continue                                    # la misma idea dicha de otra forma
            found.append(w)
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            return _medium(found, presets)
    pr, sc = any(_has(t, w) for w in PRINT), any(_has(t, w) for w in SCREEN)
    if pr != sc:
        unit = "mm" if pr else "px"
        return Want(tuple(p[1] for p in presets if p[4] == unit), PRINT_DEFAULT if pr else SCREEN_DEFAULT,
                    next(w for w in (PRINT if pr else SCREEN) if _has(t, w)))
    return None


def _medium(found, presets) -> Want | None:
    """Dos cosas nombradas: solo decide si van en el mismo medio y una es la que manda (la más concreta)."""
    unit = {p[1]: p[4] for p in presets}
    units = {unit.get(f.default) for f in found}
    return found[0] if len(units) == 1 and len(found[0].names) == 1 else None


def wanted(texts, presets) -> Want | None:
    """La medida que pide la persona: el último texto que decide."""
    for t in reversed([x for x in texts if isinstance(x, str) and x.strip()]):
        w = _one(t, presets)
        if w is not None:
            return w
    return None


def fits(want: Want, presets, size: str = "", width: float = 0, height: float = 0, unit: str = "") -> bool:
    """¿La medida que da el modelo es una de las que valen?"""
    if size:
        return size in want.names
    if not (width and height):
        return True                                         # no ha dado medida: ya se encarga la herramienta
    for p in presets:
        if p[1] in want.names and p[4] == (unit or "px") and abs(p[2] - float(width)) < 0.5 \
                and abs(p[3] - float(height)) < 0.5:
            return True
    return False

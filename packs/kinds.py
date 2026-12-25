"""Tipos de pack (sin Qt): qué piezas tiene cada uno y qué huecos tiene cada pieza. Datos, no dibujo.

Un hueco es `{"id", "kind", "bind", "required", "text"}`:

- `kind`: «text» (una línea o un bloque), «list» (varias líneas: alineación, goleadores, clasificación), «photo»,
  «crest» (escudo o, sin él, iniciales), «score» (marcador) o «colors» (los del club).
- `bind`: la clave del dato que lo llena (`match_data.KEYS`); None = texto fijo del pack (`text`), que se puede
  cambiar a mano («¡REMONTADA!»).
- `required`: si falta el dato, se avisa (`engine.missing`); si no, el hueco queda limpio sin avisar.

Dónde va cada hueco y cómo se ve lo dice el **estilo** (`packs.styles`), nunca esto: así un estilo nuevo vale para
todas las piezas sin tocar código. Los nombres de los huecos son el contrato entre los dos.
"""
from __future__ import annotations

import copy


def _slot(sid: str, kind: str, bind: str | None = None, required: bool = False, text: str = "") -> dict:
    return {"id": sid, "kind": kind, "bind": bind, "required": required, "text": text}


# Huecos comunes a todas las piezas del partido: la cabecera y el pie
_COMMON = [_slot("club", "text", "club_short"), _slot("crest_club", "crest", "crest_club"),
           _slot("crest_rival", "crest", "crest_rival"), _slot("competition", "text", "competition_line"),
           _slot("place", "text", "place"), _slot("colors", "colors", "colors")]
_DATE = [_slot("date", "text", "date")]          # la fecha en el pie de las demás piezas (en la previa, obligatoria)

MATCH = {
    "id": "match", "name": "Jornada de partido", "source": "sports",
    "pieces": [
        {"id": "previa", "name": "Previa", "photo": "Un jugador en acción, con aire a un lado",
         "slots": [_slot("title", "text", None, text="Día de partido"), _slot("rival", "text", "rival", True),
                   _slot("date", "text", "date", True), _slot("time", "text", "time", True),
                   _slot("photo", "photo", "photo:previa")] + _COMMON},
        {"id": "alineacion", "name": "Alineación", "photo": "",
         "slots": [_slot("title", "text", "lineup_title"), _slot("rival", "text", "rival"),
                   _slot("lineup", "list", "lineup", True), _slot("formation", "list", "formation")] + _COMMON
                  + _DATE},
        {"id": "resultado", "name": "Resultado", "photo": "Una celebración",
         "slots": [_slot("title", "text", None, text="Final"), _slot("rival", "text", "rival", True),
                   _slot("score", "score", "score", True), _slot("scorers", "list", "scorers_us"),
                   _slot("rival_scorers", "list", "scorers_them"), _slot("photo", "photo", "photo:resultado")]
                  + _COMMON + _DATE},
        {"id": "mvp", "name": "Mejor jugador", "photo": "El jugador del partido, de frente",
         "slots": [_slot("title", "text", None, text="Jugador del partido"), _slot("name", "text", "mvp", True),
                   _slot("number", "text", "mvp_number"), _slot("note", "text", "mvp_note"),
                   _slot("photo", "photo", "photo:mvp")] + _COMMON + _DATE},
        {"id": "resumen", "name": "Resumen", "photo": "Cuatro fotos de momentos distintos",
         "slots": [_slot("title", "text", None, text="Así fue"), _slot("score", "score", "score", True),
                   _slot("table", "list", "table"), _slot("photos", "photo", "photo:resumen")] + _COMMON + _DATE},
    ],
}

KINDS = {"match": MATCH}


def kind(kid: str) -> dict:
    if kid not in KINDS:
        raise KeyError(f"No hay packs de tipo «{kid}».")
    return copy.deepcopy(KINDS[kid])


def piece(kid: str, pid: str) -> dict:
    return next(p for p in kind(kid)["pieces"] if p["id"] == pid)


def slots(kid: str, pid: str) -> dict:
    return {s["id"]: s for s in piece(kid, pid)["slots"]}


def slot_names(kid: str) -> set[str]:
    """Todos los nombres de hueco de un tipo de pack: lo que un estilo puede colocar."""
    return {s["id"] for p in kind(kid)["pieces"] for s in p["slots"]}

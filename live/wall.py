"""La pantalla del evento sin ventana: qué foto toca y cómo se ve (lámina 4, D-217). Sin Qt.

    pl = Playlist(); pl.update(sesion.wall("kept"), ahead=True); clave = pl.next()

Qué puede salir lo decide `session.LiveSession.wall`: aquí solo se ordena. Lo que se ve en cada evento va en su `directo.json`
(«meta»/«wall»); el aspecto y la pantalla se recuerdan además en el equipo (`directo\\pantalla.json`), pero **qué fotos salen
nunca se hereda** de otro evento: siempre se empieza por las que conservas. Tampoco el QR de la galería.
"""
from __future__ import annotations

import json
import os

from . import store as ST

KEPT, FAV, ALL = "kept", "fav", "all"
FADE, CUT, ZOOM = "fade", "cut", "zoom"
DEFAULTS = {"which": KEPT, "effect": FADE, "every": 6, "ahead": True, "logo": True, "title": False, "screen": "", "qr": False}
CHOICES = {"which": (KEPT, FAV, ALL), "effect": (FADE, CUT, ZOOM), "every": (4, 6, 10)}


def clean(d) -> dict:
    """Solo claves y valores que valen; lo demás, como de fábrica."""
    out = dict(DEFAULTS)
    for k, v in (d.items() if isinstance(d, dict) else ()):
        if k in CHOICES:
            if v in CHOICES[k] and not isinstance(v, bool):
                out[k] = v
        elif k in out and type(v) is type(out[k]):
            out[k] = v
    return out


def _file(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "directo", "pantalla.json")


def load(cfg_dir: str, session) -> dict:
    mine = session.store.get("meta", "wall") if session.store else None
    if mine:
        return clean(mine)
    try:
        with open(_file(cfg_dir), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    return dict(clean(d), which=KEPT, qr=False)


def save(cfg_dir: str, session, opts: dict) -> None:
    session.store.put("meta", "wall", opts)
    session.store.flush()
    os.makedirs(os.path.dirname(_file(cfg_dir)), exist_ok=True)
    ST.write_atomic(_file(cfg_dir), json.dumps({k: v for k, v in opts.items() if k not in ("which", "qr")}, ensure_ascii=False).encode("utf-8"))


class Playlist:
    """La vuelta de fotos: en orden, y las recién aprobadas delante (o al final, a su turno)."""

    def __init__(self):
        self.items: dict[str, dict] = {}
        self.order: list[str] = []
        self.first: list[str] = []                              # nuevas que saltan delante
        self.seen: set[str] = set()                             # las que ya han estado: al volver no son nuevas
        self.at = -1                                            # por dónde va la vuelta

    def reset(self) -> None:
        self.__init__()

    def update(self, items: list[dict], ahead: bool = True) -> None:
        starting = not self.seen
        self.items = {i["key"]: i for i in items}
        gone = sum(k not in self.items for k in self.order[:self.at + 1])
        self.order = [k for k in self.order if k in self.items]
        self.at -= gone
        have = set(self.order)
        for k in self.items:
            if k not in have:
                self.order.append(k)
                if ahead and not starting and k not in self.seen:
                    self.first.append(k)
        self.first = [k for k in self.first if k in self.items] if ahead else []
        self.seen |= set(self.items)

    def next(self) -> str:
        """La que toca, y avanza. «» si no hay ninguna."""
        if self.first:
            return self.first.pop(0)
        if not self.order:
            return ""
        self.at = (self.at + 1) % len(self.order)
        return self.order[self.at]

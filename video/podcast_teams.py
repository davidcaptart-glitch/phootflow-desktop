"""Los equipos de PODCAST, sin Qt: quién lleva cada cámara y cada micrófono, para no decirlo en cada charla. Solo en este equipo (`<datos>/video/equipos.json`);
no guardan archivos, ni sus rutas, ni nada de las voces."""
from __future__ import annotations

import json
import os
import re

from video.model import VideoError

TOP = 40


def _path(cfg: str) -> str:
    return os.path.join(cfg, "video", "equipos.json")


def load(cfg: str) -> list[dict]:
    """[{name, slots: [{kind: «cam»|«mic», person, look}]}], por nombre. Un archivo dañado se aparta y se empieza de nuevo."""
    p = _path(cfg)
    try:
        with open(p, encoding="utf-8") as f:
            got = json.load(f)
        out = [{"name": str(t["name"]), "slots": [{"kind": "mic" if s["kind"] == "mic" else "cam", "person": str(s["person"]), "look": str(s.get("look") or "")} for s in t["slots"]]}
               for t in got["teams"]]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        try:
            os.replace(p, p[:-5] + ".dañado.json")
        except OSError:
            pass
        return []
    return sorted(out, key=lambda t: t["name"].casefold())


def _write(cfg: str, teams: list[dict]) -> None:
    p = _path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"schema": 1, "teams": teams}, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def look(path: str) -> str:
    """Lo que se repite de un día a otro en el nombre de un archivo: sin números. «ZOOM0012_LR» → «zoom_lr»."""
    return re.sub(r"[\W\d_]+", " ", os.path.splitext(os.path.basename(path))[0].lower()).strip()


def save(cfg: str, name: str, rows: list[tuple[str, str, str]]) -> None:
    """`rows` = [(«cam»|«mic», persona, ruta)]. Con el nombre de otro, lo sustituye."""
    name = name.strip()
    if not name:
        raise VideoError("Ponle un nombre al equipo.")
    teams = [t for t in load(cfg) if t["name"].casefold() != name.casefold()]
    if len(teams) >= TOP:
        raise VideoError(f"Hay {TOP} equipos guardados: borra alguno.")
    _write(cfg, [*teams, {"name": name, "slots": [{"kind": k, "person": p.strip(), "look": look(f)} for k, p, f in rows]}])


def delete(cfg: str, name: str) -> None:
    _write(cfg, [t for t in load(cfg) if t["name"] != name])


def match(team: dict, rows: list[tuple[str, str]]) -> list[str | None]:
    """`rows` = [(«cam»|«mic», ruta)] → la persona de cada una; None = el equipo no dice nada de ella. Primero por cómo se llama el archivo, si solo cuadra
    con uno; el resto, por orden."""
    out: list[str | None] = [None] * len(rows)
    for kind in ("cam", "mic"):
        slots, mine = [s for s in team["slots"] if s["kind"] == kind], [i for i, r in enumerate(rows) if r[0] == kind]
        for s in list(slots):
            hits = [i for i in mine if s["look"] and look(rows[i][1]) == s["look"]]
            if len(hits) == 1 and sum(x["look"] == s["look"] for x in slots) == 1:
                out[hits[0]] = s["person"]
                mine.remove(hits[0])
                slots.remove(s)
        for i, s in zip(mine, slots):
            out[i] = s["person"]
    return out

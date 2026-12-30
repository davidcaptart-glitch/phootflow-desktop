"""«Llevar a Montar»: la charla, con sus cortes y su sonido, a un montaje de VIDEO (sin Qt). El de siempre si ya se llevó: los títulos, la música y lo demás que se
haya puesto allí se queda; solo se cambian los planos."""
from __future__ import annotations

import copy
import os

import video.model as M
import video.podcast as P
from podcast.store import share
from video.store import STORE as VIDEO


def flat(doc: dict) -> dict:
    """La charla montada, para guardarla en MP4 o llevarla a otro programa. No cambia `doc`."""
    out = dict(doc, tracks=[M.new_track("video")], podcast=copy.deepcopy(doc["podcast"]))
    P.build(out)
    return out


def montage(cfg: str, doc: dict) -> str:
    """El id de su montaje en VIDEO. Sale del suyo, sin apuntarlo en la charla: deshacer no lo pierde, y una charla duplicada tiene su propio montaje. El de una
    charla que se hizo dentro de VIDEO es el que ya tenía."""
    return doc["id"] if os.path.isfile(VIDEO.path_of(cfg, doc["id"])) else "charla-" + doc["id"]


def there(cfg: str, doc: dict) -> dict | None:
    """Su montaje en VIDEO, si se llevó y sigue allí."""
    pid = montage(cfg, doc)
    try:
        return VIDEO.recovery(cfg, pid) or VIDEO.load(cfg, pid) if os.path.isfile(VIDEO.path_of(cfg, pid)) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cuts(doc: dict) -> dict:
    return {k: v for k, v in M.to_json(doc["podcast"]).items() if k != "built"}


def cuts_of(video: dict | None) -> dict | None:
    """Los cortes que hay en Montar, o None si no se han llevado."""
    return None if video is None or not video.get("podcast") or not P.built(video) else cuts(video)


def state(cfg: str, doc: dict, video: dict | None = None) -> str:
    """«» = no se ha llevado; «old» = la charla ha cambiado desde entonces; «ok»."""
    c = cuts_of(video or there(cfg, doc))
    return "" if c is None else "ok" if c == cuts(doc) else "old"


def touched(video: dict) -> bool:
    return P.touched(video)


def take(cfg: str, doc: dict, video: dict | None = None) -> str:
    """Lo guarda en VIDEO y devuelve su archivo. La charla no cambia."""
    v = video
    if v is None:
        v = M.new_project()
        v.update(id=montage(cfg, doc), name=doc["name"], format=doc["format"], fps=doc["fps"])
    was = (v.get("podcast") or {}).get("built")
    v["podcast"] = dict(copy.deepcopy(doc["podcast"]), built=was)
    v["podcast_from"] = doc["id"]
    need = M.used_media(doc) | {doc["podcast"].get("sound")}
    for k in need & set(doc["media"]):
        m = v["media"][k] = copy.deepcopy(doc["media"][k])
        if m.get("own"):
            dst = os.path.join(VIDEO.voice_dir(cfg, v["id"]), os.path.basename(str(m["own"])))
            share(m["path"], dst)
            m["path"] = dst
    P.build(v)
    path = VIDEO.save(cfg, v)
    VIDEO.discard_recovery(cfg, v["id"])                         # lo guardado a medias ya va dentro
    return path

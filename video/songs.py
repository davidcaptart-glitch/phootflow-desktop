"""Una canción de MUSIC en el montaje (sin ventana), con el mismo trato que una animación de MOTION (`video.over`).

El proyecto guarda **una copia fija** del sonido tal como estaba al traerla (`proyectos/<id>/canciones/<huella>.wav`) y se acuerda de qué canción salió. Así
nada cambia solo: si la canción cambia se avisa, y deshacer vuelve de verdad a la de antes. Para el montaje es un sonido más (`kind: "audio"`)."""
from __future__ import annotations

import hashlib
import json
import os
import time
from fractions import Fraction as F

import music.model as MM
from music.model import MusicError
from video.model import VideoError

EXT = MM.EXT


def _file(m: dict) -> list:
    """El archivo de sonido que usa la canción, como está ahora (si no está, como estaba)."""
    try:
        st = os.stat(m["path"])
        size, mtime = st.st_size, st.st_mtime
    except OSError:
        size, mtime = m.get("size"), m.get("mtime") or 0
    return [os.path.normcase(m["path"]), size, int(mtime)]


def sig(doc: dict) -> str:
    """La huella de lo que se oye: ni nombres, ni pistas calladas, ni los acordes y las partes apuntados, ni la hora en que se guardó."""
    from music.mix import heard

    def part(p):
        out = {k: v for k, v in p.items() if k not in ("id", "name", "notes", "media", "follow")}
        if "media" in p:
            out["file"] = _file(doc["media"][p["media"]])
        else:
            out["notes"] = sorted([n["at"], n["len"], n["pitch"], n["vel"]] for n in p["notes"])
        return out
    j = [doc["bpm"], MM.at(doc, MM.length(doc)),
         [[t["kind"], t.get("instrument"), t["volume"], t["pan"], t["room"], [part(p) for p in t["parts"]]] for t in heard(doc) if t["parts"]]]
    return hashlib.sha256(json.dumps(j, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return MM.normalize(json.load(f))
    except (OSError, ValueError, KeyError, TypeError) as e:                 # MusicError también es ValueError
        raise VideoError(str(e) if isinstance(e, MusicError) else f"No se puede leer la canción «{os.path.basename(path)}».") from e


def keep(cfg: str, folder: str, path: str, progress=None, cancelled=None) -> dict:
    """Guarda en `folder` el sonido de la canción de `path` como está ahora. Devuelve su ficha para `ops.add_media`. Tarda: en un hilo que no sea
    el de la ventana. Lanza `VideoError`, o `sound_core.read_qt.Cancelled` si se para."""
    import music.export as E
    import music.mix as X
    from sound_core import RATE
    from sound_core.files import SoundError
    from sound_core.read_qt import Cancelled, decode
    doc = read(path)
    s = sig(doc)
    p = os.path.join(folder, s + ".wav")
    try:
        if not os.path.isfile(p):
            os.makedirs(folder, exist_ok=True)
            E.inside(doc, p, X.files(cfg), 16, progress, cancelled)            # se escribe al lado: una a medias nunca ocupa su sitio
        n = os.path.getsize(decode(p, cfg, None, cancelled)) // 4            # como cualquier otro sonido, listo para tocarlo
    except E.Cancelled as e:
        raise Cancelled() from e
    except (MusicError, SoundError) as e:
        raise VideoError(str(e)) from e
    st = os.stat(p)
    return {"kind": "audio", "song": True, "path": p, "own": s + ".wav", "orig": os.path.abspath(path), "sig": s, "name": doc["name"],
            "duration": F(n, RATE), "size": st.st_size, "mtime": st.st_mtime}


_seen: dict = {}


def state(m: dict) -> str:
    """La canción de la que salió esa copia: ok · changed · missing (no está o no se lee; la copia sigue valiendo)."""
    try:
        st = os.stat(m["orig"])
        key = (st.st_size, st.st_mtime_ns)
        got = _seen.get(m["orig"])
        if got is None or got[0] != key or time.time() - st.st_mtime < 2:      # recién guardada: la hora del archivo no distingue dos seguidas
            got = _seen[m["orig"]] = (key, read(m["orig"]))
        return "ok" if sig(got[1]) == m["sig"] else "changed"               # la huella, siempre: puede haber cambiado un archivo que usa
    except (OSError, KeyError, VideoError):
        return "missing"

"""Al terminar de grabar, o al volver después de un corte: cada AVI pasa a MP4 sin recodificar, se comprueba y solo entonces se quita el AVI. Sin Qt.
Si no hay sitio o algo falla, el AVI se queda: también se puede ver y montar."""
from __future__ import annotations

import json
import os
import shutil

import broadcast.mp4 as MP4
import broadcast.plato as P

SKIP = 0                                        # muestras que el codificador AAC pone delante (medido: tests/test_broadcast.py)


def note(cfg: str, folder: str) -> None:
    """Apunta la grabación: así se encuentra aunque el programa se cierre de golpe."""
    P._write(os.path.join(cfg, "broadcast", "grabaciones", os.path.basename(folder) + ".json"), {"folder": folder})


def info(folder: str) -> dict | None:
    d = P._read(os.path.join(folder, "grabacion.json"))
    return d if isinstance(d, dict) and isinstance(d.get("files"), list) else None


def recordings(cfg: str) -> list[dict]:
    """Las grabaciones que siguen en su sitio, la última primero: su ficha con `folder`."""
    d = os.path.join(cfg, "broadcast", "grabaciones")
    out = []
    for n in os.listdir(d) if os.path.isdir(d) else ():
        got = P._read(os.path.join(d, n))
        i = info(got["folder"]) if isinstance(got, dict) and got.get("folder") else None
        if i:
            out.append(dict(i, folder=got["folder"]))
    return sorted(out, key=lambda r: -float(r.get("when") or 0))


def pending(cfg: str) -> list[dict]:
    """Las que se quedaron a medias y ya no graba nadie."""
    import sistema
    return [r for r in recordings(cfg) if r.get("state") != "done" and not (r.get("state") == "recording" and sistema.alive(int(r.get("pid") or 0)))]


def changes(folder: str) -> list[dict]:
    out = []
    try:
        with open(os.path.join(folder, "cambios.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    break                                       # la última, a medias
    except OSError:
        pass
    return out


def finish(folder: str, progress=None) -> dict:
    """Devuelve la ficha acabada. `kept` = lo que se ha quedado en AVI y por qué."""
    d = info(folder)
    if d is None:
        raise ValueError("Esa carpeta no es una grabación.")
    rows = [f for f in d["files"] if f["file"].endswith(".avi")]
    total = sum(os.path.getsize(os.path.join(folder, f["file"])) for f in rows if os.path.exists(os.path.join(folder, f["file"]))) or 1
    did, kept, most = 0, {}, 0
    for f in rows:
        src = os.path.join(folder, f["file"])
        if not os.path.exists(src):
            f["gone"] = True
            continue
        size, out, part = os.path.getsize(src), src[:-4] + ".mp4", src[:-4] + ".part.mp4"
        try:
            if os.path.exists(part):
                os.remove(part)
            if shutil.disk_usage(folder).free < size + 2e8:
                raise OSError("no hay sitio en el disco")
            got = MP4.convert(src, part, lambda k: progress and progress((did + k * size) / total), SKIP)
            bad = MP4.check(part, got["last"])
            if bad:
                raise MP4.Broken(bad)
            os.replace(part, out)
            os.remove(src)
            f["file"], f["frames"] = os.path.basename(out), got["frames"]
            most = max(most, got["frames"])
        except (OSError, ValueError, IndexError, KeyError) as e:
            kept[f["file"]] = str(e)
            if os.path.exists(part):
                os.remove(part)
        did += size
        P._write(os.path.join(folder, "grabacion.json"), dict(d, state="finishing"))
    cut = d.get("state") == "recording"
    d.update(state="done", kept=kept, cut=bool(d.get("cut") or cut), frames=int(d.get("frames") or 0) or most)
    if cut and not d.get("why"):
        d["why"] = "La grabación se cortó de golpe. Se ha guardado hasta el último instante escrito."
    P._write(os.path.join(folder, "grabacion.json"), d)
    if progress:
        progress(1.0)
    return dict(d, folder=folder)

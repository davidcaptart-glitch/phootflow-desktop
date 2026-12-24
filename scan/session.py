"""Un escaneo de principio a fin sobre lo guardado (sin Qt): meter fotos, hacer el modelo, ponerle tamaño y sacarlo.

    n = add_photos(s, sid, rutas); make(s, sid, progress, cancelled); size(s, sid, {"what": "height", "mm": 95}); glb = model_file(s, sid)
"""
from __future__ import annotations

import contextlib
import os
import shutil

from scan import build as B
from scan import frames as FR
from scan import photo as PH
from scan.cameras import ScanError
from scan.package import Arrival
from scan.store import Store, _gone, desk_for

VIDEO = (".mp4", ".mov", ".m4v", ".mkv", ".webm")
RAW, GLB = "modelo.npz", "modelo.glb"
NO_SIZE = 100.0                              # mm de alto con los que se enseña mientras no hay medida
KINDS_SAY = {"object": "el objeto", "forearm": "el brazo", "face": "la cara"}


def add_photos(s: Store, sid: str, paths: list[str], progress=None, cancelled=None) -> dict:
    """Fotos del disco: se copian limpias, las de partida no se tocan. {"new", "bad": [(nombre, motivo)], "same"}"""
    good, bad = {}, []
    for i, p in enumerate(sorted(paths)):
        if cancelled and cancelled():
            raise B.Cancelled()
        if progress:
            progress(i / len(paths), "Copiando las fotos")
        try:
            with open(p, "rb") as f:
                good[f"fotos/{i + 1:04d}.jpg"] = PH.clean(f.read())[0]
        except OSError:
            bad.append((os.path.basename(p), "no se puede leer"))
        except PH.BadPhoto as e:
            bad.append((os.path.basename(p), str(e)))
    new = s.add(sid, good)
    return {"new": len(new), "bad": bad, "same": len(good) - len(new)}


def add_video(s: Store, sid: str, path: str, progress=None, cancelled=None) -> dict:
    """Las fotos que sirven de un vídeo, con sus avisos. El vídeo no se guarda."""
    desk = desk_for(sid + "-video")
    _gone(desk)
    try:
        try:
            r = FR.extract(path, desk, progress=(lambda x: progress(x, "Buscando las mejores imágenes del vídeo")) if progress else None, cancelled=cancelled)
        except FR.VideoError as e:
            raise ScanError(str(e)) from None
        except FR.Cancelled:
            raise B.Cancelled() from None
        got = add_photos(s, sid, [f.path for f in r.frames])
        return {**got, "notes": r.notes}
    finally:
        _gone(desk)


def add_arrival(s: Store, sid: str, a: Arrival) -> dict:
    if s.load(sid)["kind"] != a.info["kind"]:
        raise ScanError("Esas fotos son de otro tipo de escaneo.")
    new = s.add(sid, a.photos, a.info["photos"])
    return {"new": len(new), "bad": [(b["file"].split("/")[-1], b["why"]) for b in a.bad], "same": len(a.photos) - len(new)}


def ready(s: Store, sid: str) -> str:
    """Por qué no se puede hacer aún el modelo; vacío si se puede."""
    n = len(s.load(sid)["photos"])
    if n < B.FEW:
        return f"Hay {n} fotos. Hacen falta al menos {B.FEW}; mejor entre 40 y 60."
    from scan import colmap as CM
    return "" if CM.find() else CM.MISSING


def make(s: Store, sid: str, progress=None, cancelled=None, net=None, tool=None) -> dict:
    """Hace el modelo con las fotos que hay y le pone el tamaño que ya tuviera. Si falla o se cancela, el de antes sigue."""
    kw = {"net": net} if net else {}
    with s.bench(sid) as (photos, work):
        m = B.reconstruct(photos, work, None, tool=tool, progress=progress, cancelled=cancelled, **kw)
    s.put(sid, RAW, m.dump())
    d = s.change(sid, report=m.report, made=len(photos))
    return size(s, sid, d.get("measure"), d.get("check"), m)


def model(s: Store, sid: str) -> B.Model:
    return B.Model.load(s.get(sid, RAW))


def size(s: Store, sid: str, measure: dict | None, check: dict | None = None, m: B.Model | None = None) -> dict:
    """Pone (o quita) el tamaño y guarda el modelo. `check`: una segunda medida, que dice cuánto se equivoca y quita la tapa abombada."""
    m = m or model(s, sid)
    m.measure(measure)
    if m.unit is None:
        s.drop(sid, GLB)
        return s.change(sid, measure=None, check=None, size=None, error=None)
    off = None
    if check:
        off = m.check(check)
        if check.get("what") == "height":
            m.trim(float(check["mm"]))
    from render3d import scene_glb as SG
    d = s.load(sid)
    desk = desk_for(sid + "-glb")
    try:
        os.makedirs(desk, exist_ok=True)
        p = os.path.join(desk, "m.glb")
        SG.export(p, m.scene(d["name"]), d["name"])
        with open(p, "rb") as f:
            s.put(sid, GLB, f.read())
    finally:
        shutil.rmtree(desk, ignore_errors=True)
    r = dict(d.get("report") or {}, scaled=True)
    r.pop("trimmed_mm", None)
    if "trimmed_mm" in m.report:
        r["trimmed_mm"] = m.report["trimmed_mm"]
    return s.change(sid, measure=measure, check=check, size=[round(v, 2) for v in m.size_mm()], error=None if off is None else round(off, 4), report=r)


def view_scene(s: Store, sid: str) -> dict:
    """El modelo para enseñarlo; sin medida, con un alto cualquiera: quien lo enseña dice que no es su tamaño."""
    d, m = s.load(sid), model(s, sid)
    m.measure(d.get("measure") or {"what": "height", "mm": NO_SIZE})
    if d.get("measure") and (d.get("check") or {}).get("what") == "height":
        m.trim(float(d["check"]["mm"]))
    return m.scene(d["name"])


def points_measure(s: Store, sid: str, a, b, mm: float) -> dict:
    """La medida entre dos puntos marcados en `view_scene`, en el espacio propio del modelo: vale aunque luego se cambie el tamaño."""
    d, m = s.load(sid), model(s, sid)
    m.measure(d.get("measure") or {"what": "height", "mm": NO_SIZE})
    return {"points": [[float(v) / m.unit for v in p] for p in (a, b)], "mm": float(mm)}


def model_file(s: Store, sid: str) -> str:
    """La ruta del GLB de un objeto. Un escaneo privado no tiene archivo que abrir: va cifrado."""
    if s.private(sid):
        raise ScanError("Un escaneo privado no se abre en otros módulos como un archivo.")
    if not s.has(sid, GLB):
        raise ScanError("Falta una medida: sin ella el modelo no tiene tamaño real.")
    return s._path(sid, GLB)


@contextlib.contextmanager
def lent(s: Store, sid: str):
    """El GLB en claro un momento, para quien solo sabe leer un archivo. Desaparece al salir."""
    desk = desk_for(sid + "-prestado")
    try:
        os.makedirs(desk, exist_ok=True)
        p = os.path.join(desk, "modelo.glb")
        with open(p, "wb") as f:
            f.write(s.get(sid, GLB))
        yield p
    finally:
        _gone(desk)


def _1(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def say(d: dict) -> list[str]:
    """Lo que hay que contar de un modelo, en frases."""
    r = d.get("report") or {}
    out = [f"Hecho con {r.get('used', 0)} de {r.get('photos', 0)} fotos."] if r else []
    if d.get("error") is not None:
        e = abs(d["error"]) * 100
        out.append(f"La segunda medida {'cuadra' if e <= 2 else 'no cuadra'}: se equivoca un {_1(e)} %." + ("" if e <= 2 else " Revisa las dos medidas o añade las fotos que faltan."))
    if r.get("trimmed_mm"):
        out.append(f"La parte de arriba salía abombada: se han quitado {_1(r['trimmed_mm'])} mm para que el alto sea el que has medido.")
    return out + list(r.get("notes") or [])

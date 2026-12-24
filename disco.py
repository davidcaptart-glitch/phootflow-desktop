"""¿Cabe? Lo que hace falta y lo que queda en el disco, antes de empezar algo grande (sin Qt).

    require(carpeta, bytes, "la copia de la tarjeta")      # lanza `NoCabe` con la frase para enseñar
    short(events_needs(fotos, ajustes, salida, origen))    # [] = cabe; si no, `text(...)` lo dice

Varias cosas que van al mismo disco se suman. Lo de EVENTS es a ojo (depende de cada foto): por eso se avisa y se pregunta, no se impide.
"""
from __future__ import annotations

import os
import shutil
from textos import coma

MB = 1 << 20
SPARE = 1024 * MB                      # lo que hay que dejar libre: con el disco a cero, Windows y los demás programas fallan
ANALYSIS = MB * 0.6                    # miniatura, vista y datos de una foto
SMALL = {"1080": 0.5 * MB, "2048": 1.4 * MB}


class NoCabe(OSError):
    """No hay sitio. Su texto se enseña tal cual."""


def _there(path: str) -> str:
    """La carpeta que existe más cerca de `path`, en su mismo disco."""
    p = os.path.abspath(path)
    while not os.path.isdir(p):
        up = os.path.dirname(p)
        if up == p:
            return ""
        p = up
    return p


def free(path: str) -> int | None:
    """Bytes libres donde está (o estará) `path`; None si no se puede saber."""
    p = _there(path)
    try:
        return shutil.disk_usage(p).free if p else None
    except OSError:
        return None


def gb(n: float) -> str:
    return f"{coma(n / 1e9):.1f} GB" if n >= 5e7 else f"{max(1, round(n / 1e6))} MB"


def short(needs, spare: int = SPARE) -> list[dict]:
    """`needs` = [(carpeta, bytes, qué es)]. Los discos donde no cabe: [{"disk", "need", "free", "what"}]."""
    disks: dict = {}
    for path, n, what in needs:
        p = _there(path)
        if not p or n <= 0:
            continue
        try:
            d = disks.setdefault(os.stat(p).st_dev, {"disk": os.path.splitdrive(p)[0] or p, "need": 0, "free": shutil.disk_usage(p).free, "what": []})
        except OSError:
            continue
        d["need"] += int(n)
        d["what"].append((what, int(n)))
    return [d for d in disks.values() if d["need"] + spare > d["free"]]


def text(gaps: list[dict]) -> str:
    out = []
    for d in gaps:
        parts = ", ".join(f"{w} {gb(n)}" for w, n in d["what"])
        out.append(f"En el disco {d['disk']} hacen falta unos {gb(d['need'])} ({parts}) y quedan {gb(d['free'])} libres.")
    return "\n".join(out)


def require(path: str, n: float, what: str, spare: int = 100 * MB) -> None:
    gaps = short([(path, n, what)], spare)
    if gaps:
        raise NoCabe(f"No cabe {what}: hacen falta unos {gb(n)} y en el disco {gaps[0]['disk']} quedan {gb(gaps[0]['free'])} libres. "
                     "Libera espacio o elige otro disco.")


# ------------------------------------------------------------------ EVENTS
def _size(p: str) -> int:
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def _full_jpg(photos, out: str) -> float | None:
    """Lo que ocupa de media un JPG a tamaño completo de esta sesión, si ya hay unos cuantos."""
    import engine as E
    folder = os.path.join(out, E.DELIVERY_DIR, E.COLOR_DIR)
    got = [s for p in photos[:400] if (s := _size(os.path.join(folder, p.name + ".jpg")))]
    return sum(got) / len(got) if len(got) >= 5 else None


def _carried(old: str, keep) -> int:
    import zipfile
    names = {os.path.basename(p) for ph in keep for p in [ph.path] + ph.extras if os.path.exists(p)}
    try:
        with zipfile.ZipFile(old) as z:
            return sum(i.compress_size for i in z.infolist() if i.filename not in names)
    except (OSError, zipfile.BadZipFile):
        return 0


def events_needs(photos, st, out: str, src: str, cloud: dict | None = None, all_kept: bool = False) -> list:
    """Lo que escribirá una exportación: las fotos, «Originales.zip» y la copia a la carpeta sincronizada. `all_kept`: aún sin analizar, se
    cuentan todas."""
    import engine as E
    keep = [p for p in photos if all_kept or p.keep]
    done = E.exported_names(out) if st.resume else set()
    todo = [p for p in keep if os.path.basename(p.path) not in done]
    mean = _full_jpg(keep, out) if "max" in st.sizes else None
    jpg = 0.0
    formats = 1 + bool(st.export_original_ratio) + len(st.ratios)
    for p in todo:
        full = mean or _size(p.path) * (0.6 if os.path.splitext(p.path)[1].lower() in E.RAW_EXT else 1.2)
        one = sum(full if s == "max" else min(full, SMALL.get(s, 1.4 * MB)) for s in st.sizes or ["max"])
        jpg += one * (formats + bool(st.bw))
    needs = [(out, jpg, "las fotos")]
    pack = 0
    if st.archive_originals and keep:                    # el nuevo se escribe entero antes de quitar el anterior
        pack = sum(_size(f) for f in dict.fromkeys(f for p in keep for f in E.original_files(p)))
        old = E._existing_zip(out, src)
        if old:                                          # los que ya no están en la carpeta pasan del ZIP anterior al nuevo
            pack += _carried(old, keep)
        needs.append((os.path.dirname(E.originals_zip(out, src)), pack, E.ZIP_NAME))
    if cloud and cloud.get("kind") == 2:
        needs.append((cloud["folder"], jpg + (pack if cloud.get("originals") else 0), "la copia a la carpeta sincronizada"))
    return needs

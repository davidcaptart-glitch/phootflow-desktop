"""Copia de los originales (D-428/D-429, pieza 3; sin Qt). Sobre la cola de siempre.

    ORIG.estimate([carpetas])                 # antes de encender: cuántos y cuántos GB (`.text()`)
    ORIG.set_cloud(cfg, True, "drive")        # a la nube: APAGADO de fábrica; solo la persona lo enciende
    ORIG.upload(cfg_dir, [carpetas])          # pone en la cola los que faltan (el trabajo, o None)

Originales = RAW, las fotos de partida (no lo editado ni lo entregado) y `Originales.zip` de cada sesión. Nunca se
mueven, ni se tocan, ni se liberan: solo se leen para copiarlos. Con la nube apagada, ningún camino automático los
sube (`Storage.sync_folder`, `hooks.after_files`); a un disco externo van con sus carpetas (`storage.external`), que
para eso es la copia en casa.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from storage import sync as SY

ROOT = "Originales"                    # en la nube: PhootFlow/Originales/<sesión>/…
GB = 1 << 30


def enabled(cfg: dict) -> bool:
    """¿La persona encendió los originales a la nube? De fábrica, no."""
    return (cfg.get("originals") or {}).get("cloud") is True


def account(cfg: dict) -> str | None:
    """La cuenta de los originales: la elegida al encenderlos, o la de la regla de las fotos."""
    o = cfg.get("originals") or {}
    if o.get("account"):
        return o["account"]
    from storage import config as SC
    return SC.resolve(cfg, "photos.raw").get("account")


def set_cloud(cfg: dict, on: bool, account_id: str | None = None) -> dict:
    o = cfg.setdefault("originals", {})
    o["cloud"] = bool(on)
    if account_id:
        o["account"] = account_id
    return o


@dataclass
class Estimate:
    count: int = 0
    bytes: int = 0
    zips: int = 0
    folders: dict = field(default_factory=dict)      # carpeta → (n, bytes)
    cancelled: bool = False

    @property
    def gb(self) -> float:
        return self.bytes / GB

    def text(self) -> str:
        if not self.count:
            return "No hay originales en esas carpetas"
        from textos import coma
        n = f"{self.count} archivo" + ("" if self.count == 1 else "s")
        size = f"{coma(round(self.gb, 1))} GB" if self.bytes >= GB / 10 else f"{max(1, round(self.bytes / (1 << 20)))} MB"
        z = f", con {self.zips} ZIP de originales" if self.zips else ""
        return f"{n} · {size}{z}"


def walk(folder: str):
    """Los originales de `folder`: lo que sale de la cámara y los ZIP de originales; nunca lo descartado, lo oculto,
    lo editado ni lo entregado."""
    for d, dirs, files in os.walk(folder):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x.lower() not in SY.SKIP_DIRS
                   and x.lower() != "editadas"]
        for n in files:
            p = os.path.join(d, n)
            if SY.is_original(p) and SY.blocked_reason(p) is None:
                yield p


def estimate(folders, cancel=lambda: False) -> Estimate:
    """Lo que ocuparían los originales de esas carpetas. Solo stat: barato y sin abrir nada."""
    e = Estimate()
    for f in folders or ():
        n = b = 0
        for p in walk(f):
            if cancel():
                e.cancelled = True
                return e
            try:
                s = os.path.getsize(p)
            except OSError:
                continue
            n += 1
            b += s
            if SY.guess_category(p) == "backups":
                e.zips += 1
        e.folders[f] = (n, b)
        e.count += n
        e.bytes += b
    return e


class Off(RuntimeError):
    """Los originales a la nube están apagados."""


def upload(cfg_dir: str, folders, storage=None, cancel=lambda: False) -> str | None:
    """Pone en la cola los originales de esas carpetas que aún no están en la nube. Solo con la nube encendida para
    los originales (`Off` si no). El trabajo, o None si no falta nada."""
    from storage import config as SC
    from storage import status as ST
    from storage.providers import base as PB
    st = storage or ST.Storage.for_cfg(cfg_dir)
    cfg = st.config()
    if not enabled(cfg):
        raise Off("Los originales a la nube están apagados")
    acc = account(cfg)
    if not acc:
        raise Off("No hay una cuenta para los originales")
    items = []
    for f in folders or ():
        name = os.path.basename(os.path.normpath(f))
        paths = list(walk(f))
        if cancel():
            return None
        res = st.status_many(paths=paths, project=name)
        pend = st.queue.pending_paths(paths)
        for p in paths:
            fs = res.get(p)
            if fs is None or SY.RG.norm_path(p) in pend or fs.state in ("both", "upload"):
                continue
            if any(c.account == acc and c.same for c in fs.cloud):
                continue
            rel = os.path.relpath(p, f).replace("\\", "/")
            items.append({"file_id": fs.file_ref, "version_id": None, "local_path": p, "size": fs.size,
                          "remote_path": PB.join(SC.resolve(cfg, "photos.raw")["root"] or "PhootFlow", ROOT, name,
                                                 rel),
                          "priority": SY.priority_for(SY.guess_category(p))})
    if not items:
        return None
    jid = st.queue.enqueue("upload", items, acc)
    st.queue.start()
    return jid

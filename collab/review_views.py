"""La vista de cada ronda de una revisión (D-256, Colab2), sin Qt.

Al pedir o reenviar una revisión (`Reviews.submit`, y `Reviews.refresh` cuando un archivo cambia) se guarda la vista
reducida de lo que se enseñó, la de `protection.renditions` con el perfil de siempre (`profiles.DEFAULT`), ligada a la
huella de esa versión (`review_view`: revisión, clave, versión, ruta). Así el visor compara la ronda anterior con la
actual aunque el archivo ya haya cambiado. Lo de antes de este cambio no tiene vista: el visor dice que no está.

Mientras la revisión esté abierta (ni final, ni archivada, ni rechazada) sus vistas están **protegidas de la limpieza**:
`prune(cfg, max_bytes)` = `renditions.prune` sin tocar `pinned(cfg)`. Nunca lanza: sin poder hacer la vista (no es una
imagen, falta el archivo) no se guarda nada y la revisión sigue igual."""
from __future__ import annotations

import os
import time

_DDL = """
create table if not exists review_view (
    review_id text not null, key text not null, version text not null, path text not null, at real not null,
    primary key (review_id, key, version));
"""
CLOSED = ("final", "archived", "rejected")


def _cfg_of(rv) -> str:
    """La carpeta de datos a partir de `<cfg>/colaboracion/colab.db`."""
    return os.path.dirname(os.path.dirname(os.path.abspath(rv.st.path)))


def _ensure(rv) -> None:
    with rv.st._lock:
        rv.st._db.executescript(_DDL)


def snapshot(rv, rid: str, keys=None) -> int:
    """Guarda la vista de la versión actual de los elementos (`keys` o todos). Devuelve cuántas guardó."""
    try:
        from protection import profiles as PP
        from protection import renditions as RN
        _ensure(rv)
        cfg = _cfg_of(rv)
        prof = PP.get(PP.DEFAULT, cfg)
        cache = RN.default_dir(cfg)
        title = (rv.get(rid) or {}).get("title") or ""
        n = 0
        for it in rv.items(rid, with_state=False):
            if keys is not None and it["key"] not in keys:
                continue
            if not it["path"] or not it["version"] or not os.path.isfile(it["path"]):
                continue
            try:
                out = RN.render(it["path"], prof, cache, version_id=it["version"], fields={"project": title})
            except Exception:  # noqa: BLE001 - no es una imagen: sin vista
                continue
            with rv.st.tx() as db:
                db.execute("insert or replace into review_view values (?,?,?,?,?)",
                           (rid, it["key"], it["version"], out["path"], time.time()))
            n += 1
        return n
    except Exception:  # noqa: BLE001 - la revisión sigue aunque no haya vista
        return 0


def view_of(rv, rid: str, key: str, version: str) -> str:
    """La ruta de la vista de esa versión, o "" si no se guardó (o ya no existe)."""
    _ensure(rv)
    r = rv.st.q("select path from review_view where review_id = ? and key = ? and version = ?", (rid, key, version))
    p = r[0]["path"] if r else ""
    return p if p and os.path.isfile(p) else ""


def pinned(cfg_dir: str) -> set[str]:
    """Las vistas de las revisiones abiertas: la limpieza no las toca."""
    from collab import review as RV
    if not os.path.isfile(os.path.join(cfg_dir, "colaboracion", "colab.db")):
        return set()
    rv = RV.Reviews.for_cfg(cfg_dir)
    try:
        _ensure(rv)
        rows = rv.st.q("select review_id, path from review_view")
        states = {}
        out = set()
        for r in rows:
            if r["review_id"] not in states:
                try:
                    states[r["review_id"]] = rv.state(r["review_id"])
                except Exception:  # noqa: BLE001 - revisión borrada
                    states[r["review_id"]] = "archived"
            if states[r["review_id"]] not in CLOSED:
                out.add(os.path.normcase(os.path.abspath(r["path"])))
        return out
    finally:
        rv.close()


def prune(cfg_dir: str, max_bytes: int, keep_newer_than: float = 3600.0) -> int:
    """Limpia la caché de vistas protegidas sin tocar las de las revisiones abiertas."""
    from protection import renditions as RN
    return RN.prune(RN.default_dir(cfg_dir), max_bytes, keep_newer_than, keep=pinned(cfg_dir))

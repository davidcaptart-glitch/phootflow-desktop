"""Resolver un conflicto entre la copia de este equipo y la de la nube (sin Qt; STORAGE S4, lámina LibraryNube · 3).

Un conflicto lo deja la cola (`storage.sync`) cuando no puede seguir sin pisar algo: al subir, la nube tenía otra
cosa (lo nuestro se subió al lado como «… (conflicto, <equipo>, <fecha>)»); al bajar, aquí había otro archivo (lo
de la nube se bajó al lado como «… (de la nube)»). Hasta decidir están las dos y nada se libera.

    import storage.conflicts as CF
    info = CF.info(queue, file_id)          # → Conflict (las dos versiones, tamaños, fechas) o None
    CF.resolve(queue, file_id, CF.BOTH)     # «Quedarme con las dos» (lo de partida en la pantalla)
    CF.resolve(queue, file_id, CF.LOCAL)    # vale la de este equipo: la de la nube pasa a «Versiones anteriores»
    CF.resolve(queue, file_id, CF.CLOUD)    # vale la de la nube: la de este equipo se guarda antes como anterior
    CF.cloud_copy(queue, file_id)           # la de la nube en este equipo para verla («Abrir las dos»)

Reglas: nunca se elige por la fecha ni se mezclan; la que no vale siempre queda recuperable en «Versiones
anteriores» (aquí y en la nube, en la misma carpeta); antes de tocar nada se comprueba que las dos siguen siendo
las del conflicto (si cambiaron, `ConflictChanged` y no se toca nada); nada se pisa. Hace red: llámalo en un hilo.
"""
from __future__ import annotations

import json
import os
import posixpath
import shutil
import time
from dataclasses import dataclass

from storage import registry as RG
from storage import sync as SY
from storage.providers import base as PB

BOTH, LOCAL, CLOUD = "both", "local", "cloud"
CHOICES = (BOTH, LOCAL, CLOUD)
FROM_CLOUD = "de la nube"
VIEW_DIR = os.path.join("almacenamiento", "conflictos")


class ConflictChanged(PB.ProviderError):
    """Una de las dos versiones ha cambiado desde el conflicto: hay que volver a mirarlo."""


@dataclass
class Version:
    where: str                 # "local" | "cloud"
    path: str                  # ruta en este equipo o en la nube
    size: int = -1
    mtime: float | None = None
    md5: str | None = None


@dataclass
class Conflict:
    file_id: str
    task_id: int
    kind: str                  # "upload" (la nube cambió) | "download" (aquí había otro)
    account: str
    remote_path: str           # el nombre en disputa, en la nube
    local_path: str            # el nombre en disputa, aquí
    local: Version             # la de este equipo
    cloud: Version             # la de la nube
    side: str                  # la copia apartada: en la nube (upload) o aquí (download)

    @property
    def side_name(self) -> str:
        return posixpath.basename(self.side) if self.kind == "upload" else os.path.basename(self.side)


def _task(q: SY.SyncQueue, file_id: str):
    rows = q._q("select * from task where file_id = ? and state = 'conflict' order by id desc limit 1", (file_id,))
    return rows[0] if rows else None


def _result(t) -> dict:
    try:
        return json.loads(t["result"] or "{}")
    except ValueError:
        return {}


def info(q: SY.SyncQueue, file_id: str) -> Conflict | None:
    """Las dos versiones de un conflicto. Hace red (pregunta a la nube el tamaño y la fecha)."""
    if str(file_id).startswith("mirror:"):              # modo Nube: el conflicto es del espejo
        from storage import mirror_status as MS
        return MS.info(q.cfg_dir, file_id)
    t = _task(q, file_id)
    if t is None:
        return None
    r = _result(t)
    side = r.get("side") or ""
    prov = q.provider(t["account"])
    rp, lp = t["remote_path"], t["local_path"]
    if t["kind"] == "upload":
        lpath = lp
        e = prov.stat(rp)
        cloud = Version("cloud", rp, e.size if e else -1, e.mtime if e else None, r.get("theirs"))
    else:
        lpath = lp if os.path.isfile(lp) else SY._true_case_dst(lp, rp)
        e = prov.stat(rp)
        cloud = Version("cloud", rp, e.size if e else -1, e.mtime if e else None, r.get("theirs"))
    try:
        st = os.stat(lpath)
        local = Version("local", lpath, int(st.st_size), st.st_mtime, r.get("ours"))
    except OSError:
        local = Version("local", lpath, -1, None, r.get("ours"))
    return Conflict(file_id, t["id"], t["kind"], t["account"], rp, lpath, local, cloud, side)


# ------------------------------------------------------------------ apartar sin pisar
def _unique_local(path: str) -> str:
    stem, ext = os.path.splitext(path)
    out, n = path, 2
    while os.path.exists(out):
        out, n = f"{stem} {n}{ext}", n + 1
    return out


def _unique_remote(prov, rp: str) -> str:
    stem, ext = posixpath.splitext(rp)
    out, n = rp, 2
    while prov.stat(out) is not None:
        out, n = f"{stem} {n}{ext}", n + 1
    return out


def _local_previous(path: str, when: float) -> str:
    d, n = os.path.split(path)
    stem, ext = os.path.splitext(n)
    dst = _unique_local(os.path.join(d, SY.VERSIONS_DIR, f"{stem} {SY._stamp(when)}{ext}"))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.rename(path, dst)                             # misma carpeta: rename no copia; no pisa (ya no existe)
    return dst


def _remote_previous(prov, rp: str, when: float) -> str:
    d, n = posixpath.split(rp)
    stem, ext = posixpath.splitext(n)
    dst = _unique_remote(prov, PB.join(d, SY.VERSIONS_DIR, f"{stem} {SY._stamp(when)}{ext}") if d
                         else PB.join(SY.VERSIONS_DIR, f"{stem} {SY._stamp(when)}{ext}"))
    prov.move(rp, dst)
    return dst


def _from_cloud_name(path: str, local: bool) -> str:
    mod = os.path if local else posixpath
    d, n = mod.split(path)
    stem, ext = mod.splitext(n)
    name = f"{stem} ({FROM_CLOUD}){ext}"
    return mod.join(d, name) if d else name


def _download(q: SY.SyncQueue, prov, rp: str, dst: str, md5: str | None) -> None:
    if os.path.exists(dst):
        raise PB.Conflict(dst)
    part = dst + ".part"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    prov.read_to(rp, part)
    if md5 and SY.md5_of(part) != md5:
        os.remove(part)                              # lo recién bajado y roto, nunca otra cosa
        raise PB.ProviderError("Lo bajado no coincide con la nube")
    if os.path.exists(dst):
        os.remove(part)
        raise PB.Conflict(dst)
    os.replace(part, dst)


def _check(q: SY.SyncQueue, c: Conflict, prov) -> tuple[str, str]:
    """Que las dos sigan siendo las del conflicto. Devuelve (md5 de aquí, md5 de la nube)."""
    if not os.path.isfile(c.local_path):
        raise ConflictChanged("La versión de este equipo ya no está donde estaba: vuelve a mirarlo")
    if prov.stat(c.remote_path) is None:
        raise ConflictChanged("La versión de la nube ya no está donde estaba: vuelve a mirarlo")
    ours, theirs = SY.md5_of(c.local_path), prov.md5(c.remote_path)
    if (c.local.md5 and ours != c.local.md5) or (c.cloud.md5 and theirs and theirs != c.cloud.md5):
        raise ConflictChanged("Una de las dos ha cambiado desde el conflicto: vuelve a mirarlo antes de decidir")
    if c.kind == "upload" and c.side and prov.stat(c.side) is None:
        raise ConflictChanged(f"Ya no está en la nube «{c.side}»: vuelve a mirarlo")
    return ours, theirs


def _ours_to_remote(q, prov, c: Conflict, acc: str, rp: str, ours: str):
    """Pone la de este equipo en el nombre `rp` de la nube (que ya está libre)."""
    if c.kind == "upload" and c.side and prov.stat(c.side) is not None and prov.md5(c.side) == ours:
        e = prov.move(c.side, rp)
        q._x("delete from remote where account = ? and remote_path = ?", (acc, PB.clean_path(c.side)))
        q.reg.remove_location(q._kind_of(acc), acc, c.side)
    else:
        e = prov.write_from(c.local_path, rp, overwrite=False)
    return e


def resolve(q: SY.SyncQueue, file_id: str, choice: str) -> dict:
    """Decide un conflicto. Devuelve qué quedó dónde: {"kept", "previous" [rutas], "both" [rutas]}."""
    if choice not in CHOICES:
        raise ValueError(f"Opción desconocida: {choice}")
    if str(file_id).startswith("mirror:"):
        from storage import mirror_status as MS
        return MS.resolve(q.cfg_dir, file_id, choice)
    c = info(q, file_id)
    if c is None:
        raise PB.NotFound("Ese archivo ya no tiene ningún conflicto")
    if q._q("select 1 from task where file_id = ? and state in ('queued', 'running') limit 1", (file_id,)):
        raise ConflictChanged("Hay un trabajo en marcha con este archivo: espera a que acabe")
    acc, rp = c.account, c.remote_path
    prov = q.provider(acc)
    ours, theirs = _check(q, c, prov)
    now = q._clock()
    out: dict = {"choice": choice, "previous": [], "both": []}
    t = {"file_id": file_id}
    ver = (q.reg.by_path(c.local_path) or {}).get("current_version")
    if choice == LOCAL:
        out["previous"].append(_remote_previous(prov, rp, c.cloud.mtime or now))
        e = _ours_to_remote(q, prov, c, acc, rp, ours)
        q._record_cloud(t, acc, rp, e, ours, ver)
        if c.kind == "download" and c.side and os.path.isfile(c.side):
            out["previous"].append(_local_previous(c.side, now))
        out["kept"] = c.local_path
    elif choice == CLOUD:
        out["previous"].append(_local_previous(c.local_path, c.local.mtime or now))
        if c.kind == "download" and c.side and os.path.isfile(c.side) and SY.md5_of(c.side) == theirs:
            os.rename(c.side, c.local_path)          # el nombre ya está libre
        else:
            _download(q, prov, rp, c.local_path, theirs)
        if c.kind == "upload" and c.side and prov.stat(c.side) is not None:
            out["previous"].append(_remote_previous(prov, c.side, now))
            q._x("delete from remote where account = ? and remote_path = ?", (acc, PB.clean_path(c.side)))
            q.reg.remove_location(q._kind_of(acc), acc, c.side)
        q._local_copy(file_id, c.local_path)
        nver = (q.reg.by_path(c.local_path) or {}).get("current_version") or RG.content_hash(c.local_path)
        q._record_cloud(t, acc, rp, prov.stat(rp), theirs, nver)
        out["kept"] = c.local_path
    else:                                            # las dos: la de la nube pasa a llamarse «… (de la nube)»
        rp_t = _unique_remote(prov, _from_cloud_name(rp, local=False))
        prov.move(rp, rp_t)
        e = _ours_to_remote(q, prov, c, acc, rp, ours)
        q._record_cloud(t, acc, rp, e, ours, ver)
        if c.kind == "download" and c.side and os.path.isfile(c.side):
            lp_t = c.side
        else:
            lp_t = _unique_local(_from_cloud_name(c.local_path, local=True))
            _download(q, prov, rp_t, lp_t, theirs)
        other = q.reg.register(lp_t, category=(q.reg.get(file_id) or {}).get("category") or "",
                               role="working")
        q._record_cloud({"file_id": other["id"]}, acc, rp_t, prov.stat(rp_t), theirs, other["current_version"])
        out["both"] = [c.local_path, lp_t]
        out["kept"] = c.local_path
    q._x("update task set state = 'resolved', result = ?, updated = ? where id = ?",
         (json.dumps(out, ensure_ascii=False), now, c.task_id))
    q._x("update task set state = 'resolved' where file_id = ? and state = 'conflict'", (file_id,))
    q._changed(file_id)
    return out


def cloud_copy(q: SY.SyncQueue, file_id: str, cfg_dir: str | None = None) -> str | None:
    """La versión de la nube en este equipo, para verla junto a la otra. Si ya se bajó al lado (conflicto al
    bajar), esa; si no, una copia para mirar en `almacenamiento/conflictos/<archivo>/` (no cuenta como del
    archivo y se borra al decidir). Hace red."""
    if str(file_id).startswith("mirror:"):
        from storage import mirror_status as MS
        return MS.cloud_copy(q.cfg_dir, file_id)
    c = info(q, file_id)
    if c is None:
        return None
    if c.kind == "download" and c.side and os.path.isfile(c.side):
        return c.side
    d = os.path.join(cfg_dir or q.cfg_dir, VIEW_DIR, file_id)
    dst = os.path.join(d, posixpath.basename(c.remote_path))
    prov = q.provider(c.account)
    if os.path.isfile(dst) and (not c.cloud.md5 or SY.md5_of(dst) == c.cloud.md5):
        return dst
    shutil.rmtree(d, ignore_errors=True)
    _download(q, prov, c.remote_path, dst, c.cloud.md5)
    return dst


def forget_views(cfg_dir: str, file_id: str) -> None:
    shutil.rmtree(os.path.join(cfg_dir, VIEW_DIR, file_id), ignore_errors=True)


def describe(c: Conflict, machine: str = "") -> dict:
    """Los textos de la lámina para cada versión (sin Qt)."""
    return {"local": "Guardada en este PC." + (f" En la nube está al lado, con el nombre «{c.side_name}»."
                                                 if c.kind == "upload" and c.side else ""),
            "cloud": "Llegó desde otro equipo. Drive no siempre dice quién la guardó." if c.kind == "upload"
            else f"Es la que hay en la nube. Aquí se bajó al lado, como «{c.side_name}»."}


def when_text(t: float | None, now: float | None = None) -> str:
    """«hoy, 11:42», «ayer, 21:12» o «14/09, 21:12»."""
    if not t:
        return ""
    now = now or time.time()
    lt, ln = time.localtime(t), time.localtime(now)
    hm = time.strftime("%H:%M", lt)
    if lt[:3] == ln[:3]:
        return f"hoy, {hm}"
    if time.localtime(now - 86400)[:3] == lt[:3]:
        return f"ayer, {hm}"
    return time.strftime("%d/%m", lt) + f", {hm}"

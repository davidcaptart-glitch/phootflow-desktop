"""Estado de las copias de seguridad y recuperar desde ellas (D-428/D-429, pieza 4; sin Qt). Para la ventana: qué
está copiado, dónde, cuándo y qué falta; y traer una copia a una carpeta limpia comprobando cada archivo, que es lo
que hace que una copia valga.

    BS.state(cfg_dir)                                  # {"accounts": [...], "pending": n, "failed": [...], …}
    BS.versions_size(provider, "Boda")                 # lo que ocupa «Versiones anteriores» (solo medir, nunca borrar)
    BS.restore(provider, "graphics", "D:/Recuperado")  # → Restored(copied, same, failed, …)

Nada de aquí borra ni pisa: `restore` solo escribe en una carpeta nueva o vacía, y lo que ya hay al lado se queda.
Lo que quedó sin subir al cerrar sigue en la cola (`cola.db`) y `hooks.start` lo retoma al abrir; aquí se cuenta.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field

from storage import private as PV
from storage import sync as SY


def _queue_rows(cfg_dir: str) -> list[sqlite3.Row]:
    path = os.path.join(cfg_dir, SY.FILE)
    if not os.path.exists(path):
        return []                                         # sin cola no se crea nada
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        return db.execute("select account, kind, state, local_path, remote_path, size, error, updated from task "
                          "order by updated").fetchall()
    finally:
        db.close()


def state(cfg_dir: str, roots=None) -> dict:
    """Lo que la ventana enseña de las copias. Solo lee (la configuración, la cola y si hay disco enchufado).

    accounts: [{id, label, provider, kind cloud|disk, present (los discos), done, pending, failed, bytes_done,
                last (fecha de la última copia hecha o None)}]
    pending: lo que falta por copiar (también lo que quedó al cerrar), failed: [{file, error, account}],
    originals: {cloud: encendidos o no, account}, projects: ¿la copia de proyectos está encendida?"""
    from storage import config as SC
    from storage import external as EX
    from storage import originals as ORIG
    import storage.hooks as SH
    cfg = SC.load(cfg_dir)
    rows = _queue_rows(cfg_dir)
    plugged = EX.present(cfg, roots) if EX.disks(cfg) else {}
    accounts = []
    for a in cfg.get("accounts", []):
        mine = [r for r in rows if r["account"] == a["id"] and r["kind"] == "upload"]
        done = [r for r in mine if r["state"] == "done"]
        accounts.append({
            "id": a["id"], "label": a.get("label") or a["id"], "provider": a.get("provider"),
            "kind": "disk" if a.get("provider") == EX.KIND else "cloud",
            "present": (a["id"] in plugged) if a.get("provider") == EX.KIND else None,
            "folders": list(a.get("folders") or []),
            "done": len(done), "bytes_done": sum(max(0, r["size"]) for r in done),
            "pending": sum(1 for r in mine if r["state"] in SY.OPEN),
            "failed": sum(1 for r in mine if r["state"] == "failed"),
            "conflicts": sum(1 for r in mine if r["state"] == "conflict"),
            "last": max((r["updated"] for r in done), default=None)})
    failed = [{"file": r["local_path"], "error": r["error"], "account": r["account"]}
              for r in rows if r["state"] == "failed"]
    projects_on = any(SH.backs_up(SC.resolve(cfg, c)) for c in SH.PROJECT_CATEGORIES)
    from storage import home as HM
    from storage import setup as SU
    to_disk = any(d.get("spaces", True) for d in EX.disks(cfg))
    cloud = SU.personal_cloud(cfg) and projects_on
    personal, faces = [], 0
    for r in SH.PERSONAL:
        d = HM.work_dir(cfg_dir, f"{r}/proyectos")
        if not os.path.isdir(d):
            continue
        faces += sum(1 for root, _ds, fs in os.walk(d) for f in fs if PV.is_face_data(os.path.join(root, f)))
        personal.append({"what": NAMES.get(r, r.upper()), "space": r, "disk": to_disk, "cloud": cloud,
                         "where": "En tu nube, en la carpeta privada (nunca se comparte)" if cloud else
                         "Solo en este equipo",
                         "why": "Con sus consentimientos firmados; los datos de caras se quedan aquí" if cloud else
                         ("Lo has dejado así en Ajustes: guarda datos de otras personas" if not SU.personal_cloud(cfg)
                          else "Aún no hay copia en la nube elegida")})
    return {"accounts": accounts, "pending": sum(a["pending"] for a in accounts), "failed": failed,
            "local_only": [p for p in personal if not p["cloud"]], "personal": personal,
            "faces_kept": faces, "scans": scans_here(cfg_dir),
            "originals": {"cloud": ORIG.enabled(cfg), "account": ORIG.account(cfg) if ORIG.enabled(cfg) else None},
            "projects": projects_on, "checked": time.time()}


NAMES = {"celebration": "CELEBRATION", "sports": "SPORTS", "portrait": "PORTRAIT"}


def _walk_remote(provider, prefix: str):
    """Los archivos de la copia bajo `prefix` (rutas de la copia), de arriba abajo."""
    stack = [prefix]
    while stack:
        p = stack.pop()
        try:
            entries = provider.list(p)
        except Exception:  # noqa: BLE001 - una carpeta que ya no está
            continue
        for e in entries:
            if e.is_dir:
                stack.append(e.path)
            else:
                yield e


# ------------------------------------------------------------------ los escaneos de personas (D-305, D-533)
def scans_here(cfg_dir: str) -> dict:
    """{"scans", "projects"} de TATTOO con el escaneo de una persona. El proyecto se copia; el escaneo no."""
    n, projects = 0, 0
    d = os.path.join(cfg_dir, "tattoo", "proyectos")
    for pid in os.listdir(d) if os.path.isdir(d) else ():
        p = os.path.join(d, pid, "privado")
        k = sum(x.endswith(".sellado") for x in os.listdir(p)) if os.path.isdir(p) else 0
        n, projects = n + k, projects + bool(k)
    return {"scans": n, "projects": projects}


def scans_sent(cfg_dir: str, provider=None) -> dict[str, list[str]]:
    """{cuenta: [rutas]} de lo que subiera una versión anterior de PhootFlow (hasta el 29/12/2026 la copia de todo el trabajo los llevaba,
    cifrados). Solo mira nombres, no baja nada. Si una carpeta no se puede leer, lanza: nunca dice «no hay» sin haber mirado."""
    from storage import config as SC
    from storage import external as EX
    from storage import mirror as MR
    cfg = SC.load(cfg_dir)
    out = {}
    for a in cfg.get("accounts", []):
        if a.get("provider") == EX.KIND:
            continue
        prov = provider or SC.provider_for(cfg, a["id"])
        tops = {MR.root_of(cfg), MR.ROOT}
        todo = {x.remote for x in MR.areas(cfg_dir, cfg) if x.key in ("tattoo", "work:tattoo")}
        todo |= {f"{t}/{s}" for t in tops for s in ("tattoo", f"{MR.WORK}/tattoo", MR.TRASH)}
        seen, got = set(), []
        todo = [p for p in sorted(todo) if prov.stat(p) is not None]
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            for e in prov.list(p):
                if e.is_dir:
                    todo.append(e.path)
                elif PV.is_body_data(e.path):
                    got.append(e.path)
        if got:
            out[a["id"]] = sorted(got)
    return out


def scans_remove(cfg_dir: str, found: dict[str, list[str]], provider=None) -> int:
    """A la papelera de esa nube, solo lo que sigue siendo de una persona. Lo de este equipo no se toca; y si «Liberar espacio» dejó la única
    copia en la nube, antes vuelve aquí y se comprueba."""
    from storage import config as SC
    cfg, n, only = SC.load(cfg_dir), 0, _only_there(cfg_dir)
    for aid, paths in found.items():
        prov = provider or SC.provider_for(cfg, aid)
        for p in paths:
            if PV.is_body_data(p):
                here = only.get(p)
                if here and not os.path.exists(here):
                    os.makedirs(os.path.dirname(here), exist_ok=True)
                    prov.read_to(p, here + ".tmp")
                    if SY.md5_of(here + ".tmp") != prov.md5(p):
                        os.remove(here + ".tmp")
                        raise OSError("Un escaneo no ha vuelto bien: se queda en la nube")
                    os.replace(here + ".tmp", here)
                prov.trash(p)
                n += 1
    return n


def _only_there(cfg_dir: str) -> dict[str, str]:
    p = os.path.join(cfg_dir, "almacenamiento", "espejo.db")
    if not os.path.exists(p):
        return {}
    db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        return dict(db.execute("select remote, local from freed").fetchall())
    except sqlite3.DatabaseError as e:
        raise OSError("No se ha podido comprobar qué copia es la única") from e
    finally:
        db.close()


def versions_size(provider, prefix: str = "") -> dict:
    """Lo que ocupan las «Versiones anteriores» de la copia (archivos y bytes). Solo mide: limpiar será con una lista
    que la persona acepta (D-429), nunca solo."""
    n = b = 0
    for e in _walk_remote(provider, prefix):
        if f"/{SY.VERSIONS_DIR}/" in f"/{e.path}" or e.path.startswith(SY.VERSIONS_DIR + "/"):
            n += 1
            b += max(0, e.size)
    return {"files": n, "bytes": b}


@dataclass
class Restored:
    copied: list = field(default_factory=list)          # archivos traídos y comprobados
    failed: list = field(default_factory=list)          # (ruta de la copia, motivo)
    skipped_versions: int = 0
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return not self.failed and not self.cancelled


class NotClean(OSError):
    """La carpeta de destino no está vacía: recuperar nunca escribe encima de nada."""


def restore(provider, prefix: str, dest: str, include_versions: bool = False, cancel=lambda: False,
            progress=None) -> Restored:
    """Trae la copia `prefix` a `dest`, que tiene que ser nueva o estar vacía (`NotClean` si no). Cada archivo se
    compara con la copia por su huella (MD5 del proveedor) y se aparta si no coincide. Las «Versiones anteriores» no
    se traen salvo que se pida. Nunca toca el original ni la copia."""
    if os.path.isdir(dest) and os.listdir(dest):
        raise NotClean(f"«{dest}» no está vacía: elige una carpeta nueva para recuperar")
    os.makedirs(dest, exist_ok=True)
    out = Restored()
    files = list(_walk_remote(provider, prefix))
    base = prefix.strip("/")
    for i, e in enumerate(files):
        if cancel():
            out.cancelled = True
            break
        rel = e.path[len(base):].lstrip("/") if base and e.path.startswith(base) else e.path
        if not include_versions and (rel.startswith(SY.VERSIONS_DIR + "/") or f"/{SY.VERSIONS_DIR}/" in f"/{rel}"):
            out.skipped_versions += 1
            continue
        local = os.path.join(dest, *rel.split("/"))
        try:
            os.makedirs(os.path.dirname(local), exist_ok=True)
            provider.read_to(e.path, local)
            want = provider.md5(e.path)
            if want and SY.md5_of(local) != want:
                os.remove(local)                              # lo recién traído y roto, nunca otra cosa
                raise OSError("no coincide con la copia")
            out.copied.append(local)
        except Exception as ex:  # noqa: BLE001
            out.failed.append((e.path, str(ex)))
        if progress:
            progress(i + 1, len(files))
    try:
        with open(os.path.join(dest, "LEEME-recuperado.txt"), "w", encoding="utf-8") as f:
            f.write(f"Recuperado por PhootFlow el {time.strftime('%d/%m/%Y %H:%M')} desde «{prefix or '/'}».\n"
                    f"{len(out.copied)} archivos comprobados; {len(out.failed)} con problemas.\n")
            for p, why in out.failed:
                f.write(f"  {p}: {why}\n")
    except OSError:
        pass
    return out


def restore_report(r: Restored) -> str:
    if r.cancelled:
        return f"Parado: {len(r.copied)} archivos traídos y comprobados"
    if r.failed:
        return f"{len(r.copied)} archivos traídos y comprobados; {len(r.failed)} no se han podido traer bien"
    return (f"{len(r.copied)} archivos traídos y comprobados: todos iguales que la copia. Los datos de caras no "
            "viajan: se vuelven a calcular al encender «Reconocer caras»")


def dumps(st: dict) -> str:
    return json.dumps(st, ensure_ascii=False)

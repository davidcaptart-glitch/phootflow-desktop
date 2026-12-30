"""Proyectos de TATTOO STUDIO en disco: guardar, autoguardar, recuperar, versiones y papelera (sin Qt).

    %APPDATA%\\PhootFlow\\tattoo\\proyectos\\<id>\\proyecto.pftattoo   el proyecto
    %APPDATA%\\PhootFlow\\tattoo\\proyectos\\<id>\\disenos\\           diseños creados desde el proyecto (.pfvector)
    %APPDATA%\\PhootFlow\\tattoo\\versiones\\<id>\\<fecha>.pftattoo     versiones (como mucho una cada VERSION_EVERY s)
    %APPDATA%\\PhootFlow\\tattoo\\papelera\\<id>-<fecha>\\             proyectos eliminados (se pueden recuperar)

Mismo esquema que FLOW (`flow_store`): escritura atómica con su `_write_json`, autoguardado aparte que no pisa lo
guardado a mano y se ofrece al abrir si es más nuevo, y versiones con límite. Cada proyecto tiene su carpeta porque
en las fases siguientes guardará sus stencils y, aparte (`privado/`), las fotos corporales.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import time

import flow_store as FS
import tattoo.model as TM

KEEP_VERSIONS = 40
VERSION_EVERY = 300.0
AUTOSAVE = FS.AUTOSAVE
PROJECT_FILE = "proyecto" + TM.EXT


def root(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "tattoo")
    os.makedirs(d, exist_ok=True)
    return d


def projects_dir(cfg_dir: str) -> str:
    d = os.path.join(root(cfg_dir), "proyectos")
    os.makedirs(d, exist_ok=True)
    return d


def project_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(projects_dir(cfg_dir), pid)


def designs_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(project_dir(cfg_dir, pid), "disenos")


def drawings_dir(cfg_dir: str, pid: str) -> str:
    """Las copias del último dibujo visto de cada tatuaje colocado (`placement.keep_copy`)."""
    return os.path.join(project_dir(cfg_dir, pid), "dibujos")


def private_dir(cfg_dir: str, pid: str) -> str:
    """Lo que es de una persona: no se copia al duplicar ni se comparte."""
    return os.path.join(project_dir(cfg_dir, pid), "privado")


def path_of(cfg_dir: str, pid: str) -> str:
    return os.path.join(project_dir(cfg_dir, pid), PROJECT_FILE)


def versions_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(root(cfg_dir), "versiones", pid)


def trash_dir(cfg_dir: str) -> str:
    return os.path.join(root(cfg_dir), "papelera")


def read(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    from storage import paths as SP
    SP.fix_doc(d)                       # rutas de otro equipo, solo en memoria (D-437)
    return TM.normalize(d)


def _out(doc: dict) -> dict:
    """Como va al disco: el cuerpo de un cliente nunca se escribe en el proyecto, que puede ir a la nube (`tattoo.clients`, D-533)."""
    if not any(m.get("client") for m in doc.get("bodymaps") or []):
        return doc
    from tattoo import clients as CL
    return CL.without(doc)


def _in(cfg_dir: str, doc: dict) -> dict:
    """Al abrirlo aquí, con su cuerpo, si su ficha sigue en este equipo."""
    if any(m.get("client") for m in doc["bodymaps"]):
        from tattoo import clients as CL
        CL.within(cfg_dir, doc)
    return doc


def save(cfg_dir: str, doc: dict, version: bool = True) -> str:
    doc["modified"] = time.time()
    path = path_of(cfg_dir, doc["id"])
    FS._write_json(path, _out(doc), compact=False)
    try:
        os.remove(path + AUTOSAVE)
    except OSError:
        pass
    if version:
        snapshot(cfg_dir, doc, min_gap=VERSION_EVERY)
    try:                                        # la copia de seguridad, si el usuario la eligió (nunca falla)
        import storage.hooks as SH
        SH.after_save([path], "tattoo", cfg_dir=cfg_dir, base=os.path.dirname(os.path.dirname(path)))
    except Exception:  # noqa: BLE001
        pass
    return path


def autosave(cfg_dir: str, doc: dict) -> str:
    path = path_of(cfg_dir, doc["id"]) + AUTOSAVE
    FS._write_json(path, dict(_out(doc), autosaved=time.time()))
    return path


def recovery(cfg_dir: str, pid: str) -> dict | None:
    """El autoguardado si es más nuevo que lo guardado (cierre inesperado)."""
    path = path_of(cfg_dir, pid)
    a = path + AUTOSAVE
    if not os.path.exists(a) or (os.path.exists(path) and os.path.getmtime(path) >= os.path.getmtime(a)):
        return None
    try:
        doc = read(a)
    except (OSError, ValueError):
        return None
    doc.pop("autosaved", None)
    return _in(cfg_dir, doc)


def discard_recovery(cfg_dir: str, pid: str) -> None:
    try:
        os.remove(path_of(cfg_dir, pid) + AUTOSAVE)
    except OSError:
        pass


def load(cfg_dir: str, pid: str) -> dict:
    return _in(cfg_dir, read(path_of(cfg_dir, pid)))


def list_projects(cfg_dir: str) -> list[dict]:
    """Proyectos guardados, el último que se tocó primero. Los ilegibles se saltan."""
    out = []
    base = projects_dir(cfg_dir)
    for pid in os.listdir(base):
        p = os.path.join(base, pid, PROJECT_FILE)
        if not os.path.isfile(p):
            continue
        try:
            d = read(p)
        except (OSError, ValueError):
            continue
        out.append({"id": d["id"], "name": d["name"], "modified": d["modified"], "designs": len(d["designs"]),
                    "alias": d["client"]["alias"], "path": p, "recovery": os.path.exists(p + AUTOSAVE)})
    return sorted(out, key=lambda r: -r["modified"])


def damaged(cfg_dir: str) -> list[dict]:
    """Los proyectos que no se pueden leer, con el nombre de su última versión buena: se enseñan, no desaparecen sin decir nada."""
    out = []
    base = projects_dir(cfg_dir)
    for pid in os.listdir(base):
        p = os.path.join(base, pid, PROJECT_FILE)
        try:
            read(p)
        except ValueError:
            good = _last_good(cfg_dir, pid)
            out.append({"id": pid, "path": p, "name": good[1]["name"] if good else pid, "when": good[0]["when"] if good else None})
        except OSError:
            continue
    return out


def _last_good(cfg_dir: str, pid: str) -> tuple[dict, dict] | None:
    for v in versions(cfg_dir, pid):
        try:
            return v, restore_version(v["path"])
        except (OSError, ValueError):
            continue
    return None


def repair(cfg_dir: str, pid: str) -> dict:
    """El proyecto vuelve de su última versión buena; el archivo dañado se queda al lado, con otro nombre."""
    good = _last_good(cfg_dir, pid)
    if good is None:
        raise ValueError("Este proyecto no tiene ninguna versión guardada.")
    doc = dict(good[1], id=pid)
    p = path_of(cfg_dir, pid)
    if os.path.exists(p):
        os.replace(p, f"{p}.dañado-{time.strftime('%Y%m%d-%H%M%S')}")
    save(cfg_dir, doc, version=False)
    return _in(cfg_dir, doc)


def import_file(cfg_dir: str, path: str) -> dict:
    """Un .pftattoo de fuera entra en la biblioteca, sin pisar ninguno. Sus dibujos propios (`disenos/`) entran con él como copias: los que
    hay junto al archivo o, si es otro ejemplar de un proyecto de aquí, los de ese proyecto. Lo enlazado de otras carpetas sigue enlazado."""
    doc = read(path)
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(path_of(cfg_dir, doc["id"])):
        return _in(cfg_dir, doc)
    old = os.path.normcase(os.path.abspath(designs_dir(cfg_dir, doc["id"]))) + os.sep
    if os.path.exists(path_of(cfg_dir, doc["id"])):
        doc["id"] = TM.new_id("tp")
    beside, dst, made = os.path.join(os.path.dirname(os.path.abspath(path)), "disenos"), project_dir(cfg_dir, doc["id"]), []
    try:
        for rec in doc["assets"].values():
            p = rec["path"]
            name = os.path.basename(p)
            own = os.path.normcase(os.path.abspath(p)).startswith(old)
            near = os.path.join(beside, name)
            src = near if os.path.basename(os.path.dirname(p)).lower() == "disenos" and os.path.isfile(near) else p if own and os.path.isfile(p) else ""
            if not src:
                continue
            if not made:
                made.append(dst)
            os.makedirs(designs_dir(cfg_dir, doc["id"]), exist_ok=True)
            rec["path"] = os.path.join(designs_dir(cfg_dir, doc["id"]), name)
            shutil.copy2(src, rec["path"])
        if made:
            _own_paint(doc, dst, made)
        save(cfg_dir, doc)
    except OSError:
        for d in made:
            shutil.rmtree(d, True)
        raise
    return _in(cfg_dir, doc)


def duplicate(cfg_dir: str, doc: dict, name: str | None = None) -> dict:
    """Copia el proyecto y su carpeta; los diseños que estaban dentro pasan a apuntar a la copia."""
    new = TM.normalize(dict(json.loads(json.dumps(doc)), id=TM.new_id("tp"), name=name or doc["name"] + " (copia)",
                            created=time.time()))
    src, dst = project_dir(cfg_dir, doc["id"]), project_dir(cfg_dir, new["id"])
    if os.path.isdir(src):
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(PROJECT_FILE + "*", "privado"))
    old_root = os.path.normcase(os.path.abspath(src)) + os.sep
    for rec in [*new["assets"].values(), *new["bodymaps"]]:                     # también las figuras de SCULPT, que se copian dentro
        p = os.path.abspath(rec["path"])
        if os.path.normcase(p).startswith(old_root):
            rec["path"] = os.path.join(dst, p[len(old_root):])
    # las fotos corporales no se duplican: su consentimiento es del proyecto original
    new["privacy"] = {"body_photos": [], "consent": None, "ai_allowed": False}
    new["bodymaps"] = [m for m in new["bodymaps"] if not m["private"]]          # ni los escaneos de una persona
    made = [dst]
    try:
        _own_paint(new, dst, made)
        save(cfg_dir, new)
    except OSError:                                                             # sin sitio o sin permiso: no queda media copia
        for d in made:
            shutil.rmtree(d, True)
        raise
    return new


def _own_paint(doc: dict, folder: str, made: list) -> None:
    """Las capas de pintura de los dibujos están fuera del proyecto, en una carpeta por capa: cada dibujo copiado lleva las suyas (si no,
    pintar en el original cambiaría la copia)."""
    import flow_assets as FA
    import vector_model as VM
    import vector_raster as VRA
    done = set()
    same = {aid for aid, r in doc["assets"].items() if (r.get("mtime"), r.get("size")) == FA._stat(r["path"])}
    for root, _d, names in os.walk(folder):
        for n in names:
            p = os.path.join(root, n)
            if not n.lower().endswith(VM.EXT):
                continue
            try:
                vd = VM.load(p)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):  # dañado: se copia tal cual
                continue
            if VRA.separate(vd, p, made=made):
                VM.save(vd, p)
                done.add(os.path.normcase(os.path.abspath(p)))
    for aid, rec in doc["assets"].items():
        if aid in same and os.path.normcase(os.path.abspath(rec["path"])) in done:
            FA.update_link(doc, aid)                                            # el cambio es nuestro: que no avise de «modificado»


SEALED, KEYFILE = ".sellado", "clave.bin"
ELSEWHERE = ("El escaneo no está en este equipo. Los escaneos de personas no salen del equipo donde se guardan. "
             "Tus diseños sí están aquí; para verlos puestos, abre el proyecto en aquel equipo.")


def _key(folder: str, make: bool = False) -> bytes:
    """La clave de los escaneos de un proyecto: solo la abre este usuario de Windows en este equipo."""
    from storage import secrets as SEC
    from tattoo import placement as PL
    f = SEC.SecretFile(os.path.join(folder, KEYFILE), b"PhootFlow-tattoo-v1")
    try:
        d = f.read()
    except (OSError, RuntimeError, ValueError):
        d = None
    if d:
        return bytes.fromhex(d["key"])
    if not make or os.path.exists(os.path.join(folder, KEYFILE)):
        raise PL.SurfaceError("Este escaneo está cifrado y solo se abre en el equipo y con el usuario de Windows que lo guardó.")
    from scan import crypt as X
    k = X.new_key()
    f.write({"key": k.hex()})
    return k


@contextlib.contextmanager
def readable(path: str):
    """Un modelo del proyecto listo para leer: el escaneo cifrado se abre un momento en una carpeta temporal del equipo; lo demás, tal cual."""
    if not path.endswith(SEALED):
        yield path
        return
    from scan import crypt as X
    from scan import store as ST
    from tattoo import placement as PL
    if not os.path.isfile(path):
        raise PL.SurfaceError(ELSEWHERE)
    with open(path, "rb") as f:
        b = f.read()
    try:
        b = X.unseal(_key(os.path.dirname(path)), b, os.path.basename(path).encode())
    except X.CryptError as e:
        raise PL.SurfaceError("El escaneo está dañado. Vuelve a añadirlo desde donde lo hiciste.") from e
    desk = ST.desk_for(TM.new_id("tatuaje"))
    try:
        os.makedirs(desk)
        p = os.path.join(desk, "modelo.glb")
        with open(p, "wb") as f:
            f.write(b)
        yield p
    finally:
        shutil.rmtree(desk, ignore_errors=True)


def add_scan(cfg_dir: str, doc: dict, path: str, adult: bool, units: str | None = None, name: str = "", keep_origin: bool = True) -> dict:
    """Un escaneo entra en el proyecto como copia propia **cifrada** en `privado/`, en mm. El archivo de partida no se toca."""
    from scan import crypt as X
    from scan import store as ST
    from render3d import scene_glb as SG
    from tattoo import placement as PL
    from tattoo import stage as S
    if not adult:                                                                            # antes de leer ni copiar nada
        raise PL.SurfaceError(PL.ADULTS)
    sc, _info = S.read_model(path, units)
    folder = private_dir(cfg_dir, doc["id"])
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, TM.new_id("e") + SEALED)
    desk = ST.desk_for(TM.new_id("tatuaje"))
    try:
        os.makedirs(desk)
        tmp = os.path.join(desk, "modelo.glb")
        SG.export(tmp, sc, "Escaneo")
        with open(tmp, "rb") as f:
            b = f.read()
    finally:
        shutil.rmtree(desk, ignore_errors=True)
    ST._write(out, X.seal(_key(folder, True), b, os.path.basename(out).encode()))
    m = PL.add_map(doc, out, "scan", adult, name or os.path.splitext(os.path.basename(path))[0])
    m["origin"] = os.path.abspath(path) if keep_origin else ""
    return m


def forget_scan(cfg_dir: str, doc: dict, mid: str) -> str:
    """Borra para siempre el escaneo del proyecto y los tatuajes colocados en él, también de sus versiones guardadas. Devuelve la ruta del
    archivo de partida si sigue en el equipo: ese no se toca."""
    m = next(x for x in doc["bodymaps"] if x["id"] == mid)
    folder = os.path.normcase(os.path.abspath(private_dir(cfg_dir, doc["id"]))) + os.sep
    p = os.path.abspath(m["path"])
    if os.path.normcase(p).startswith(folder) and os.path.exists(p):
        os.remove(p)
    doc["bodymaps"].remove(m)
    old = [v["path"] for v in versions(cfg_dir, doc["id"])] + [path_of(cfg_dir, doc["id"]) + AUTOSAVE]
    for v in old:
        try:
            with open(v, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        keep = [x for x in d.get("bodymaps") or [] if not (isinstance(x, dict) and x.get("id") == mid)]
        if len(keep) != len(d.get("bodymaps") or []):
            when = os.path.getmtime(v)
            FS._write_json(v, dict(d, bodymaps=keep))
            os.utime(v, (when, when))
    o = m.get("origin") or ""
    return o if os.path.isfile(o) else ""


def delete(cfg_dir: str, pid: str) -> str:
    """A la papelera de TATTOO STUDIO (se puede recuperar), nunca borrado directo."""
    src = project_dir(cfg_dir, pid)
    dst = os.path.join(trash_dir(cfg_dir), f"{pid}-{time.strftime('%Y%m%d-%H%M%S')}")
    os.makedirs(trash_dir(cfg_dir), exist_ok=True)
    shutil.move(src, dst)
    return dst


def deleted_projects(cfg_dir: str) -> list[dict]:
    out = []
    t = trash_dir(cfg_dir)
    if not os.path.isdir(t):
        return out
    for n in os.listdir(t):
        p = os.path.join(t, n, PROJECT_FILE)
        try:
            d = read(p)
        except (OSError, ValueError):
            continue
        out.append({"id": d["id"], "name": d["name"], "folder": os.path.join(t, n),
                    "deleted": os.path.getmtime(os.path.join(t, n))})
    return sorted(out, key=lambda r: -r["deleted"])


def restore_deleted(cfg_dir: str, folder: str) -> str:
    d = read(os.path.join(folder, PROJECT_FILE))
    dst = project_dir(cfg_dir, d["id"])
    if os.path.exists(dst):
        raise ValueError("Ya hay un proyecto con ese identificador.")
    shutil.move(folder, dst)
    return path_of(cfg_dir, d["id"])


# ------------------------------------------------------------------ versiones
def snapshot(cfg_dir: str, doc: dict, label: str = "", min_gap: float = 0.0) -> str | None:
    d = versions_dir(cfg_dir, doc["id"])
    os.makedirs(d, exist_ok=True)
    names = sorted(n for n in os.listdir(d) if n.endswith(TM.EXT))
    if min_gap and names and time.time() - os.path.getmtime(os.path.join(d, names[-1])) < min_gap:
        return None
    while True:
        now = time.time()
        path = os.path.join(d, time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}" + TM.EXT)
        if not os.path.exists(path):
            break
        time.sleep(0.001)                                  # dos en la misma milésima: la segunda no pisa a la primera
    FS._write_json(path, dict(_out(doc), version_label=label))
    for old in names[: max(0, len(names) + 1 - KEEP_VERSIONS)]:
        try:
            with open(os.path.join(d, old), encoding="utf-8") as f:
                if json.load(f).get("version_label"):      # las que tienen nombre no se tiran nunca
                    continue
        except (OSError, ValueError):
            continue
        try:
            os.remove(os.path.join(d, old))
        except OSError:
            pass
    return path


def versions(cfg_dir: str, pid: str) -> list[dict]:
    d = versions_dir(cfg_dir, pid)
    if not os.path.isdir(d):
        return []
    out = []
    for n in sorted(os.listdir(d), reverse=True):
        if not n.endswith(TM.EXT):
            continue
        p = os.path.join(d, n)
        try:
            with open(p, encoding="utf-8") as f:
                label = json.load(f).get("version_label", "")
        except (OSError, ValueError):
            continue
        out.append({"path": p, "when": os.path.getmtime(p), "label": label})
    return out


def restore_version(path: str, cfg_dir: str = "") -> dict:
    """Con `cfg_dir`, para abrirla: el cuerpo de un cliente es el que tiene hoy en su ficha."""
    doc = read(path)
    doc.pop("version_label", None)
    return _in(cfg_dir, doc) if cfg_dir else doc

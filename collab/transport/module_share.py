"""«Compartir…» desde cualquier módulo (C6, D-256), sin Qt: la pieza común que prepara la copia protegida y la sube.

Cada módulo solo dice **qué** comparte (`Item`: una imagen ya hecha de lo que se ve, con el archivo del que sale en
`source`); aquí van las reglas de siempre, iguales para todos:

- **Quién sale** (`plan`): lo que LIBRARY no deja publicar (`Catalog.privacy`: alguien sin permiso de publicar, un
  documento sensible, un modelo 3D sin licencia conocida) o marcado «no compartir» (`perms.share`) se queda fuera, con
  el motivo. Lo que LIBRARY no conoce sale con el aviso «no se sabe quién sale».
- **«Solo referencia»** (`references.model.is_ref_only`): nunca sale.
- **Marca**: cada imagen sube como copia reducida con la marca del perfil elegido (`protection.renditions`), sin
  metadatos; el original nunca sale. Un archivo editable (el 3D de Render, Forms o Sculpt) solo si se elige a
  propósito (`Item.editable`) y sube tal cual: no se le puede poner marca, y se dice (`EDITABLE_WARN`).
- **Vídeo** (`Item.video`: el de la escena de Render): sube como copia reducida con la marca quemada en cada
  fotograma (`protection.video`), sin sonido ni metadatos; el original nunca sale.
- **Caducidad** (`share_core.apply_expiry`) y **comentarios** (enlace «commenter» o «reader»), como Flow.
- Queda anotado en «Enlaces compartidos» (`drive.Links`, origen = el módulo) y los comentarios llegan a la bandeja y a
  «Te toca» (`drive_inbox.collect` recorre también estos enlaces: `record_files` liga cada archivo de Drive a su
  original). Volver a compartir lo mismo (mismo `ref`) pone al día la misma carpeta y el mismo enlace.

`publish(drive, cfg, módulo, ref, título, items, …)` → {url, folder_id, link, uploaded, updated, out, notes}."""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
from dataclasses import dataclass

from storage import private as PV

import temporales

MODULES = {"studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector", "fashion": "Fashion",
           "render": "Render", "forms": "Forms", "sculpt": "Sculpt", "portrait": "Portrait Studio",
           "celebration": "Celebration Studio", "nightlife": "Nightlife Studio",
           "realestate": "Real Estate Studio", "jewelry": "Joyería",
           "events": "Events"}                     # el adelanto (events_adelanto); la entrega va por `transport.events`
ROOT = "PhootFlow · Compartido"
RETIRED = "PhootFlow · retirado de lo compartido"
EDITABLE_WARN = ("El archivo editable sale tal cual: sin marca, a tamaño completo, y quien lo descargue puede "
                 "abrirlo y cambiarlo. Compártelo solo si de verdad hace falta.")
UNKNOWN_NOTE = "{n} sin ficha en LIBRARY: no se sabe quién sale. Revísalo antes de enviar el enlace."


@dataclass
class Item:
    path: str                    # la imagen que se enseña (o el archivo editable)
    name: str                    # cómo se llama en Drive («Página 2.jpg»)
    key: str = ""                # estable dentro del enlace (para poner al día sin duplicar)
    source: str = ""             # el archivo del que sale (para quién sale, «solo referencia» y los comentarios)
    editable: bool = False       # el archivo editable: sin marca, solo a propósito
    video: bool = False          # un vídeo (MP4): copia con la marca en cada fotograma
    final: bool = False          # entrega final: el archivo ya exportado para el cliente, tal cual (sin marca)


UNREAD = ("No se ha podido leer lo que sabe un espacio de quién sale; no se comparte hasta arreglarlo, por si "
          "alguien de ahí dijo que no.")


def _catalog(cfg: str, own: str = ""):
    """LIBRARY con lo que saben los espacios de quién sale (SPORTS, CELEBRATION, NIGHTLIFE, PORTRAIT…): el único sitio
    del que sale la regla. Se abre aunque aún no haya catálogo: un «no» de un espacio frena igual."""
    from library import catalog as C
    return C.Catalog.for_sharing(cfg, own)


def library_block(cat, a: dict) -> str:
    """Por qué no puede salir un archivo que LIBRARY conoce ('' = puede): marcado «no compartir» o `Catalog.privacy`
    (con lo que saben los espacios si `cat` es el de `Catalog.for_sharing`). La regla de `plan`, archivo a archivo."""
    if a["perms"].get("share") is False:
        return "Marcado en LIBRARY para no compartirse."
    pv = cat.privacy(a["id"])
    if pv["blocked"]:
        return " ".join(pv["reasons"]) or "LIBRARY no deja publicarlo."
    return ""


BODY = PV.BODY_WHY + "."
COPY_OF = "Es una copia idéntica de un archivo que no puede salir: "
_SHA: dict = {}
_SHA_LOCK = threading.Lock()


def file_sha(path: str) -> str:
    """SHA-256 del contenido (recordado por ruta, tamaño y fecha: un archivo que cambia se vuelve a leer)."""
    st = os.stat(path)
    key = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns)
    with _SHA_LOCK:
        got = _SHA.get(key)
    if got:
        return got
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    got = h.hexdigest()
    with _SHA_LOCK:
        if len(_SHA) > 20000:
            _SHA.clear()
        _SHA[key] = got
    return got


def copy_block(cat, path: str) -> str:
    """Si `path` es una copia idéntica (mismo SHA-256) de otro archivo que LIBRARY o un espacio no deja salir, el
    motivo; si no, ''. Solo se lee el contenido de los del mismo tamaño (`Catalog.with_size`): casi nunca hay ninguno.
    Sirve para lo que se copió a Subidos, se pegó o se guardó en otra carpeta: el «no» va con la foto, no con su sitio."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return ""
    me = os.path.normcase(os.path.abspath(path))
    mine = None
    for row in cat.with_size(size):
        other = row["path"] or ""
        if not other or os.path.normcase(os.path.abspath(other)) == me or not os.path.isfile(other):
            continue
        a = cat.asset(row["id"])
        why = library_block(cat, a) if a else ""
        if not why:
            continue
        if mine is None:
            mine = file_sha(path)
        try:
            if file_sha(other) == mine:
                return COPY_OF + why
        except OSError:
            continue
    return ""


class LeaveCheck:
    """La regla de `plan` para salir del equipo hacia algo que no es un enlace (un proveedor de IA), archivo a
    archivo, con LIBRARY y los espacios leídos una vez (`with LeaveCheck(cfg) as lc: lc.why(ruta)`). No mira «Solo
    referencia»: eso lo decide quien llama (una referencia puede ir como estilo). Un espacio que no se ha podido leer
    = no sale nada (`UNREAD`)."""

    def __init__(self, cfg: str, own: str = ""):
        self.cat = _catalog(cfg, own)
        self.errors = self.cat.read_errors()

    def why(self, path: str = "", aid: str = "") -> str:
        """'' = puede salir; si no, el motivo."""
        if PV.is_body_data(path):
            return BODY
        if self.errors:
            return UNREAD
        a = (self.cat.asset(aid) if aid else None) or (self.cat.by_path(path) if path else None)
        why = library_block(self.cat, a) if a else ""
        target = path or (a or {}).get("path") or ""
        if not why and target and os.path.isfile(target):
            why = copy_block(self.cat, target)           # una copia de algo con «no», aunque esté en otro sitio
        return why

    def close(self) -> None:
        self.cat.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def leave_block(cfg: str, path: str = "", aid: str = "", own: str = "") -> str:
    """`LeaveCheck(cfg).why(path, aid)` para un solo archivo."""
    with LeaveCheck(cfg, own) as lc:
        return lc.why(path, aid)


def plan(cfg: str, items, own: str = "") -> dict:
    """{ok: [Item], out: [(nombre, motivo)], blocked: [Item], blocked_why: [motivo], errors: [texto], notes: [...]}: lo
    que sale y lo que no, sin tocar nada. `blocked` = lo que existe pero no puede salir (un «no», también el de un
    espacio, «Solo referencia», marcado para no compartirse): si ya estaba en el enlace, `publish` lo saca. Si un espacio
    no se ha podido leer (`errors`), nada sale: no se sabe si alguien de ahí dijo que no (no va a `blocked`: no se saca
    de lo ya compartido por un archivo dañado). `own` = el espacio que comparte (CELEBRATION, NIGHTLIFE, PORTRAIT): aplica
    él sus reglas de quién sale, así que lo suyo no se mira dos veces. `hard` = lo de `blocked` que ni una entrega
    privada al cliente deja pasar (un menor sin quién firma, una foto retirada a petición de alguien: D-343)."""
    from references import model as RM
    try:
        refs = RM.ref_only_paths(cfg)
    except Exception:  # noqa: BLE001 - sin tableros, ninguna referencia
        refs = set()
    cat = _catalog(cfg, own)
    ok, out, blocked, why_b, hard, unknown = [], [], [], [], [], 0

    def block(it, why, strict=False):
        out.append((it.name, why))
        blocked.append(it)
        why_b.append(why)
        if strict:
            hard.append(it)
    try:
        errors = cat.read_errors() if cat is not None else []
        for it in items:
            src = it.source or it.path
            if not it.path or not os.path.isfile(it.path):
                out.append((it.name, "No se encuentra el archivo."))
                continue
            if PV.is_body_data(src) or PV.is_body_data(it.path):
                block(it, BODY, True)
                continue
            if RM.is_ref_only(src, cfg, refs) or RM.is_ref_only(it.path, cfg, refs):
                block(it, "Es «Solo referencia»: no se comparte.")
                continue
            a = cat.by_path(src) if cat is not None else None
            why = library_block(cat, a) if a is not None else ""
            if not why:
                why = copy_block(cat, src if os.path.isfile(src) else it.path)   # una copia de algo con «no»
            if a is None and not why:
                unknown += 1
                ok.append(it)
                continue
            if why:
                block(it, why, a is not None and bool(cat.privacy(a["id"]).get("hard")))
                continue
            ok.append(it)
    finally:
        if cat is not None:
            cat.close()
    notes = [UNKNOWN_NOTE.format(n=unknown)] if unknown else []
    if errors:
        out += [(it.name, UNREAD) for it in ok]
        ok, unknown = [], 0
        notes = [UNREAD + "\n· " + "\n· ".join(errors)]
    if any(i.editable for i in ok):
        notes.append(EDITABLE_WARN)
    return {"ok": ok, "out": out, "blocked": blocked, "blocked_why": why_b, "hard": hard, "errors": errors,
            "notes": notes}


def _safe_name(name: str) -> str:
    keep = "".join(c if c not in '\\/:*?"<>|' else "_" for c in name).strip() or "imagen"
    return keep[:120]


# un espacio exporta con los límites del entorno con que revela (versión gratuita)
LIMITS_OF = {"portrait": "studio", "celebration": "studio", "nightlife": "studio"}


def _key(it: Item) -> str:
    """Igual que como queda apuntada (`record_files` pasa las «/» a «\\»): si no, al poner al día se quitaría y se volvería
    a subir todo."""
    return os.path.normcase(os.path.abspath(it.source or it.path)) + ("#" + it.key.replace("/", os.sep) if it.key else "")


def _retire(drive, links, folder: str, gone: dict) -> int:
    """Saca de la carpeta compartida los archivos {clave: id de Drive} (mover fuera, comprobar, papelera). La papelera
    de Drive sola no quita el acceso a quien tiene el enlace."""
    from collab.transport import drive_people as DP
    if not gone:
        return 0
    box = drive.ensure_folder(RETIRED, "root")
    bad = DP.foreign_on(drive, box)
    if bad:
        raise DP.Blocked(f"La carpeta «{RETIRED}» está compartida ({DP.who(bad)}): lo que se saca seguiría a la vista. "
                         "Quita ese acceso en Drive.", bad)
    tries = DP.Attempts()
    n = 0
    for key, fid in gone.items():
        if tries.run(os.path.basename(original_path(key)), DP.retire_file, drive, fid, box, folder,
                     os.path.basename(original_path(key))):
            with links.st.tx() as db:
                db.execute("delete from drive_file where file_id = ?", (fid,))
            n += 1
    if tries.failed:
        raise DP.Blocked("No se ha podido quitar todo lo que ya no debe verse; no se ha subido nada:\n" +
                         "\n".join(tries.failed))
    return n


def remove_sources(drive, cfg: str, rec: dict, sources) -> int:
    """Saca de un enlace ya compartido las fotos que salen de esos originales, sin tocar las demás (alguien pide que se
    quiten sus fotos). Cuántos archivos; `drive_people.Blocked` si alguno sigue a la vista."""
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    want = {os.path.normcase(os.path.abspath(p)) for p in sources}
    links = LD.Links.for_cfg(cfg)
    try:
        gone = {f["path"]: f["file_id"] for f in DI.files_of(links.st, rec["id"])
                if os.path.normcase(os.path.abspath(original_path(f["path"]))) in want}
        return _retire(drive, links, rec["folder_id"], gone)
    finally:
        links.close()


def shared_blocked(cfg: str, module: str, ref: str, blocked) -> dict:
    """{clave: id de Drive} de lo que ya está en el enlace vivo de (`module`, `ref`) y ahora no puede salir. Sin tocar
    nada: para decirlo antes y para `withdraw_blocked`."""
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    if not blocked or not os.path.isfile(os.path.join(cfg, "colaboracion", "colab.db")):
        return {}
    links = LD.Links.for_cfg(cfg)
    try:
        rec = links.find(module, ref)
        if not rec or rec.get("revoked_at"):
            return {}
        keys = {_key(it) for it in blocked}
        return {f["path"]: f["file_id"] for f in DI.files_of(links.st, rec["id"]) if f["path"] in keys}
    finally:
        links.close()


def withdraw_blocked(drive, cfg: str, module: str, ref: str, blocked) -> int:
    """Saca del enlace ya compartido lo que ahora no puede salir (una foto que pasó a «no» después de compartirla).
    Cuántos; `drive_people.Blocked` si alguno sigue a la vista."""
    from collab.transport import drive as LD
    gone = shared_blocked(cfg, module, ref, blocked)
    if not gone:
        return 0
    links = LD.Links.for_cfg(cfg)
    try:
        return _retire(drive, links, links.find(module, ref)["folder_id"], gone)
    finally:
        links.close()


def cut_journal(cfg: str, module: str, ref: str) -> str:
    """El cuaderno de una subida en marcha. Si existe, la última se cortó."""
    import hashlib
    return os.path.join(cfg, "colaboracion", "subidas", hashlib.sha256(f"{module}|{ref}".encode()).hexdigest()[:20] + ".json")


def publish(drive, cfg: str, module: str, ref: str, title: str, items, kind: str = "review",
            profile: str = "", days="default", comments: bool = True, progress=None, prune: bool = False,
            studio: str = "", journal: str = "", cancel=None) -> dict:
    """Sube (o pone al día) lo compartido. Lanza ValueError si no sale nada. `prune`: lo que se subió antes con este
    enlace y ya no va en `items` (o LIBRARY ya no lo deja salir) se saca primero de la carpeta compartida y va a la
    papelera de Drive; si no se puede, no se sube nada (`drive_people.Blocked`). `studio`: el nombre de la marca.
    `journal` = ruta del cuaderno para parar (`cancel()` entre archivos → `resume.Stopped`) y retomar (`resume`). Sin él
    se lleva uno solo mientras dura la subida: si se va la luz, al repetir se aprovecha lo que ya está arriba y el cliente
    no ve fotos dos veces."""
    from collab.transport import resume as RS
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    from protection import profiles as PP
    from protection import renditions as RN
    if module not in MODULES:
        raise ValueError(f"Módulo desconocido: {module}")
    p = plan(cfg, items, own=module)
    if not p["ok"]:
        withdraw_blocked(drive, cfg, module, ref, p["blocked"])   # lo de antes que ya no puede salir, fuera
        raise ValueError("No queda nada que compartir: " + "; ".join(w for _n, w in p["out"]) if p["out"]
                         else "No hay nada que compartir.")
    prof = PP.get(profile or PP.DEFAULT, cfg)
    cache = RN.default_dir(cfg)
    links = LD.Links.for_cfg(cfg)
    tmp = temporales.carpeta("pf_share_")
    stats = {"uploaded": 0, "updated": 0, "removed": 0, "out": p["out"], "notes": p["notes"], "views": []}
    try:
        old = links.find(module, ref)
        folder = old["folder_id"] if old and old.get("folder_id") and not old.get("revoked_at") else ""
        if not folder:
            root = drive.ensure_folder(ROOT, "root")
            folder = drive.ensure_folder(_safe_name(f"{MODULES[module]} · {title}"), root)
        jr = RS.Journal(journal or cut_journal(cfg, module, ref))
        there = jr.start(drive, folder)
        DI._ready(links.st)                                        # puede haber que quitar algo antes de tener enlace
        known = {}
        if old:
            known = {f["path"]: f["file_id"] for f in DI.files_of(links.st, old["id"])}
        if there is not None:                               # borrado a mano en Drive: se vuelve a subir
            known = {k: f for k, f in known.items() if f in there}
        known.update({k: v[0] for k, v in jr.done.items()})        # también lo de una subida a medias sin enlace todavía
        bad = {_key(it) for it in p["blocked"]}
        gone = {k: f for k, f in known.items() if k in bad}        # compartido antes, y ahora es un «no»: fuera
        if gone:
            stats["removed"] = _retire(drive, links, folder, gone)
            jr.forget(gone)
            known = {k: f for k, f in known.items() if k not in gone}
        if prune and known:
            keep = {_key(it) for it in p["ok"]}
            gone = {k: f for k, f in known.items() if k not in keep}
            stats["removed"] += _retire(drive, links, folder, gone)
            jr.forget(gone)
        pairs = []
        for n, it in enumerate(p["ok"]):
            if cancel is not None and cancel():
                raise RS.Stopped(n, len(p["ok"]))
            s = RS.sig(it.path)
            if journal and jr.done.get(_key(it), ("", ""))[1] == s:       # ya está arriba y no ha cambiado
                pairs.append((jr.done[_key(it)][0], _key(it)))
                stats["kept"] = stats.get("kept", 0) + 1
                if progress:
                    progress(n + 1, len(p["ok"]))
                continue
            if it.editable:
                up = it.path
            elif it.final:
                up = os.path.join(tmp, f"{n:03d}", _safe_name(it.name))
                os.makedirs(os.path.dirname(up), exist_ok=True)
                shutil.copyfile(it.path, up)
            elif it.video:
                from protection import video as PVID
                base = os.path.splitext(_safe_name(it.name))[0] + ".mp4"
                up = os.path.join(tmp, f"{n:03d}", base)
                PVID.render(it.path, prof, up, fields={"studio": title, "project": title})
            else:
                v = RN.render(it.path, prof, cache, fields={"studio": studio or title, "project": title})
                stats["views"].append(v["path"])
                base = os.path.splitext(_safe_name(it.name))[0] + ".jpg"
                up = os.path.join(tmp, f"{n:03d}", base)
                os.makedirs(os.path.dirname(up), exist_ok=True)
                shutil.copyfile(v["path"], up)
            if not it.editable:
                import free_export as FE
                FE.finish(LIMITS_OF.get(module, module), [up])          # versión gratuita (D-274, D-289): además, 2048 px
            key = _key(it)
            fid = known.get(key)
            fid = fid or jr.adopt(drive, key, os.path.basename(up))
            if not fid:
                jr.begin(key, os.path.basename(up))
            if fid:
                drive.update_content(fid, up)
                stats["updated"] += 1
            else:
                fid = drive.upload(up, folder)
                stats["uploaded"] += 1
            pairs.append((fid, key))
            jr.add(key, fid, s)
            if up != it.path:
                os.remove(up)                                     # cientos de copias a tamaño completo no caben a la vez
            if progress:
                progress(n + 1, len(p["ok"]))
        role = "commenter" if comments else "reader"
        url = drive.share_link(folder, role)
        rec = links.record(module, ref, kind, title, folder, url, role, prof["id"])
        DI.record_files(links.st, rec["id"], pairs)
        if not journal:                                            # terminada: ya lo sabe `colab.db`
            jr.remove()
    finally:
        links.close()
        shutil.rmtree(tmp, ignore_errors=True)
    if days != "default":
        import share_core as SC
        SC.apply_expiry(cfg, module, ref, days)
    stats.update(url=url, folder_id=folder, link=rec["id"])
    return stats


def original_path(key: str) -> str:
    """La ruta del original a partir de la clave apuntada (sin el «#clave» de una página o una vista)."""
    return key.split("#", 1)[0]

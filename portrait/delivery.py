"""PORTRAIT STUDIO, entrega (fase 6, sin Qt): galería para que el cliente elija y entrega final.

Aquí no hay otra galería, ni otro enlace, ni otro exportador:

- **Galería**: `collab.transport.module_share` (vistas reducidas con marca, enlace para comentar, caducidad, «Enlaces
  compartidos»). En una sesión **sensible**, `collab.transport.person_share`: solo por correo a personas concretas y
  siempre con marca, nunca un enlace abierto.
- **Lo que vuelve del cliente** llega a la bandeja de COLLABORATION como propuesta (D-20). Al confirmarla,
  `ratings.client` de la foto original. Aquí solo se enseña lo de esta sesión (`answers`) y se confirma con la bandeja.
- **Entrega final**: los archivos salen con el acabado que tenga cada foto (`finished`: Edits, Studio o la entrega de
  Events) y con los perfiles de `portrait.profiles.EXPORTS` (medida, recorte y nombre como datos). A una carpeta y, si
  se quiere, a Drive como entrega (sin marca, a su tamaño).

Permisos: un perfil con `use` solo sale con el permiso del cliente vigente para ese uso (`model.consent_ok`), y dice por
qué. Quien no deje publicar su imagen en LIBRARY se queda fuera (`module_share.plan`). Lo sensible no se sube sin marca:
su entrega final es una carpeta del equipo.

Los originales no se tocan: todo se escribe en `<salida>/Entrega de retrato/<perfil>/` y nunca encima de algo que no
hizo esta entrega. Cada archivo queda en `doc["deliveries"]` con su tamaño y su fecha: es la lista que usa
`portrait.privacy` para borrar los derivados.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time

import portrait.model as RM
import portrait.profiles as RP
import portrait.selection as SEL
import ratings as RT
from workspaces import photo_sessions as PS

MODULE = "portrait"
OUT_DIR = "Entrega de retrato"
GALLERY_PX = 2048
SCOPES = {"picked": "Las elegidas (⚑)", "stars3": "3 estrellas o más", "client": "Las que eligió el cliente"}
HOW = {"edits": "con el retoque de Edits", "studio": "con el revelado de Studio", "events": "con la edición de Events",
       "base": "con el revelado de partida"}
BASE_NOTE = ("{n} sin editar todavía: salen con el revelado de partida. Expórtalas en Events o revélalas en Studio "
             "antes de enviarlas.")
SENSITIVE_DRIVE = ("Es una sesión sensible: por Drive solo sale con marca y a personas concretas, por correo. La entrega "
                   "final se guarda en una carpeta de este equipo.")


class NotAllowed(ValueError):
    """No sale, y por qué (`reasons`)."""

    def __init__(self, reasons):
        self.reasons = [reasons] if isinstance(reasons, str) else list(reasons)
        super().__init__(" ".join(self.reasons))


# ------------------------------------------------------------------ qué fotos
def chosen(doc: dict, scope: str = "picked", rows: dict | None = None) -> list[dict]:
    """Las fotos de la entrega, de todas las sesiones del proyecto (con su sesión en `session`). Las rechazadas (✕)
    nunca. `rows` = {id de sesión: filas de `selection.photo_rows`} si ya están leídas."""
    out = []
    for s in doc["sessions"]:
        full = dict(s, out=PS.out_dir(s))        # una vez por sesión: buscarla lista la carpeta entera
        for r in (rows or {}).get(s["id"]) or SEL.photo_rows(s):
            m = r["marks"]
            if m["flag"] == -1:
                continue
            if {"picked": m["flag"] == 1, "stars3": m["rating"] >= 3, "client": m["client"]}.get(scope, False):
                out.append(dict(r, session=full))
    return out


# ------------------------------------------------------------------ el acabado de cada foto
def _mtime(p: str) -> float:
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def _developed(settings: dict | None) -> bool:
    """¿Hay revelado de Studio de verdad, o el archivo solo guarda la valoración?"""
    import studio_engine as SE
    skip = {*RT.MARK_KEYS, "ws"}
    return any(k in SE.DEFAULTS and k not in skip and v != SE.DEFAULTS[k] for k, v in (settings or {}).items())


def finished(row: dict) -> tuple[str, str]:
    """(cómo, archivo) del mejor acabado: Edits > Studio > la entrega de Events > el revelado de partida. La entrega de
    Events vale por las de arriba si ya las lleva dentro (`_events_override`) y es más nueva."""
    import edits_engine as EE
    import engine as E
    import studio_engine as SE
    path = row["path"]
    folder = os.path.dirname(path)
    ent = E.delivery_path(PS.out_dir(row["session"]), row.get("stem") or os.path.splitext(row["name"])[0], "max", False,
                          ["max"])
    t = _mtime(ent)
    doc = EE.load(folder, path)
    if EE.has_edits(doc):
        if t and doc.get("_events_override") and t >= _mtime(EE.doc_path(folder, path)):
            return "events", ent
        return "edits", path
    st = SE.load(folder, path)
    if _developed(st):
        if t and st.get("_events_override") and t >= _mtime(SE.settings_file(folder, path)):
            return "events", ent
        return "studio", path
    return ("events", ent) if t else ("base", path)


def render(row: dict, dest: str, long_side: int | None = None, quality: int = 95) -> str:
    """La foto acabada en `dest` (JPG). Devuelve cómo (`HOW`)."""
    import cv2
    import edits_engine as EE
    import engine as E
    import studio_engine as SE
    how, src = finished(row)
    path = row["path"]
    folder = os.path.dirname(path)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if how == "edits":
        img, alpha = EE.render_final(folder, path, EE.load(folder, path), long_side)
        if alpha is not None:                                      # un JPG no lleva transparencia: sobre blanco
            img = img[..., :3] * alpha[..., None] + (1 - alpha[..., None])
        E._save(img.clip(0, 1), dest, quality)
    elif how in ("studio", "base"):
        SE.export(path, SE.load(folder, path) or dict(SE.DEFAULTS), dest, quality=quality, long_side=long_side)
    else:
        a = _read(src)
        if long_side and max(a.shape[:2]) > long_side:
            f = long_side / max(a.shape[:2])
            _write(cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), dest, quality)
        else:
            shutil.copyfile(src, dest)
    return how


def _read(path: str):
    """RGB uint8 ya girado según su orientación."""
    import numpy as np
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        return np.array(ImageOps.exif_transpose(im).convert("RGB"))


def _write(rgb, dest: str, quality: int) -> None:
    """JPG sRGB sin metadatos (ni la cámara ni el sitio de la foto)."""
    import engine as E
    E._save(rgb.astype("float32") / 255.0, dest, quality)


# ------------------------------------------------------------------ recortar para un perfil
def crop_box(w: int, h: int, ratio: tuple[int, int] | None, face=None, head: float = 0.0) -> tuple[int, int, int, int]:
    """Recorte (x0, y0, x1, y1) de la proporción pedida. Con `face` = (x, y, ancho, alto) queda dentro y a la altura de
    los ojos (tercio alto); con `head`, la cara ocupa esa parte del alto. Nunca se sale de la foto."""
    if not ratio:
        return 0, 0, w, h
    r = ratio[0] / ratio[1]
    ch = min(h, w / r)                                               # el mayor que cabe
    if face is not None and head:
        ch = min(ch, max(face[3] / head, face[3] * 1.2, face[2] * 1.2 / r))
    cw = ch * r
    if face is not None:
        cx, cy = face[0] + face[2] / 2, face[1] + face[3] / 2
        x0, y0 = cx - cw / 2, cy - ch * 0.42
    else:
        x0, y0 = (w - cw) / 2, (h - ch) * 0.35                        # sin cara: centrado y algo alto
    x0, y0 = min(max(0.0, x0), w - cw), min(max(0.0, y0), h - ch)
    return int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch))


def find_face(rgb) -> tuple | None:
    """La caja que encierra las caras (YuNet, detección local; no reconoce a nadie). None si no hay."""
    import engine as E
    try:
        f = E.faces_raw_shared(rgb)
    except Exception:  # noqa: BLE001 - sin detector: recorte centrado
        return None
    if f is None or not len(f):
        return None
    big = [x for x in f if x[2] >= 0.45 * max(y[2] for y in f)]      # las pequeñas del fondo no cuentan
    x0, y0 = min(x[0] for x in big), min(x[1] for x in big)
    x1, y1 = max(x[0] + x[2] for x in big), max(x[1] + x[3] for x in big)
    return float(x0), float(y0), float(x1 - x0), float(y1 - y0)


def fit(rgb, spec: dict, face=None):
    """La foto con la medida del perfil: (imagen, aviso). Nunca se amplía."""
    import cv2
    h, w = rgb.shape[:2]
    box = spec.get("box")
    if box and spec.get("turn") and w > h:
        box = [max(box), min(box)]
    x0, y0, x1, y1 = crop_box(w, h, tuple(box) if box and spec.get("ratio") else None, face, spec.get("head", 0.0))
    out = rgb[y0:y1, x0:x1]
    ch, cw = out.shape[:2]
    lim = max(box) if box else spec.get("long_px") or 0
    note = ""
    if lim and max(ch, cw) > lim:
        size = tuple(box) if box and spec.get("ratio") else (round(cw * lim / max(ch, cw)), round(ch * lim / max(ch, cw)))
        out = cv2.resize(out, size, interpolation=cv2.INTER_AREA)
    elif box and max(ch, cw) < lim * 0.98:
        note = f"sale a {cw} × {ch} px: la foto no da para los {box[0]} × {box[1]} px del perfil"
    return out, note


# ------------------------------------------------------------------ perfiles y permisos
def profile_state(doc: dict, pid: str, today: str = "") -> tuple[bool, str]:
    """(puede salir, por qué no) de un perfil en este proyecto."""
    spec = RP.EXPORTS.get(pid)
    if spec is None:
        return False, "Ese perfil no existe."
    return RM.consent_ok(doc, spec.get("use", ""), today)


def profiles_for(doc: dict, profile: dict | None = None) -> list[dict]:
    """Los perfiles de foto, primero los del tipo de retrato: [{id, name, size, use, ok, why, suggested}]."""
    first = [p for p in (profile or {}).get("exports", []) if p in RP.EXPORTS]
    out = []
    for pid in ["full", *first, *(p for p in RP.EXPORTS if p not in first and p != "full")]:
        spec = RP.EXPORTS[pid]
        if spec.get("design"):                 # la comp card es un diseño de Graphics (`portrait.compcard`)
            continue
        ok, why = profile_state(doc, pid)
        size = (f"{spec['box'][0]} × {spec['box'][1]} px" if spec.get("box") else
                f"{spec['long_px']} px" if spec.get("long_px") else "a su tamaño")
        out.append({"id": pid, "name": spec["name"], "size": size, "use": RM.CONSENT_USES.get(spec["use"], ""),
                    "ok": ok, "why": why, "suggested": pid in first or pid == "full"})
    return out


def _clean_name(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", s).strip(" .")[:80]


def file_name(doc: dict, pid: str, n: int) -> str:
    who = _clean_name(doc["client"]["name"] or doc["name"]) or "Retrato"
    return _clean_name(RP.EXPORTS[pid]["file"].replace("{cliente}", who).replace("{n}", f"{n:02d}")) + ".jpg"


# ------------------------------------------------------------------ exportar la entrega
def _known(doc: dict) -> dict:
    """{ruta normalizada: ficha} de lo que ya hizo esta entrega."""
    return {os.path.normcase(f["path"]): f for d in doc["deliveries"] for f in d.get("files") or []}


def same_file(f: dict) -> bool:
    """El archivo sigue siendo el que se generó (nadie lo cambió ni puso otro en su sitio)."""
    try:
        st = os.stat(f["path"])
    except OSError:
        return False
    return st.st_size == f.get("size") and abs(st.st_mtime - (f.get("mtime") or 0)) < 2


def _free(path: str, known: dict, source: str, taken: set) -> str:
    """Una ruta donde escribir sin pisar nada: la misma si la hizo esta entrega para la misma foto y sigue intacta."""
    base, ext = os.path.splitext(path)
    n = 1
    while True:
        p = path if n == 1 else f"{base}-{n}{ext}"
        k = os.path.normcase(p)
        old = known.get(k)
        if k not in taken and (not os.path.exists(p) or old and old.get("source") == source and same_file(old)):
            return p
        n += 1


def export(doc: dict, rows: list[dict], profiles: list[str], progress=None, cancel=lambda: False,
           faces=find_face) -> dict:
    """Escribe los archivos de la entrega. {files: [ficha], out: [(perfil, motivo)], notes, errors, cancelled}. Un
    perfil sin permiso vigente no sale; una foto que falla no para las demás. No toca el proyecto: `record` lo apunta."""
    import free_export as FE
    ok, out = [], []
    for pid in dict.fromkeys(profiles):
        good, why = profile_state(doc, pid)
        if RP.EXPORTS.get(pid, {}).get("design"):
            good, why = False, "La comp card se hace en su apartado."
        (ok.append(pid) if good else out.append((RP.EXPORTS.get(pid, {}).get("name", pid), why)))
    res = {"files": [], "out": out, "notes": [], "errors": [], "cancelled": False, "profiles": ok}
    if not ok or not rows:
        return res
    known, taken, base = _known(doc), set(), 0
    use_ai = RM.ai_allowed(doc)                 # localizar la cara es IA local: en lo sensible, con su permiso
    tmp = tempfile.mkdtemp(prefix="pf_retrato_")
    total = len(rows) * len(ok)
    try:
        for i, r in enumerate(rows):
            if cancel():
                res["cancelled"] = True
                break
            try:
                full = os.path.join(tmp, "foto.jpg")
                how = render(r, full, quality=97)
                base += how == "base"
                rgb = face = None
                for j, pid in enumerate(ok):
                    spec = RP.EXPORTS[pid]
                    dest = _free(os.path.join(PS.out_dir(r["session"]), OUT_DIR, _clean_name(spec["name"]),
                                              file_name(doc, pid, i + 1)), known, r["path"], taken)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    if rgb is None:
                        rgb = _read(full)
                        face = faces(rgb) if use_ai and any(RP.EXPORTS[p].get("ratio") for p in ok) else None
                    img, note = fit(rgb, spec, face)
                    _write(img, dest, 95)
                    FE.finish("studio", [dest])                 # versión gratuita, como lo demás que se exporta
                    if note:
                        res["notes"].append(f"{os.path.basename(dest)}: {note}.")
                    st = os.stat(dest)
                    taken.add(os.path.normcase(dest))
                    res["files"].append({"path": dest, "source": r["path"], "profile": pid, "size": st.st_size,
                                         "mtime": st.st_mtime, "how": how})
                    if progress:
                        progress(i * len(ok) + j + 1, total)
            except Exception as e:  # noqa: BLE001 - una foto rota no tumba la entrega
                res["errors"].append((r["name"], f"{type(e).__name__}: {e}"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if base:
        res["notes"].insert(0, BASE_NOTE.format(n=base))
    return res


def record(doc: dict, res: dict, ref: str = "", url: str = "") -> dict | None:
    """Apunta en el proyecto lo que se ha escrito (y dónde se compartió). Los archivos que se rehicieron cambian de
    ficha: cada uno está una sola vez."""
    if not res["files"]:
        return None
    new = {os.path.normcase(f["path"]) for f in res["files"]}
    for d in doc["deliveries"]:
        d["files"] = [f for f in d.get("files") or [] if os.path.normcase(f["path"]) not in new]
    doc["deliveries"] = [d for d in doc["deliveries"] if d["files"] or d.get("ref")]
    e = {"id": RM.new_id("e"), "at": time.time(), "profiles": list(res["profiles"]), "files": list(res["files"]),
         "uses": sorted({RP.EXPORTS[p]["use"] for p in res["profiles"] if RP.EXPORTS[p]["use"]}), "ref": ref, "url": url}
    doc["deliveries"].append(e)
    RM.log(doc, "delivery", f"{len(res['files'])} archivos: " +
           ", ".join(RP.EXPORTS[p]["name"] for p in res["profiles"]) + (" · compartida por Drive" if ref else
                                                                        " · en una carpeta"))
    return e


def delivery_ref(doc: dict) -> str:
    return f"{doc['id']}:entrega"


def gallery_ref(doc: dict) -> str:
    return f"{doc['id']}:galeria"


def private_ref(doc: dict) -> str:
    return f"{doc['id']}-privada"


def publish_delivery(drive, cfg: str, doc: dict, entry: dict, title: str = "", days="default", comments: bool = True,
                     progress=None) -> dict:
    """Sube a Drive los archivos de una entrega ya exportada, sin marca y a su tamaño (tipo «Entrega», 90 días). Vuelve
    a comprobar los permisos; lo de una entrega anterior que ya no va se quita del enlace."""
    from collab.transport import module_share as MS
    if doc["privacy"]["sensitive"]:
        raise NotAllowed(SENSITIVE_DRIVE)
    bad = [w for ok, w in (profile_state(doc, p) for p in entry["profiles"]) if not ok]
    if bad:
        raise NotAllowed(list(dict.fromkeys(bad)))
    items = [MS.Item(f["path"], os.path.basename(f["path"]), key=f["profile"], source=f["source"], final=True)
             for f in entry["files"]]
    changed = [f for f in entry["files"] if not same_file(f)]
    if changed:
        raise NotAllowed("Estos archivos han cambiado o ya no están: " +
                         ", ".join(os.path.basename(f["path"]) for f in changed) + ". Vuelve a preparar la entrega.")
    title = title or doc["name"]
    ref = delivery_ref(doc)
    out = MS.publish(drive, cfg, MODULE, ref, title, items, kind="delivery", profile="delivery", days=days,
                     comments=comments, progress=progress, prune=True)
    for d in doc["deliveries"]:                                  # un solo enlace de entrega por proyecto
        if d.get("ref") == ref:
            d["ref"], d["url"] = "", ""
    entry["ref"], entry["url"] = ref, out["url"]
    doc["status"] = "delivered"
    RM.log(doc, "share", f"Entrega final por Drive: {len(items) - len(out['out'])} archivos")
    return out


# ------------------------------------------------------------------ galería para elegir
def gallery_people(doc: dict) -> list[dict]:
    """A quién se manda por correo de partida: el cliente, si tiene correo."""
    from collab.transport import person_share as PSH
    c = doc["client"]
    return [{"id": "cliente", "name": c["name"] or c["email"], "email": c["email"]}] \
        if PSH.valid_email(c["email"]) else []


def plan_gallery(cfg: str, doc: dict, rows: list[dict]) -> dict:
    """Lo que saldría en la galería, sin tocar nada: {rows, out: [(foto, motivo)], notes, sensitive}."""
    from collab.transport import module_share as MS
    plan = MS.plan(cfg, [MS.Item(r["path"], r["name"], source=r["path"]) for r in rows])
    ok = {i.path for i in plan["ok"]}
    keep = [r for r in rows if r["path"] in ok]
    notes = list(plan["notes"])
    base = sum(1 for r in keep if finished(r)[0] == "base")
    if base:
        notes.append(BASE_NOTE.format(n=base))
    return {"rows": keep, "out": plan["out"], "notes": notes, "sensitive": doc["privacy"]["sensitive"]}


def publish_gallery(drive, cfg: str, doc: dict, rows: list[dict], title: str = "", profile: str = "",
                    days="default", people: list[dict] | None = None, message: str = "", progress=None,
                    cancel=lambda: False) -> dict:
    """Manda (o pone al día) la galería. Con sesión sensible, por correo a `people`; si no, con enlace. Lo que ya no va
    se quita de lo compartido antes de subir nada."""
    from collab.transport import module_share as MS
    from collab.transport import person_share as PSH
    plan = plan_gallery(cfg, doc, rows)
    if not plan["rows"]:
        raise NotAllowed([f"{n}: {w}" for n, w in plan["out"]] or "No hay fotos elegidas que enviar.")
    title = title or doc["name"]
    sensitive = plan["sensitive"]
    if sensitive:
        people = gallery_people(doc) if people is None else people
        if not [p for p in people if PSH.valid_email(p.get("email", ""))]:
            raise NotAllowed("Es una sesión sensible: solo se envía por correo a personas concretas. Pon el correo del "
                             "cliente.")
        _close_open_links(cfg, doc, drive)                       # si antes se compartió con enlace, se cierra
    tmp = tempfile.mkdtemp(prefix="pf_retrato_")
    try:
        imgs = []
        for i, r in enumerate(plan["rows"]):
            if cancel():
                raise NotAllowed("Cancelado: no se ha enviado nada.")
            p = os.path.join(tmp, f"{i:04d}.jpg")
            render(r, p, GALLERY_PX, 92)
            imgs.append((r, p))
            if progress:
                progress(i + 1, 2 * len(plan["rows"]))
        step = (lambda a, b, *_: progress(b + a, 2 * b)) if progress else None
        if sensitive:
            ref, kind = private_ref(doc), "private"
            out = PSH.publish(drive, cfg, MODULE, ref, title, people,
                              [{"source": r["path"], "image": p, "label": f"Foto {i + 1:02d}"}
                               for i, (r, p) in enumerate(imgs)], profile, days, message, progress=step)
            who = ", ".join(out["people"])
        else:
            ref, kind = gallery_ref(doc), "gallery"
            out = MS.publish(drive, cfg, MODULE, ref, title,
                             [MS.Item(p, r["name"], source=r["path"]) for r, p in imgs], kind="gallery",
                             profile=profile, days=days, progress=step, prune=True, studio=doc["photographer"])
            who = "quien tenga el enlace"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    e = {"id": RM.new_id("g"), "at": time.time(), "ref": ref, "kind": kind, "link": out["link"],
         "url": out.get("url", ""), "title": title, "photos": [r["path"] for r, _ in imgs],
         "people": out.get("people", []), "views": out.get("views", [])}
    doc["galleries"] = [g for g in doc["galleries"] if g.get("ref") != ref] + [e]
    if doc["status"] in ("planned", "shot"):
        doc["status"] = "selection"
    RM.log(doc, "share", f"Galería de {len(imgs)} fotos para {who}")
    out["out"] = plan["out"]
    out["notes"] = plan["notes"]
    return out


def _close_open_links(cfg: str, doc: dict, drive) -> int:
    from collab.transport import drive as LD
    n = 0
    for rec in links(cfg, doc):
        if rec["kind"] != "private" and rec["revoked_at"] is None:
            ln = LD.Links.for_cfg(cfg)
            try:
                ln.take_down(rec, drive, "sesión sensible")
            finally:
                ln.close()
            RM.log(doc, "unshare", f"Se cierra el enlace abierto «{rec['title']}»: la sesión es sensible")
            n += 1
    return n


# ------------------------------------------------------------------ lo compartido y lo que contesta el cliente
def _db(cfg: str) -> bool:
    return os.path.isfile(os.path.join(cfg, "colaboracion", "colab.db"))


def links(cfg: str, doc: dict) -> list[dict]:
    """Los enlaces de este proyecto con su estado (`status`). Mirar no crea nada."""
    from collab.transport import drive as LD
    if not _db(cfg):
        return []
    ln = LD.Links.for_cfg(cfg)
    try:
        recs = [ln.find(MODULE, ref) for ref in (gallery_ref(doc), private_ref(doc), delivery_ref(doc))]
    finally:
        ln.close()
    return [dict(r, status=LD.status(r)) for r in recs if r]


def answers(cfg: str, doc: dict, states=None) -> list[dict]:
    """Lo que ha escrito el cliente en lo de este proyecto y está por decidir (propuestas de la bandeja)."""
    from collab import inbox as IB
    ids = {r["id"] for r in links(cfg, doc)}
    if not ids:
        return []
    box = IB.Inbox.for_cfg(cfg)
    try:
        return [it for it in box.items(states or IB.OPEN, origin=MODULE) if it["link_id"] in ids]
    finally:
        box.close()


def confirm(cfg: str, iid: str, action: str | None = None) -> dict:
    """Confirma una propuesta del cliente con la bandeja («elegida» → `ratings.client` de la foto original)."""
    from collab import inbox as IB
    box = IB.Inbox.for_cfg(cfg)
    try:
        return box.confirm(iid, action)
    finally:
        box.close()


def confirm_chosen(cfg: str, doc: dict) -> int:
    """Confirma de una vez todas las que el texto del cliente dice que elige; lo dudoso se queda por decidir."""
    from collab import inbox as IB
    todo = [it["id"] for it in answers(cfg, doc) if it["suggestion"] == IB.SELECT and it["path"]]
    for iid in todo:
        confirm(cfg, iid)
    return len(todo)

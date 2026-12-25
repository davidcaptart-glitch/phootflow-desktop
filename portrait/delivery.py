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
import shutil
import time

import temporales
import portrait.model as RM
import portrait.profiles as RP
import portrait.selection as SEL
from workspaces import photo_delivery as FD
from workspaces import photo_sessions as PS
from workspaces.photo_delivery import (BASE_NOTE, HOW, NotAllowed, _clean_name, _db, _free, _read, _write,  # noqa: F401
                                       crop_box, find_face, finished, fit, render, same_file)

MODULE = "portrait"
OUT_DIR = "Entrega de retrato"
GALLERY_PX = 2048
SCOPES = {"picked": "Las elegidas (⚑)", "stars3": "3 estrellas o más", "client": "Las que eligió el cliente"}
SENSITIVE_DRIVE = ("Es una sesión sensible: por Drive solo sale con marca y a personas concretas, por correo. La entrega "
                   "final se guarda en una carpeta de este equipo.")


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


def _names(doc: dict, rows: list[dict], profiles: list[str]) -> dict:
    """{(foto, perfil): nombre}. Al repetir la entrega cada foto conserva su número, aunque ahora haya más o menos; las
    nuevas toman los que siguen."""
    import re
    old: dict = {}
    for f in _known(doc).values():
        spec = RP.EXPORTS.get(f.get("profile")) or {}
        if f.get("profile") in profiles and spec.get("file"):
            m = re.fullmatch(re.escape(file_name(doc, f["profile"], 0)[:-6]) + r"(\d+)",     # acaba en «00.jpg»
                             os.path.splitext(os.path.basename(f["path"]))[0])
            if m:
                old[f.get("source"), f["profile"], os.path.normcase(os.path.dirname(f["path"]))] = int(m[1])
    out = {}
    for pid in profiles:
        dirs = {r["path"]: os.path.normcase(os.path.join(PS.out_dir(r["session"]), OUT_DIR,
                                                         _clean_name(RP.EXPORTS[pid]["name"]))) for r in rows}
        used = {n for (_s, p, _d), n in old.items() if p == pid}
        n = 0
        for r in rows:
            k = old.get((r["path"], pid, dirs[r["path"]]))
            if k is None:
                n += 1
                while n in used:
                    n += 1
                k = n
            out[r["path"], pid] = file_name(doc, pid, k)
    return out


def leftovers(doc: dict, res: dict) -> list[str]:
    """Archivos de entregas anteriores, en las mismas medidas, que en esta ya no van y siguen tal cual en la carpeta."""
    if res["cancelled"] or res["errors"] or not res["files"]:
        return []
    now = {os.path.normcase(f["path"]) for f in res["files"]}
    return [f["path"] for k, f in _known(doc).items() if k not in now and f.get("profile") in res["profiles"] and same_file(f)]


def edited(entry: dict | None, doc: dict) -> list[str]:
    """Nombres de las fotos que se han editado después de enviarlas o entregarlas."""
    sigs = (entry or {}).get("sigs") or {}
    full = [dict(s, out=PS.out_dir(s)) for s in doc["sessions"] if os.path.isdir(s["folder"])]
    out = []
    for p, sig in sigs.items():
        s = next((s for s in full if os.path.normcase(os.path.dirname(p)) == os.path.normcase(s["folder"])), None)
        if s is None or not os.path.isfile(p):
            continue
        r = {"path": p, "name": os.path.basename(p), "stem": _stem(s, p), "session": s}
        if FD.signature(r) != sig:
            out.append(r["name"])
    return out


def _stem(s: dict, path: str) -> str:
    import engine as E
    if "stems" not in s:
        s["stems"] = {os.path.normcase(ph.path): ph.name for ph in E.list_photos(s["folder"])}
    return s["stems"].get(os.path.normcase(path)) or os.path.splitext(os.path.basename(path))[0]


def rejected(entry: dict | None) -> list[str]:
    """Nombres de las fotos enviadas o entregadas que después has rechazado (✕)."""
    import ratings as RT
    ps = (entry or {}).get("photos") or list(dict.fromkeys(f.get("source") or "" for f in (entry or {}).get("files") or []))
    return [os.path.basename(p) for p in ps if p and os.path.isfile(p) and RT.read(p)["flag"] == -1]


def exposed(cfg: str, doc: dict) -> list[str]:
    """Lo que sigue abierto y hoy no podría salir (permiso retirado o caducado), en frases. Solo mira."""
    from portrait import privacy as PV
    out = []
    for r in PV.shared(cfg, doc):
        bad = [w for ok, w in (RM.consent_ok(doc, u) for u in r["uses"]) if not ok]
        if bad:
            out.append(f"«{r['title']}» sigue abierto en Drive. " + " ".join(bad))
    return out


def file_name(doc: dict, pid: str, n: int) -> str:
    who = _clean_name(doc["client"]["name"] or doc["name"]) or "Retrato"
    return _clean_name(RP.EXPORTS[pid]["file"].replace("{cliente}", who).replace("{n}", f"{n:02d}")) + ".jpg"


# ------------------------------------------------------------------ exportar la entrega
def _known(doc: dict) -> dict:
    """{ruta normalizada: ficha} de lo que ya hizo esta entrega."""
    return {os.path.normcase(f["path"]): f for d in doc["deliveries"] for f in d.get("files") or []}


def export(doc: dict, rows: list[dict], profiles: list[str], progress=None, cancel=lambda: False,
           faces=find_face) -> dict:
    """Escribe los archivos de la entrega. {files: [ficha], out: [(perfil, motivo)], notes, errors, cancelled}. Un
    perfil sin permiso vigente no sale; una foto que falla no para las demás. No toca el proyecto: `record` lo apunta."""
    ok, out = [], []
    for pid in dict.fromkeys(profiles):
        good, why = profile_state(doc, pid)
        if RP.EXPORTS.get(pid, {}).get("design"):
            good, why = False, "La comp card se hace en su apartado."
        (ok.append(pid) if good else out.append((RP.EXPORTS.get(pid, {}).get("name", pid), why)))
    res = {"files": [], "out": out, "notes": [], "errors": [], "cancelled": False, "profiles": ok}
    if RM.lost(doc):
        raise NotAllowed(RM.lost_text(doc))
    if not ok or not rows:
        return res
    names = _names(doc, rows, ok)
    sigs = {r["path"]: FD.signature(r) for r in rows}             # la de antes de revelar: si cambia mientras, se dirá
    done = FD.write_files(
        rows, {pid: RP.EXPORTS[pid] for pid in ok},
        lambda r, i, pid: os.path.join(PS.out_dir(r["session"]), OUT_DIR, _clean_name(RP.EXPORTS[pid]["name"]),
                                       names[r["path"], pid]),
        _known(doc), faces if RM.ai_allowed(doc) else None,     # localizar la cara es IA local: en lo sensible, con permiso
        progress, cancel)
    here = {f["source"] for f in done["files"]}
    return dict(res, sigs={p: v for p, v in sigs.items() if p in here}, **done)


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
         "sigs": dict(res.get("sigs") or {}), "scope": res.get("scope") or "",
         "uses": sorted({RP.EXPORTS[p]["use"] for p in res["profiles"] if RP.EXPORTS[p]["use"]}), "ref": ref, "url": url}
    doc["deliveries"].append(e)
    RM.log(doc, "delivery", RM.count(len(res["files"]), "archivo") + ": " +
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
    plan = MS.plan(cfg, [MS.Item(r["path"], r["name"], source=r["path"]) for r in rows], own="portrait")
    ok = {i.path for i in plan["ok"]}
    keep = [r for r in rows if r["path"] in ok]
    notes = [t.replace("sin ficha en LIBRARY: no se sabe quién sale. Revísalo antes de enviar el enlace.",
                       "todavía no están en LIBRARY: míralas antes por si sale alguien más que tu cliente.")
             for t in plan["notes"]]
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
    if RM.lost(doc):                                              # sin esas fotos se quitarían del enlace
        raise NotAllowed(RM.lost_text(doc))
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
    tmp = temporales.carpeta("pf_retrato_")
    try:
        imgs, sigs = [], {}
        for i, r in enumerate(plan["rows"]):
            if cancel():
                raise NotAllowed("Cancelado: no se ha enviado nada.")
            p = os.path.join(tmp, f"{i:04d}.jpg")
            sigs[r["path"]] = FD.signature(r)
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
         "url": out.get("url", ""), "title": title, "photos": [r["path"] for r, _ in imgs], "sigs": sigs,
         "people": out.get("people", []), "views": out.get("views", [])}
    doc["galleries"] = [g for g in doc["galleries"] if g.get("ref") != ref] + [e]
    if doc["status"] in ("planned", "shot"):
        doc["status"] = "selection"
    RM.log(doc, "share", f"Galería de {RM.count(len(imgs), 'foto')} para {who}")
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


def moved(cfg: str, old: str, new: str) -> int:
    """Lo ya enviado y lo que contestó el cliente siguen siendo de las mismas fotos, ahora en `new`."""
    return FD.moved(cfg, old, new)


# ------------------------------------------------------------------ lo compartido y lo que contesta el cliente
def links(cfg: str, doc: dict) -> list[dict]:
    """Los enlaces de este proyecto con su estado (`status`). Mirar no crea nada."""
    return FD.links(cfg, MODULE, (gallery_ref(doc), private_ref(doc), delivery_ref(doc)))


def answers(cfg: str, doc: dict, states=None) -> list[dict]:
    """Lo que ha escrito el cliente en lo de este proyecto y está por decidir (propuestas de la bandeja)."""
    return FD.answers(cfg, MODULE, [r["id"] for r in links(cfg, doc)], states)


confirm = FD.decide          # («elegida» → `ratings.client` de la foto original)


def confirm_chosen(cfg: str, doc: dict) -> int:
    """Confirma de una vez todas las que el texto del cliente dice que elige; lo dudoso se queda por decidir."""
    return FD.confirm_chosen(cfg, answers(cfg, doc))

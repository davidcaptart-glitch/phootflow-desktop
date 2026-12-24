"""Galería por correo: fotos para personas concretas, sin enlace abierto (sin Qt). Para lo sensible.

Es la misma publicación que las propuestas (`proposal_drive.publish`: una carpeta por persona, acceso por su correo,
retirar primero, permisos reales comprobados, vista reducida con marca), con su propio registro: aquí no hay ramas ni
elección de una alternativa, solo fotos que se pueden comentar.

- Registro: `<cfg>/colaboracion/por_correo/<id>.json` = {id, origin, title, people [{id, name, email}], items
  [{branch, label, source, image_sha}], message, status, drive, files}. Nunca guarda imágenes: la de cada foto se hace
  al enviar en una carpeta temporal (`cache_dir`) y se borra al acabar.
- **Siempre con marca**: un perfil sin marca se rechaza (`NoMark`). El de por defecto es «Máxima», con el nombre de cada
  invitado.
- En «Enlaces compartidos» es «Galería por correo» (tipo «private», 30 días). Caducar o quitarla a mano llama a
  `revoke_link`: quita el permiso de cada persona y lo comprueba, nunca el `unshare` del enlace.
- Los comentarios llegan a la bandeja como los de «Compartir…» (`drive_inbox.from_module`): `publish` apunta qué
  archivo de Drive es cada foto original.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time

import temporales
from collab import model as M
from collab.transport import drive as LD
from collab.transport import drive_people as DP
from collab.transport import proposal_drive as PD

KIND = "private"
PROFILE = "maximum"
_ID = re.compile(r"^[A-Za-z0-9_-]{3,60}$")
_MAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class NoMark(ValueError):
    """Lo que se comparte por correo va siempre con marca."""


def valid_email(v: str) -> bool:
    return bool(_MAIL.match((v or "").strip()))


def default_dir(cfg: str) -> str:
    return os.path.join(cfg, "colaboracion", "por_correo")


class PersonShares:
    """El `props` que espera `proposal_drive`: `get`, `save`, `recheck` y los atributos que lo distinguen."""
    kind = KIND
    suffix = "Galería privada"
    retired = "PhootFlow · retirado de galerías privadas"
    tag = "pf_private"

    def __init__(self, cfg: str, origin: str = "", cache_dir: str | None = None):
        self.cfg = cfg
        self.origin = origin
        self.cache_dir = cache_dir

    def path(self, rid: str) -> str:
        if not _ID.match(rid or ""):
            raise ValueError("Galería desconocida.")
        return os.path.join(default_dir(self.cfg), rid + ".json")

    def exists(self, rid: str) -> bool:
        return os.path.isfile(self.path(rid))

    def get(self, rid: str) -> dict:
        try:
            with open(self.path(rid), encoding="utf-8") as f:
                p = json.load(f)
        except (OSError, ValueError):
            raise M.CollabError("Esa galería no existe.") from None
        self.origin = self.origin or p.get("origin", "")
        return p

    def save(self, p: dict) -> None:
        path = self.path(p["id"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
        os.replace(path + ".part", path)

    def recheck(self, rid: str) -> dict:
        """Antes de tocar Drive: lo que LIBRARY ya no deja salir para el envío."""
        from collab.transport import module_share as MS
        p = self.get(rid)
        plan = MS.plan(self.cfg, [MS.Item(it["source"], it["label"], source=it["source"]) for it in p["items"]],
                       own=self.origin)
        if plan["out"]:
            raise DP.Blocked("No se envía: " + "; ".join(f"{n}: {w}" for n, w in plan["out"]))
        return {"warnings": plan["notes"]}


def publish(drive, cfg: str, origin: str, rid: str, title: str, people: list[dict], items: list[dict],
            profile: str = "", days="default", message: str = "", notify: bool = True, progress=None) -> dict:
    """Envía o pone al día la galería `rid`. `people` = [{id, name, email}]; `items` = [{source, image, label}], con
    `image` ya hecha (se reduce y se marca aquí; ni ella ni la vista marcada se guardan en el equipo)."""
    from collab.transport import drive_inbox as DI
    from collab.transport import protection_prefs as PPF
    from protection import profiles as PP
    prof = PP.get(profile or PROFILE, cfg)
    if not PPF.marked(prof):
        raise NoMark("Lo sensible sale siempre con marca de agua: elige otro perfil.")
    people = [dict(id=str(p["id"]), name=(p.get("name") or p["email"]).strip(), email=p["email"].strip())
              for p in people if valid_email(p.get("email", ""))]
    if not people:
        raise ValueError("Falta el correo de al menos una persona.")
    if not items:
        raise ValueError("No hay fotos que enviar.")
    items, out = _without_no(cfg, items, origin)   # una foto que pasó a «no»: fuera de la lista, y por eso fuera
    if not items:                                  # de la carpeta de cada persona (se retira comprobado al enviar)
        n = remove_sources(drive, cfg, rid, [s for s, _n, _w in out]) if PersonShares(cfg).exists(rid) else 0
        raise ValueError("No queda nada que enviar: " + "; ".join(f"{n_}: {w}" for _s, n_, w in out)
                         + (f". Ya no se ve en la carpeta de cada persona ({n} archivo(s) sacados)." if n else ""))
    tmp = temporales.carpeta("pf_privada_")
    ps = PersonShares(cfg, origin, cache_dir=tmp)
    try:
        p = ps.get(rid) if ps.exists(rid) else {"id": rid, "created": time.time(), "status": "draft"}
        from protection.renditions import _sha256
        p.update(origin=origin, title=title, people=people, message=message,
                 items=[{"branch": os.path.normcase(os.path.abspath(i["source"])), "label": i["label"],
                         "source": os.path.abspath(i["source"]), "image": i["image"], "image_sha": _sha256(i["image"])}
                        for i in items])
        ps.save(p)
        try:
            stats = PD.publish(drive, ps, rid, profile=prof["id"], notify=notify, progress=progress)
        finally:
            p = ps.get(rid)                   # la imagen era temporal: que el registro no apunte a ella
            for it in p["items"]:
                it.pop("image", None)
            ps.save(p)
        links = LD.Links.for_cfg(cfg)
        try:
            src = {it["branch"]: it["source"] for it in p["items"]}
            DI._ready(links.st)
            with links.st.tx() as db:
                db.execute("delete from drive_file where link_id = ?", (stats["link"],))
            DI.record_files(links.st, stats["link"], [(fid, src[f["branch"]]) for fid, f in p["files"].items()
                                                      if f["branch"] in src])
        finally:
            links.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if days != "default":
        import share_core as SC
        SC.apply_expiry(cfg, origin, rid, days)
    stats["people"] = [x["email"] for x in people]
    stats["taken_out"] = [(n, w) for _s, n, w in out]      # lo que ya no sale (y, si se había enviado, se ha sacado)
    return stats


def _without_no(cfg: str, items: list[dict], own: str = "") -> tuple[list[dict], list[tuple[str, str, str]]]:
    """(lo que puede salir, [(original, nombre, motivo)] de lo que LIBRARY ya no deja salir). Lo que falta en el
    disco no se aparta aquí: lo dice `recheck`."""
    from collab.transport import module_share as MS
    plan = MS.plan(cfg, [MS.Item(i["source"], i.get("label") or os.path.basename(i["source"]), source=i["source"])
                         for i in items], own=own)
    why = dict(plan["out"])
    bad = {os.path.normcase(os.path.abspath(it.path)): it.name for it in plan["blocked"]}
    keep = [i for i in items if os.path.normcase(os.path.abspath(i["source"])) not in bad]
    out = [(os.path.abspath(i["source"]), bad[k], why.get(bad[k], ""))
           for i in items for k in [os.path.normcase(os.path.abspath(i["source"]))] if k in bad]
    return keep, out


def remove_sources(drive, cfg: str, rid: str, sources) -> int:
    """Saca esas fotos de la carpeta de cada persona, sin volver a enviar nada. Cuántos archivos; `Blocked` si alguno
    sigue a la vista."""
    ps = PersonShares(cfg)
    p = ps.get(rid)
    want = {os.path.normcase(os.path.abspath(s)) for s in sources}
    todo = [(g, br) for g in ((p.get("drive") or {}).get("people") or {}).values() for br in list(g.get("files") or {})
            if br in want]
    n, tries = 0, DP.Attempts()
    box = ((p.get("drive") or {}).get("retired") or drive.ensure_folder(ps.retired, "root")) if todo else ""
    if todo and DP.foreign_on(drive, box):
        raise DP.Blocked(f"La carpeta «{ps.retired}» está compartida: quita ese acceso en Drive.")
    links = LD.Links.for_cfg(cfg)
    try:
        for g, br in todo:
            x = g["files"][br]
            if tries.run(x["name"], DP.retire_file, drive, x["file_id"], box, g["folder"], x["name"]):
                del g["files"][br]
                (p.get("files") or {}).pop(x["file_id"], None)
                with links.st.tx() as db:
                    db.execute("delete from drive_file where file_id = ?", (x["file_id"],))
                n += 1
        if not tries.failed:
            p["items"] = [it for it in p["items"] if it["branch"] not in want]
        ps.save(p)
    finally:
        links.close()
    if tries.failed:
        raise DP.Blocked("No se ha podido quitar:\n" + "\n".join(tries.failed))
    return n


def revoke_link(cfg: str, drive, rid: str) -> int:
    """Para «Enlaces compartidos» y para caducar: quita el acceso a cada persona y comprueba que nadie más lo ve."""
    ps = PersonShares(cfg)
    n = PD.unpublish(drive, ps, rid)
    p = ps.get(rid)
    p.setdefault("drive", {})["closed"] = time.time()
    ps.save(p)
    return n

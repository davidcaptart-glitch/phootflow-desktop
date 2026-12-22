"""Publicar el portal de ENTITY HUB en Google Drive (COLLABORATION C5, sin Qt; D-14, D-16).

**NO CONECTAR A NINGUNA PANTALLA NI ACCIÓN** hasta que el coordinador revise el plan que lo rehace (22/12/2026):
la versión de abajo une el alcance por rol (un miembro puede ver lo de otro del mismo rol), comparte con enlace
abierto en vez de por correo, no deja fuera las fotos sin confirmar quién sale en entidades con menores y sube antes
de retirar. Pendiente de rehacer.

`Hub.portal_plan` dice qué entra y qué ve cada miembro. Drive no sabe de personas dentro de un enlace, así que el
portal se publica como **una carpeta por rol** dentro de una carpeta del portal:

    <título del portal>/
        <rol>/          ← lo que ven los miembros de ese rol (la unión de su alcance), con su propio enlace

Lo que Drive **no** permite y hay que decir en la interfaz (`LIMITS`):
- quien tenga el enlace de la carpeta de un rol ve todo lo de ese rol, aunque no sea miembro;
- no se puede limitar por persona dentro de un rol ni saber quién entra;
- comentar solo si el rol tiene permiso de comentar (enlace «commenter»); si no, solo ver.

Cada imagen se sube como **vista protegida** (`protection.renditions`, reducida y con marca, perfil del portal; el
original nunca sale). Lo que no es imagen no se sube y se dice. Publicar otra vez sube solo lo que cambió
(`update_content` en el mismo archivo: mismo enlace), manda a la papelera de Drive lo que ya no entra y quita el enlace
de los roles que se quedan sin nadie. Cada carpeta queda anotada en los enlaces de COLLABORATION (origen
`entity_hub`, tipo `portal`, sin caducidad automática: la del portal es a mano y solo avisa).

El estado de lo subido va en la configuración del portal del hub (`portal["drive"]`).
"""
from __future__ import annotations

import os

from collab.transport import drive as LD

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
LIMITS = ("En Drive el portal es una carpeta por rol: quien tenga el enlace de una carpeta ve todo lo de ese rol, "
          "aunque no sea miembro.",
          "Drive no deja limitar por persona dentro de un rol ni saber quién entra.",
          "Solo se suben vistas reducidas con marca de las imágenes; los originales nunca salen.")
COMMENT = "comment"


def folders(plan: dict) -> dict[str, dict]:
    """{rol: {items: [id de activo], people: [nombres], comment: bool}} a partir del plan del portal."""
    out: dict[str, dict] = {}
    for g in plan.get("grants") or []:
        f = out.setdefault(g["role"], {"items": set(), "people": [], "comment": False})
        f["items"] |= set(g.get("items") or [])
        f["people"].append(g.get("display", ""))
        f["comment"] = f["comment"] or COMMENT in (g.get("permissions") or [])
    for f in out.values():
        f["items"] = sorted(f["items"])
    return out


def publish(drive, hub, ref: str, parent: str = "root", profile: str | None = None, progress=None) -> dict:
    """Sube o pone al día el portal de la entidad. Devuelve {uploaded, updated, unchanged, removed, skipped,
    folders: {rol: enlace}, notes}."""
    from protection import profiles as PP
    from protection import renditions as RN
    plan = hub.portal_plan(ref)
    if not plan["enabled"]:
        raise ValueError("El portal de esta entidad está desactivado.")
    by_role = folders(plan)
    if not by_role:
        raise ValueError("Nadie del portal puede ver nada: añade miembros con su alcance.")
    cfg = hub.config(ref)
    st = dict((cfg["portal"].get("drive") or {}))
    st.setdefault("roles", {})
    prof = PP.get(profile or st.get("profile") or PP.DEFAULT, hub.cfg)
    cache = RN.default_dir(hub.cfg)
    stats = {"uploaded": 0, "updated": 0, "unchanged": 0, "removed": 0, "skipped": 0, "folders": {},
             "notes": list(plan.get("notes") or [])}
    if not st.get("root"):
        st["root"] = drive.ensure_folder(f"{plan['title']} · Portal", parent)
    links = LD.Links.for_cfg(hub.cfg)
    try:
        total = sum(len(f["items"]) for f in by_role.values())
        n = 0
        for role, f in by_role.items():
            label = hub.roles.get(role, {}).get("label", role)
            r = st["roles"].setdefault(role, {"files": {}})
            if not r.get("folder"):
                r["folder"] = drive.ensure_folder(label, st["root"])
            keep = set()
            for aid in f["items"]:
                n += 1
                a = hub.cat.asset(aid)
                if progress:
                    progress(n, total, a["name"] if a else aid)
                if not a or not a.get("path") or os.path.splitext(a["path"])[1].lower() not in IMAGE_EXT \
                        or not os.path.isfile(a["path"]):
                    stats["skipped"] += 1
                    continue
                v = RN.render(a["path"], prof, cache, fields={"studio": plan["title"], "project": label})
                keep.add(aid)
                old = r["files"].get(aid)
                if old and old.get("key") == v["key"]:
                    stats["unchanged"] += 1
                    continue
                if old and old.get("file_id"):
                    drive.update_content(old["file_id"], v["path"])
                    stats["updated"] += 1
                    fid = old["file_id"]
                else:
                    fid = drive.upload(v["path"], r["folder"])
                    stats["uploaded"] += 1
                r["files"][aid] = {"file_id": fid, "key": v["key"], "name": a["name"]}
            for aid in set(r["files"]) - keep:            # ya no entra: a la papelera de Drive (recuperable)
                drive.trash(r["files"].pop(aid)["file_id"])
                stats["removed"] += 1
            role_share = "commenter" if f["comment"] else "reader"
            if r.get("share") != role_share or not r.get("link"):
                r["link"] = drive.share_link(r["folder"], role_share)
                r["share"] = role_share
            links.record("entity_hub", f"{ref}#{role}", "portal", f"{plan['title']} · {label}", r["folder"],
                         r["link"], role=role_share, protection=prof["id"])
            stats["folders"][role] = r["link"]
        for role in set(st["roles"]) - set(by_role):       # roles sin nadie: fuera el enlace y lo subido
            r = st["roles"].pop(role)
            for x in r.get("files", {}).values():
                drive.trash(x["file_id"])
                stats["removed"] += 1
            if r.get("folder"):
                drive.unshare(r["folder"])
            old = links.find("entity_hub", f"{ref}#{role}")
            if old and old["revoked_at"] is None:
                links.mark_revoked(old["id"], "manual")
    finally:
        links.close()
    if stats["skipped"]:
        stats["notes"].append(f"{stats['skipped']} archivo(s) no son imágenes: no se suben al portal de Drive.")
    st["profile"] = prof["id"]
    cfg["portal"]["drive"] = st
    hub.save(cfg)
    hub._log(cfg, "portal.publish", ", ".join(f"{k} {v}" for k, v in stats.items() if isinstance(v, int) and v))
    hub.save(cfg)
    return stats


def unpublish(drive, hub, ref: str) -> int:
    """Quita el acceso público de todas las carpetas del portal (lo subido se queda en tu Drive)."""
    cfg = hub.config(ref)
    st = cfg["portal"].get("drive") or {}
    links = LD.Links.for_cfg(hub.cfg)
    n = 0
    try:
        for role, r in (st.get("roles") or {}).items():
            if r.get("folder"):
                n += drive.unshare(r["folder"]) or 0
            r.pop("link", None)
            r.pop("share", None)
            old = links.find("entity_hub", f"{ref}#{role}")
            if old and old["revoked_at"] is None:
                links.mark_revoked(old["id"], "manual")
    finally:
        links.close()
    cfg["portal"]["drive"] = st
    hub._log(cfg, "portal.unpublish", f"{n} permisos quitados")
    hub.save(cfg)
    return n

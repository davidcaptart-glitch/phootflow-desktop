"""Enviar una propuesta de alternativas (H4) por Google Drive y correo (sin Qt). Mismo transporte que el portal
(`drive_people`): **una carpeta por persona** (nadie ve a los demás ni sus comentarios), acceso por correo
(«commenter»: para poder decir cuál quiere), nunca «cualquiera con el enlace».

Orden (`publish`), como el portal:
1. **Retirar primero**: a quien ya no está o cambió de correo se le quita el acceso; las imágenes de alternativas que
   ya no están se sacan de lo compartido, se comprueba y van a la papelera. Un fallo no para lo demás; si hubo alguno
   no se sube nada (`Blocked`).
2. **Comprobar los permisos reales** de la carpeta de la propuesta y de cada persona.
3. Subir la **vista protegida** (perfil de protección, con marca, nunca el original) de la imagen fija de cada
   alternativa, con su nombre para el cliente («Propuesta 1.jpg»), y al final dar acceso a quien falta.
Volver a enviar no duplica carpetas, archivos ni permisos; un corte a medias se repite: lo subido y no apuntado se
reconoce por `appProperties` (`pf_proposal` = propuesta:rama). El estado va en la propuesta (`drive`, `files`)
tras cada paso.

Caducidad (D-124, como las revisiones): 30 días, aviso a 7, prorrogar o sin caducidad, en «Enlaces compartidos»
como tipo «Propuesta» (`collab.transport.drive.Links`, origen «history»). Al caducar o quitarlo a mano se llama a
`revoke_link` = `unpublish` (quita el permiso de cada persona y lo comprueba), nunca al `unshare` del enlace; si falla
la red queda «pendiente de quitar» y se reintenta. Caducar no retira la propuesta ni borra lo comentado; volver a
enviarla empieza otra caducidad.

`collect` trae los comentarios de cada imagen a la bandeja como propuestas (`Proposals.ingest`): la persona es la
dueña de la carpeta, la alternativa la de la imagen. Nada se decide solo (D-20).
"""
from __future__ import annotations

import time

from collab.transport import drive as LD
from collab.transport import drive_people as DP
from textos import claro

RETIRED = "PhootFlow · retirado de propuestas"
ORIGIN, KIND = "history", "proposal"           # en «Enlaces compartidos»
TAG = "pf_proposal"
# Quien publica por personas otra cosa (`person_share`) pone en su `props` los atributos `origin`, `kind`, `suffix`,
# `retired`, `tag`, `default_profile` y `cache_dir`; sin ellos, todo es como en las propuestas.
SHARE_NOTICE = ("Al enviar, Google mandará un correo a cada persona avisando de que has compartido con ella una "
                "carpeta de Drive. Para abrirla tendrá que entrar con una cuenta de Google de ese correo.")
LIMITS = ("Cada persona tiene su propia carpeta: no ve a las demás ni lo que comentan.",
          "Drive no dice quién entra ni cuándo.",
          "Solo se suben vistas reducidas con marca; los originales nunca salen.",
          "Lo que la persona escriba en Drive llega a tu bandeja como propuesta: cuenta solo cuando lo confirmas.")


def _who(p: dict) -> dict[str, dict]:
    return {x["id"]: x for x in p["people"] if x.get("email") and "@" in x["email"]}


def preview(p: dict) -> dict:
    """Lo que se enviaría, sin tocar Drive."""
    ok = _who(p)
    return {"people": [x["name"] for x in ok.values()],
            "left_out": [{"name": x["name"], "why": "No tiene correo: añádeselo para enviárselo."}
                         for x in p["people"] if x["id"] not in ok],
            "items": [it["label"] for it in p["items"]], "warnings": list(p.get("warnings") or []),
            "notice": SHARE_NOTICE, "limits": LIMITS}


def publish(drive, props, rid: str, parent: str = "root", profile: str | None = None, notify: bool = True,
            progress=None) -> dict:
    """Envía o pone al día la propuesta. {uploaded, updated, unchanged, removed, shared, unshared, left_out,
    warnings}. Antes de tocar Drive vuelve a comprobar quién sale (`Proposals.recheck`): con un «no» confirmado lanza
    `PrivacyBlocked` y no envía nada (si ya estaba enviada, tampoco quita nada: se ofrece quitar el acceso)."""
    from protection import profiles as PP
    from protection import renditions as RN
    p = props.get(rid)
    if p.get("status") == "withdrawn":
        raise ValueError("Esta propuesta está retirada.")
    warnings = props.recheck(rid)["warnings"]
    p = props.get(rid)
    want = _who(p)
    d = p.setdefault("drive", {})
    d.setdefault("people", {})
    files = p.setdefault("files", {})
    stats = {"uploaded": 0, "updated": 0, "unchanged": 0, "removed": 0, "shared": 0, "unshared": 0,
             "left_out": preview(p)["left_out"], "warnings": warnings}
    prof = PP.get(profile or d.get("profile") or PP.DEFAULT, props.cfg)
    cache = getattr(props, "cache_dir", None) or RN.default_dir(props.cfg)
    suffix, retired = getattr(props, "suffix", "Propuesta"), getattr(props, "retired", RETIRED)
    tag = getattr(props, "tag", TAG)

    def save():
        props.save(p)

    if not d.get("root"):
        d["root"] = drive.ensure_folder(f"{p['title']} · {suffix}", parent)
        save()
    if not d.get("retired"):
        d["retired"] = drive.ensure_folder(retired, parent)
        save()
    bad = DP.foreign_on(drive, d["retired"])
    if bad:
        raise DP.Blocked(f"La carpeta «{retired}» está compartida ({DP.who(bad)}): lo que se saca de la propuesta "
                         "seguiría a la vista. Quita ese acceso en Drive.", bad)
    # 1) retirar
    tries = DP.Attempts()
    keep_items = {it["branch"] for it in p["items"]}
    for pid in list(d["people"]):
        g = d["people"][pid]
        w = want.get(pid)
        gone_person = not w or w["email"].strip().lower() != g["email"].strip().lower()

        def drop_person(pid=pid, g=g):
            DP.unshare(drive, g["folder"], g.get("perm"))
            g["perm"] = None
            save()
        if gone_person and g.get("perm"):
            if tries.run(f"quitar el acceso a {g['email']}", drop_person):
                stats["unshared"] += 1
        for br in list(g.get("files", {})):
            if gone_person or br not in keep_items:
                x = g["files"][br]

                def drop_file(x=x, g=g, br=br):
                    DP.retire_file(drive, x["file_id"], d["retired"], g["folder"], x.get("name", br))
                    files.pop(x["file_id"], None)
                    del g["files"][br]
                    save()
                if tries.run(f"retirar «{x.get('name', br)}»", drop_file):
                    stats["removed"] += 1
        if gone_person and not g.get("perm") and not g.get("files"):
            try:
                drive.trash(g["folder"])
            except Exception as e:  # noqa: BLE001
                if not DP.gone(e):
                    tries.failed.append(f"quitar la carpeta de {g['email']}: {claro(e)}")
                    continue
            del d["people"][pid]
            save()
    if tries.failed:
        raise DP.Blocked("No se ha podido quitar todo lo que ya no debe verse; no se ha subido nada:\n" +
                         "\n".join(tries.failed))
    # 2) permisos reales
    bad = DP.foreign_on(drive, d["root"])
    if bad:
        raise DP.Blocked(f"La carpeta de la propuesta está compartida con alguien más ({DP.who(bad)}): lo vería "
                         "todo. Quita ese acceso en Drive.", bad)
    for pid, w in want.items():
        g = d["people"].setdefault(pid, {"email": w["email"], "folder": "", "perm": None, "files": {}})
        if not g["folder"]:
            g["folder"] = drive.ensure_folder(f"{p['title']} · {w['name']}", d["root"])
            save()
        try:
            perms = drive.permissions(g["folder"])
        except Exception as e:  # noqa: BLE001 - la borraron a mano: se vuelve a crear
            if not DP.gone(e):
                raise
            for x in g["files"].values():
                files.pop(x["file_id"], None)
            g.update(folder=drive.ensure_folder(f"{p['title']} · {w['name']}", d["root"]), perm=None, files={})
            save()
            perms = drive.permissions(g["folder"])
        bad = DP.foreign(perms, {g["email"]} if g.get("perm") else set(), {g["perm"]} if g.get("perm") else set())
        if bad:
            raise DP.Blocked(f"La carpeta de {w['name']} está compartida con alguien más ({DP.who(bad)}).", bad)
    # 3) subir y compartir
    total = len(want) * len(p["items"])
    n = 0
    for pid, w in want.items():
        g = d["people"][pid]
        for it in p["items"]:
            n += 1
            if progress:
                progress(n, total, f"{w['name']} · {it['label']}")
            v = RN.render(it["image"], prof, cache, version_id=it["image_sha"],
                          fields={"studio": p["title"], "project": it["label"], "guest": w["name"]})
            old = g["files"].get(it["branch"])
            if old and old.get("key") == v["key"]:
                stats["unchanged"] += 1
                continue
            fid, how = DP.put_file(drive, g["folder"], v["path"], f"{it['label']}.jpg",
                                   (tag, f"{rid}:{it['branch']}:{pid}"), old["file_id"] if old else None)
            stats[how] += 1
            if old and old["file_id"] != fid:
                files.pop(old["file_id"], None)
            g["files"][it["branch"]] = {"file_id": fid, "key": v["key"], "name": f"{it['label']}.jpg"}
            files[fid] = {"person": pid, "branch": it["branch"]}
            save()
        if not g.get("perm"):
            g["perm"] = drive.share_with(g["folder"], w["email"], "commenter", notify=notify,
                                         message=p.get("message") or None)
            g["email"] = w["email"]
            save()
            stats["shared"] += 1
    d["profile"] = prof["id"]
    d["sent_at"] = time.time()
    d.pop("closed", None)
    p["status"] = "sent" if p.get("status") in ("draft", "sent", None) else p["status"]
    save()
    links = LD.Links.for_cfg(props.cfg)
    try:
        ln = links.record(getattr(props, "origin", ORIGIN), rid, getattr(props, "kind", KIND), p["title"], d["root"], "", role="commenter", protection=prof["id"])
    finally:
        links.close()
    stats["link"] = ln["id"]
    return stats


def unpublish(drive, props, rid: str) -> int:
    """Quita el acceso a todos (lo subido se queda en tu Drive, sin compartir). `Blocked` si alguno falla."""
    p = props.get(rid)
    d = p.get("drive") or {}
    tries = DP.Attempts()
    n = 0
    for pid, g in (d.get("people") or {}).items():
        if not g.get("perm"):
            continue

        def drop(g=g):
            DP.unshare(drive, g["folder"], g["perm"])
            g["perm"] = None
            props.save(p)
        if tries.run(g.get("email", pid), drop):
            n += 1
    if tries.failed:
        raise DP.Blocked("No se ha podido quitar el acceso a:\n" + "\n".join(tries.failed))
    for g in (d.get("people") or {}).values():      # comprobarlo: nadie más que tú en ninguna carpeta
        if g.get("folder"):
            try:
                bad = DP.foreign_on(drive, g["folder"])
            except Exception as e:  # noqa: BLE001
                if DP.gone(e):
                    continue
                raise
            if bad:
                raise DP.Blocked(f"La carpeta de {g.get('email', '')} sigue compartida ({DP.who(bad)}).", bad)
    return n


def revoke_link(cfg: str, drive, rid: str) -> int:
    """Para «Enlaces compartidos» (caducar o quitar a mano): quita el acceso a todos con `unpublish`. La propuesta
    sigue abierta (lo comentado y lo elegido se conservan); se puede volver a enviar."""
    from collab import proposals as P
    props = P.Proposals(cfg, None)
    try:
        n = unpublish(drive, props, rid)
        p = props.get(rid)
        p.setdefault("drive", {})["closed"] = time.time()
        props.save(p)
        return n
    finally:
        props.close()


def collect(drive, props, rid: str) -> int:
    """Trae lo que se ha comentado en cada imagen a la bandeja (solo lo nuevo). Devuelve cuántas propuestas nuevas."""
    p = props.get(rid)
    n = 0
    for fid, ref in (p.get("files") or {}).items():
        try:
            comments = drive.comments(fid)
        except Exception as e:  # noqa: BLE001 - ya no está: nada que traer
            if DP.gone(e):
                continue
            raise
        for c in comments:
            entries = [(c, "")] + [(r, r.get("id", "")) for r in c.get("replies") or [] if not r.get("deleted")]
            for e, reply_id in entries:
                if (e.get("author") or {}).get("me") or not (e.get("content") or "").strip():
                    continue
                if props.ingest(rid, ref["person"], ref["branch"], fid, c["id"], e["content"], reply_id=reply_id,
                                at=e.get("createdTime", "")):
                    n += 1
    return n

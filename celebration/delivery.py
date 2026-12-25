"""CELEBRATION STUDIO, galería para los novios (o quien toque) desde la Selección (fase 4, sin Qt).

No hay aquí otra galería ni otro enlace: con enlace, `collab.transport.module_share`; por correo,
`collab.transport.person_share`. El acabado de cada foto (Edits, Studio, la entrega de Events o el revelado de partida)
es el de `portrait.delivery` (`finished`, `render`). Lo que contestan llega a la bandeja como propuesta (D-20) y al
confirmarla se marca `ratings.client` en la foto original; la Selección no cambia sola.

**Quién sale** (`plan`). Un «no» bloquea; no saber quién sale avisa:
- lo que LIBRARY no deja publicar o está marcado «no compartir», fuera, con el motivo;
- si en el momento de una foto está alguien con un «no», la foto queda **por revisar** y no sale hasta que se diga si esa
  persona aparece (`answer`, en `doc["who"]` = {foto: {persona: sí/no}}). Si aparece, no sale;
- «no» quiere decir: sin permiso de imagen, en ningún caso; «fotos sí, publicar no», solo con enlace abierto (por
  correo a personas concretas es una entrega privada);
- un **menor** sin permiso firmado cuenta como un «no» (D-343): no basta con avisar;
- consentimientos pendientes de adultos y fotos sin nadie registrado: aviso.

Los originales no se tocan: las copias se hacen en una carpeta temporal que se borra."""
from __future__ import annotations

import os
import shutil
import time

import temporales
import celebration.curation as CU
import celebration.model as CM
import celebration.photos as CPH
import portrait.delivery as PD
import workspaces.photo_delivery as FD
import workspaces.photo_sessions as PS

MODULE = "celebration"
GALLERY_PX = 2048
WAYS = {"link": "Con un enlace", "mail": "Por correo a personas concretas"}
NotAllowed = PD.NotAllowed
HOW = PD.HOW


def row_of(doc: dict, p: dict, moment: str, label: str) -> dict | None:
    """La ficha de una foto con lo que pide el acabado (path, name, stem, session) y su momento."""
    s = CM.source(doc, p["source"])
    if s is None:
        return None
    stem, ext = os.path.splitext(p["name"])
    both = f"{stem}_{ext[1:]}"                                    # dos cámaras con el mismo número (DSC0001_ARW)
    if os.path.isfile(os.path.join(PS.out_dir(s), "Entrega", "Color", both + ".jpg")):
        stem = both
    return {"key": p["key"], "path": os.path.join(s["folder"], p["name"]), "name": p["name"], "stem": stem, "session": s,
            "thumb": p["thumb"], "title": p.get("title") or p["name"], "time": p["time"], "moment": moment, "label": f"{label} {stem}"}


def rows(doc: dict, photos: list[dict], assigned: dict, kinds=()) -> list[dict]:
    """Las elegidas, en el orden de la historia, con lo que pide el acabado (path, name, stem, session) y su momento."""
    out = []
    for n, (m, ps) in enumerate(CU.narrative(doc, photos, assigned, kinds), 1):
        for i, p in enumerate((p for p in ps if doc["selection"].get(p["key"]) == "in"), 1):
            r = row_of(doc, p, m["id"], f"{n:02d} {m['name']} {i:02d}")
            if r:
                out.append(r)
    return out


def _delivered(row: dict) -> str:
    return os.path.join(PS.out_dir(row["session"]), "Entrega", "Color", row["stem"] + ".jpg")


def finished(row: dict) -> tuple[str, str]:
    """Como `portrait.delivery.finished`; con el original archivado (en el ZIP), la entrega de Events."""
    if not os.path.isfile(row["path"]):
        ent = _delivered(row)
        return ("events", ent) if os.path.isfile(ent) else ("missing", row["path"])
    return PD.finished(row)


def _render(row: dict, dest: str) -> None:
    if os.path.isfile(row["path"]):
        PD.render(row, dest, GALLERY_PX, 92)
    else:
        shutil.copyfile(_delivered(row), dest)                    # la vista con marca se reduce al compartir


# ------------------------------------------------------------------ quién sale
def refuses(doc: dict, way: str) -> list[dict]:
    """Personas que no dejan salir su imagen por este camino."""
    bad = ("no",) if way == "mail" else ("no", "private")
    return [p for p in doc["participants"] if CM.consent_state(p) in bad or
            (way != "mail" and p["consent"].get("publish") == "no") or unsigned(p, way)]


def unsigned(p: dict, way: str = "link") -> bool:
    """Un menor al que le falta la firma de quien responde por él o ella (para publicar, si es con un enlace)."""
    return p["minor"] and not (CM.consent_ok(p, "image") and (way == "mail" or CM.consent_ok(p, "publish")))


def why_not(p: dict, way: str = "link") -> str:
    """Por qué no puede salir, para decirlo."""
    if CM.consent_state(p) != "no" and unsigned(p, way) and p["consent"].get("publish") != "no":
        return "es menor y falta su permiso firmado"
    return "no da permiso"


def answer(doc: dict, keys, person: str, shows: bool | None) -> None:
    """Apunta si una persona sale en esas fotos (None = olvidarlo)."""
    who = doc.setdefault("who", {})
    for k in keys:
        if shows is None:
            who.get(k, {}).pop(person, None)
            if not who.get(k, True):
                del who[k]
        else:
            who.setdefault(k, {})[person] = bool(shows)


def plan(cfg: str, doc: dict, rs: list[dict], way: str = "link") -> dict:
    """{ok: [fila], out: [(fila, motivo)], doubt: [(persona, [filas])], notes: [texto]}, sin tocar nada."""
    from collab.transport import module_share as MS
    if way not in WAYS:
        raise ValueError(way)
    items = [MS.Item(r["path"] if os.path.isfile(r["path"]) else _delivered(r), r["key"], source=r["path"])
             for r in rs]
    lib = MS.plan(cfg, items, own="celebration")         # quién sale aquí lo decide lo de abajo
    why = dict(lib["out"])
    no = refuses(doc, way)
    where = {p["id"]: CPH.person_moments(doc, p["id"]) for p in doc["participants"]}
    who = doc.get("who") or {}
    ok, out, doubt = [], [], {}
    for r in rs:
        if r["key"] in why:
            out.append((r, why[r["key"]]))
            continue
        said = who.get(r["key"], {})
        hit = [p for p in no if said.get(p["id"]) is True]
        if hit:
            out.append((r, " ".join(f"Sale {p['name']}, que {why_not(p, way)}." for p in hit)))
            continue
        ask = [p for p in no if p["id"] not in said and r["moment"] in where[p["id"]]]
        for p in ask:
            doubt.setdefault(p["id"], []).append(r)
        if not ask:
            ok.append(r)
    # lo de LIBRARY, dicho para quien ya ha contestado aquí quién sale
    notes = [t.replace("sin ficha en LIBRARY: no se sabe quién sale. Revísalo antes de enviar el enlace.",
                       "todavía no están en LIBRARY: míralas por si sale alguien que no has apuntado aquí.") for t in lib["notes"]]
    here = {r["moment"] for r in ok}
    pend = [p["name"] for p in doc["participants"] if CM.consent_state(p) in ("pending", "tutor")
            and p not in no and where[p["id"]] & here]
    if pend:
        notes.append(f"Sin permiso confirmado todavía: {', '.join(pend[:6])}" + (f" y {len(pend) - 6} más" if
                     len(pend) > 6 else "") + ". Pueden salir en estas fotos.")
    lost = [p["name"] for p in no if not where[p["id"]]]
    if lost:
        notes.append(f"{', '.join(lost)} no {'tiene' if len(lost) == 1 else 'tienen'} permiso y no "
                     f"{'está' if len(lost) == 1 else 'están'} en ningún momento de la cronología: mira tú si "
                     f"{'sale' if len(lost) == 1 else 'salen'}.")
    known = set().union(*where.values()) if where else set()
    n = sum(r["moment"] not in known for r in ok)
    if n:
        notes.append(f"{n} de momentos sin nadie registrado: no se sabe quién sale.")
    return {"ok": ok, "out": out, "notes": notes,
            "doubt": [(p, doubt[p["id"]]) for p in no if p["id"] in doubt]}


# ------------------------------------------------------------------ enviar
def ref_of(doc: dict, way: str) -> str:
    return f"{doc['id']}-correo" if way == "mail" else f"{doc['id']}:galeria"


def people_from(text: str, doc: dict) -> list[dict]:
    """Los correos escritos, con el nombre del contacto si está en la ficha."""
    from collab.transport import person_share as PSH
    names = {(c["email"] or "").lower(): c for c in doc["contacts"] if c["email"]}
    out = []
    for m in dict.fromkeys(x.strip().lower() for x in text.replace(";", ",").replace(" ", ",").split(",") if x.strip()):
        if not PSH.valid_email(m):
            raise NotAllowed(f"«{m}» no es un correo.")
        c = names.get(m)
        out.append({"id": c["id"] if c else m, "name": c["name"] if c else m, "email": m})
    if not out:
        raise NotAllowed("Pon al menos un correo.")
    return out


def publish(drive, cfg: str, doc: dict, rs: list[dict], way: str = "link", people=None, title: str = "",
            profile: str = "", days="default", progress=None, cancel=lambda: False) -> dict:
    """Envía o pone al día la galería con lo que hoy puede salir. Vuelve a comprobar los permisos; con fotos por
    revisar no se envía nada. Lo que ya no va se saca de lo compartido antes de subir. Si estaba abierta por el otro
    camino, ese se cierra antes. Devuelve el apunte (`entry`) para guardarlo con `record`."""
    from collab.transport import module_share as MS
    from collab.transport import person_share as PSH
    if CPH.lost_text(doc):
        raise NotAllowed(CPH.lost_text(doc))
    p = plan(cfg, doc, rs, way)
    if p["doubt"]:
        raise NotAllowed([f"Falta decir si {who['name']} sale en {CM.count(len(x), 'foto')}." for who, x in p["doubt"]])
    if not p["ok"]:
        raise NotAllowed("No queda ninguna foto que enviar.")
    if way == "mail" and not people:
        raise NotAllowed("Pon al menos un correo.")
    title = title or doc["name"]
    ref, n = ref_of(doc, way), len(p["ok"])
    tmp = temporales.carpeta("pf_celebracion_")
    try:
        done = []
        for i, r in enumerate(p["ok"]):
            if cancel():
                raise NotAllowed("Cancelado: no se ha enviado nada.")
            f = os.path.join(tmp, f"{i:04d}.jpg")
            _render(r, f)
            done.append((r, f))
            if progress:
                progress(i + 1, 2 * n)
        if cancel():
            raise NotAllowed("Cancelado: no se ha enviado nada.")
        for rec in links(cfg, doc):
            if rec["origin_ref"] != ref and rec["revoked_at"] is None:
                close(cfg, drive, rec)
        step = (lambda a, b, *_: progress(b + a, 2 * b)) if progress else None
        if way == "mail":
            out = PSH.publish(drive, cfg, MODULE, ref, title, people,
                              [{"source": r["path"], "image": f, "label": r["label"]} for r, f in done], profile, days,
                              progress=step)
        else:
            out = MS.publish(drive, cfg, MODULE, ref, title,
                             [MS.Item(f, r["label"], source=r["path"]) for r, f in done], kind="gallery",
                             profile=profile, days=days, progress=step, prune=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["entry"] = {"id": CM.new_id("g"), "at": time.time(), "ref": ref, "way": way, "title": title,
                    "sigs": {r["key"]: _sig(r) for r, _f in done},
                    "url": out.get("url", ""), "photos": [r["key"] for r, _f in done],
                    "people": [x["email"] for x in people or []] if way == "mail" else []}
    return out


def record(doc: dict, entry: dict) -> None:
    doc["galleries"] = [g for g in doc["galleries"] if g.get("ref") != entry["ref"]] + [entry]


def close(cfg: str, drive, rec: dict) -> None:
    """Quita el acceso (enlace o cada persona). Aquí no se borra nada."""
    FD.close(cfg, drive, rec, "desde Celebration")


# ------------------------------------------------------------------ lo compartido y lo que contestan
def links(cfg: str, doc: dict) -> list[dict]:
    """Los enlaces de esta celebración con su estado. Mirar no crea nada."""
    return FD.links(cfg, MODULE, [ref_of(doc, w) for w in WAYS])


def shared_now(cfg: str, doc: dict) -> tuple[dict, dict] | None:
    """(enlace, apunte) de la galería abierta, si hay."""
    for rec in links(cfg, doc):
        if rec["revoked_at"] is None:
            g = next((g for g in doc["galleries"] if g.get("ref") == rec["origin_ref"]), {})
            return rec, g
    return None


def changes(entry: dict, ok: list[dict]) -> tuple[int, int]:
    """(fotos nuevas que no están en la galería, fotos que están y ya no deberían)."""
    a, b = set(entry.get("photos") or []), {r["key"] for r in ok}
    return len(b - a), len(a - b)


def _sig(row: dict) -> str:
    from celebration.album import signature
    return signature(row)


def edited(entry: dict, ok: list[dict]) -> list[dict]:
    """Las que se han editado después de enviarlas: el cliente ha visto (y quizá elegido) la de antes."""
    sigs = entry.get("sigs") or {}
    return [r for r in ok if r["key"] in sigs and _sig(r) != sigs[r["key"]]]


def exposed(cfg: str, doc: dict, photos: list[dict], assigned: dict) -> list[dict]:
    """De cada enlace abierto (galería o entrega), las fotos que hoy no podrían salir: [{what, rec, rows, doubt}]. Solo mira."""
    import celebration.final as CF
    out, by = [], None
    for rec in FD.links(cfg, MODULE, [ref_of(doc, w) for w in WAYS] + [CF.ref_of(doc)]):
        if rec["revoked_at"] is not None:
            continue
        gal = next((g for g in doc["galleries"] if g.get("ref") == rec["origin_ref"]), None)
        sent = next((e.get("sent") for e in doc["deliverables"] if e.get("ref") == rec["origin_ref"]), None)
        by = {p["key"]: p for p in photos} if by is None else by
        rs = [r for k in (gal or {}).get("photos") or sent or [] if k in by and
              (r := row_of(doc, by[k], assigned.get(k) or "", ""))]
        p = plan(cfg, doc, rs, "mail" if (gal or {}).get("way") == "mail" else "link")
        ask = {r["key"]: r for _w, x in p["doubt"] for r in x}
        bad = [r for r, _why in p["out"] if os.path.isfile(r["path"]) or os.path.isfile(_delivered(r))]
        if bad or ask:
            out.append({"what": "galería" if gal else "entrega", "rec": rec, "rows": bad + list(ask.values()),
                        "doubt": bool(ask)})
    return out


def answers(cfg: str, doc: dict, states=None) -> list[dict]:
    return FD.answers(cfg, MODULE, [r["id"] for r in links(cfg, doc)], states)


decide = FD.decide          # «select» = elegida (♥ en la foto original), «retouch» = pide un cambio, «dismiss» = no cuenta
hearts = FD.hearts          # claves de las fotos que el cliente ha elegido (ya confirmadas)


def confirm_chosen(cfg: str, doc: dict) -> int:
    """Confirma las que el texto dice claramente que eligen; lo dudoso se queda por decidir."""
    return FD.confirm_chosen(cfg, answers(cfg, doc))

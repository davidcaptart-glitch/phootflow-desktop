"""Galería y entrega por destinatario (N7, sin Qt). No hay aquí otra galería ni otro enlace: el envío es
`collab.transport.module_share` (enlace) o `person_share` (por correo) y el acabado y las medidas, los de
`workspaces.photo_delivery`, como en PORTRAIT y CELEBRATION.

**A quién** (`recipients`): la promotora, la sala y cada artista de la ficha, y quien añadas. **Qué le toca** (`photos_for`):
a la promotora y a quien añadas, las que has elegido (★ en Events o ⚑ en Studio); a la sala, escenario y ambiente (sin
primeros planos de nadie); a un artista, las de **su franja horaria**. Nunca por su cara: aquí no se reconoce a nadie.

**Qué no sale** (`plan`): las descartadas, las retiradas a petición de alguien (`nightlife.privacy`), lo que LIBRARY no deja
publicar y, con menores en el evento, las que has marcado y nadie ha firmado. Un grupo posando de cerca en la franja de un
artista queda **por revisar** hasta que digas si va. Un evento privado solo sale por correo a personas concretas, con marca.

Los originales no se tocan."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import time

import temporales
import nightlife.model as NM
import nightlife.photos as NP
from workspaces import photo_delivery as FD
from workspaces import photo_sessions as PS

MODULE = "nightlife"
GALLERY_PX = 2048
OUT_DIR = "Entrega nocturna"
WAYS = {"link": "Con un enlace", "mail": "Por correo a personas concretas"}
KINDS = {"promoter": "Promotora", "venue": "Sala", "artist": "Artista", "other": "Otra persona"}
CLOSE = 0.10                 # ancho de una cara (parte de la foto) a partir del cual es un primer plano
NotAllowed = FD.NotAllowed
LEFT_OUT = "La dejaste fuera."
USES = {
    "full": {"name": "Entrega completa", "size": "A su tamaño, sin marca de agua"},
    "instagram": {"name": "Instagram vertical", "size": "1080 × 1350", "box": [1080, 1350], "ratio": "4:5"},
    "story": {"name": "Historia", "size": "1080 × 1920", "box": [1080, 1920], "ratio": "9:16"},
    "web": {"name": "Web y portfolio", "size": "2048 px", "long_px": 2048},
    "press": {"name": "Prensa", "size": "3000 px, con el crédito dentro del archivo", "long_px": 3000},
}
SCOPES = {"client": "Las que eligió", "mine": "Las elegidas por ti", "all": "Todas las suyas"}
PRIVATE = "Es un evento privado: solo se envía por correo a personas concretas, siempre con marca de agua."


# ------------------------------------------------------------------ a quién
def recipients(doc: dict, photos: list[dict]) -> list[dict]:
    """[{id, kind, name, note, win}] en el orden de la lámina: promotora, sala, artistas por hora y quien añadas."""
    out = []
    if doc["promoter"]:
        out.append({"id": "promoter", "kind": "promoter", "name": doc["promoter"], "note": "Elegidas por ti", "win": None})
    if doc["venue"]["name"]:
        out.append({"id": "venue", "kind": "venue", "name": doc["venue"]["name"], "note": "Escenario y ambiente", "win": None})
    arts = [(NP.window(doc, a), a) for a in doc["artists"]]
    for w, a in sorted(arts, key=lambda x: (x[0] is None, x[0] or (0, 0))):
        out.append({"id": a["id"], "kind": "artist", "name": a["name"], "win": w,
                    "note": f"Su actuación · {NP.hours(w)}" if w else "Falta su hora en «Evento»"})
    return out + [{"id": r["id"], "kind": "other", "name": r["name"], "note": "Elegidas por ti", "win": None}
                  for r in doc["recipients"]]


def recipient(doc: dict, rid: str) -> dict | None:
    return next((r for r in recipients(doc, []) if r["id"] == rid), None)


def usable(doc: dict, photos: list[dict]) -> list[dict]:
    """Las que pueden ir a alguien: ni descartadas ni retiradas."""
    return [p for p in photos if p["keep"] and p["key"] not in doc["withdrawn"]]


def photos_for(doc: dict, photos: list[dict], r: dict, day: dt.date | None = None) -> list[dict]:
    ps = usable(doc, photos)
    if r["kind"] == "artist":
        day = day or NP.night(doc, photos)
        return [p for p in ps if NP.in_window(p, day, r["win"])]
    if r["kind"] == "venue":
        return [p for p in ps if not p["face_w"] or p["face_w"][0] < CLOSE]
    return [p for p in ps if p["fav"]]


def _posing(p: dict) -> bool:
    """Un grupo de cerca: al menos dos primeros planos."""
    return len(p["face_w"]) > 1 and p["face_w"][1] >= CLOSE


# ------------------------------------------------------------------ qué sale
def plan(cfg: str, doc: dict, r: dict, rows: list[dict]) -> dict:
    """{ok: [foto], out: [(foto, motivo)], doubt: [foto], notes}, sin tocar nada."""
    from collab.transport import module_share as MS
    lib = MS.plan(cfg, [MS.Item(_source(p), p["key"], source=p["path"]) for p in rows], own="nightlife")
    why, said = dict(lib["out"]), doc["said"].get(r["id"], {})
    ok, out, doubt = [], [], []
    for p in rows:
        k = p["key"]
        if k in doc["withdrawn"]:
            out.append((p, "Retirada a petición de alguien."))
        elif k in why:
            out.append((p, why[k]))
        elif doc["privacy"]["minors"] and doc["minor_photos"].get(k) == "":
            out.append((p, "Sale un menor y nadie ha firmado."))
        elif said.get(k) is False:
            out.append((p, LEFT_OUT))
        elif r["kind"] == "artist" and _posing(p) and k not in said:
            doubt.append(p)
        else:
            ok.append(p)
    notes = [t.replace("sin ficha en LIBRARY: no se sabe quién sale. Revísalo antes de enviar el enlace.",
                       "todavía no están en LIBRARY: míralas por si sale alguien que no quiera.") for t in lib["notes"]]
    if doc["privacy"]["minors"] and not doc["minor_photos"]:
        notes.append("Hay menores en el evento y no has marcado en qué fotos salen: hazlo en «Privacidad».")
    n = sum(1 for p in ok if finished(p)[0] == "base")
    if n:
        notes.append(f"{n} sin editar todavía: salen con el revelado de partida.")
    return {"ok": ok, "out": out, "doubt": doubt, "notes": notes}


def signature(p: dict) -> str:
    from celebration.album import signature as sig
    return sig(p)


def _delivered(p: dict) -> str:
    return os.path.join(p["session"]["out"], "Entrega", "Color", p["stem"] + ".jpg")


def _source(p: dict) -> str:
    return p["path"] if os.path.isfile(p["path"]) else _delivered(p)


def finished(p: dict) -> tuple[str, str]:
    """Como en los demás espacios; con el original archivado en el ZIP, la entrega de Events."""
    if not os.path.isfile(p["path"]):
        ent = _delivered(p)
        return ("events", ent) if os.path.isfile(ent) else ("missing", p["path"])
    return FD.finished(p)


def answer(doc: dict, rid: str, keys, go: bool | None) -> None:
    """«Enviarlas» / «Dejarlas fuera» (None = volver a preguntar)."""
    said = doc["said"].setdefault(rid, {})
    for k in keys:
        said.pop(k, None)
        if go is not None:
            said[k] = bool(go)
    if not said:
        del doc["said"][rid]


# ------------------------------------------------------------------ la galería
def way_of(doc: dict, way: str) -> str:
    return "mail" if doc["privacy"]["private"] else way


def ref_of(doc: dict, rid: str, way: str) -> str:
    return {"mail": f"{doc['id']}-{rid}", "link": f"{doc['id']}:{rid}:galeria", "delivery": f"{doc['id']}:{rid}:entrega"}[way]


def people_from(text: str, name: str) -> list[dict]:
    from collab.transport import person_share as PSH
    out = []
    for m in dict.fromkeys(x.strip().lower() for x in text.replace(";", ",").replace(" ", ",").split(",") if x.strip()):
        if not PSH.valid_email(m):
            raise NotAllowed(f"«{m}» no es un correo.")
        out.append({"id": f"c{len(out)}", "name": name if not out else m, "email": m})
    if not out:
        raise NotAllowed("Pon al menos un correo.")
    return out


def links(cfg: str, doc: dict, rid: str) -> list[dict]:
    return FD.links(cfg, MODULE, [ref_of(doc, rid, w) for w in ("link", "mail", "delivery")])


def shared_now(cfg: str, doc: dict, rid: str) -> tuple[dict, dict] | None:
    """(enlace, apunte) de la galería abierta de esa persona, si hay."""
    for rec in links(cfg, doc, rid):
        if rec["revoked_at"] is None and rec["kind"] != "delivery":
            return rec, next((g for g in doc["galleries"] if g.get("ref") == rec["origin_ref"]), {})
    return None


def publish(drive, cfg: str, doc: dict, r: dict, rows: list[dict], way: str = "link", people=None, title: str = "",
            profile: str = "", days="default", progress=None, cancel=lambda: False) -> dict:
    """Envía o pone al día la galería de una persona con lo que hoy puede salir. Vuelve a mirar todo; con fotos por
    revisar no se envía nada. Devuelve el apunte en `entry` (`record_gallery`)."""
    from collab.transport import module_share as MS
    from collab.transport import person_share as PSH
    if doc["privacy"]["private"] and way != "mail":
        raise NotAllowed(PRIVATE)
    if NP.lost_text(doc):
        raise NotAllowed(NP.lost_text(doc))
    p = plan(cfg, doc, r, rows)
    if p["doubt"]:
        raise NotAllowed(f"Faltan {len(p['doubt'])} fotos por revisar.")
    if not p["ok"]:
        raise NotAllowed("No queda ninguna foto que enviar.")
    if way == "mail" and not people:
        raise NotAllowed("Pon al menos un correo.")
    title, ref, n = title or f"{doc['name']} · {r['name']}", ref_of(doc, r["id"], way), len(p["ok"])
    tmp = temporales.carpeta("pf_noche_")
    try:
        done = []
        for i, x in enumerate(p["ok"]):
            if cancel():
                raise NotAllowed("Cancelado: no se ha enviado nada.")
            f = os.path.join(tmp, f"{i:04d}.jpg")
            if os.path.isfile(x["path"]):
                FD.render(x, f, GALLERY_PX, 92)
            else:
                shutil.copyfile(_delivered(x), f)
            done.append((x, f))
            if progress:
                progress(i + 1, 2 * n)
        if cancel():
            raise NotAllowed("Cancelado: no se ha enviado nada.")
        for rec in links(cfg, doc, r["id"]):                   # lo abierto por el otro camino se cierra antes
            if rec["kind"] != "delivery" and rec["origin_ref"] != ref and rec["revoked_at"] is None:
                FD.close(cfg, drive, rec, "se envía por el otro camino")
        step = (lambda a, b, *_: progress(b + a, 2 * b)) if progress else None
        if way == "mail":
            out = PSH.publish(drive, cfg, MODULE, ref, title, people,
                              [{"source": x["path"], "image": f, "label": x["stem"]} for x, f in done], profile, days,
                              progress=step)
        else:
            out = MS.publish(drive, cfg, MODULE, ref, title,
                             [MS.Item(f, x["stem"], source=x["path"]) for x, f in done], kind="gallery", profile=profile,
                             days=days, progress=step, prune=True, studio=", ".join(doc["photographers"][:1]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["entry"] = {"id": NM.new_id("g"), "at": time.time(), "who": r["id"], "name": r["name"], "ref": ref, "way": way,
                    "title": title, "url": out.get("url", ""), "photos": [x["key"] for x, _f in done],
                    "sigs": {x["key"]: signature(x) for x, _f in done},
                    "people": [x["email"] for x in people or []] if way == "mail" else []}
    return out


def edited(entry: dict, ok: list[dict]) -> list[dict]:
    """Las que se han editado después de enviarlas: esa persona ha visto (y quizá elegido) la de antes."""
    sigs = entry.get("sigs") or {}
    return [x for x in ok if x["key"] in sigs and signature(x) != sigs[x["key"]]]


def exposed(cfg: str, doc: dict, photos: list[dict]) -> list[dict]:
    """De cada enlace abierto, las fotos que hoy no podrían salir (un menor marcado después, un «no» en LIBRARY…):
    [{what, name, who, rows}]. Solo mira."""
    by, out = {p["key"]: p for p in photos}, []
    path = {os.path.normcase(p["path"]): p for p in photos}
    for e, what in [(g, "galería") for g in doc["galleries"]] + [(e, "entrega") for e in doc["deliveries"]]:
        if not any(r["revoked_at"] is None for r in FD.links(cfg, MODULE, [e.get("ref")] if e.get("ref") else [])):
            continue
        last = set(e.get("sent") or [])
        rs = [by[k] for k in e.get("photos") or [] if k in by] if what == "galería" else list({
            p["key"]: p for f in e.get("files") or [] if f["path"] in last and (p := path.get(os.path.normcase(f["source"])))
        }.values())
        r = {"id": e["who"], "kind": "other"}
        bad = [p for p, why in plan(cfg, doc, r, rs)["out"] if why != LEFT_OUT]
        if bad:
            out.append({"what": what, "name": e.get("name") or "", "who": e["who"], "rows": bad})
    return out


def exposed_text(out: list[dict]) -> str:
    return "\n".join(f"La {x['what']} compartida con {x['name']} tiene {NM.count(len(x['rows']), 'foto')} que ya no "
                     f"{'debería' if len(x['rows']) == 1 else 'deberían'} estar." for x in out)


def record_gallery(doc: dict, entry: dict) -> None:
    doc["galleries"] = [g for g in doc["galleries"] if g.get("ref") != entry["ref"]] + [entry]


def answers(cfg: str, doc: dict, rid: str, states=None) -> list[dict]:
    return FD.answers(cfg, MODULE, [x["id"] for x in links(cfg, doc, rid)], states)


def chosen_by(cfg: str, doc: dict, rid: str) -> set:
    """Rutas de las fotos que **esa persona** ha elegido (confirmadas): otra galería no cuenta."""
    from collab import inbox as IB
    return {os.path.normcase(it["path"]) for it in answers(cfg, doc, rid, (IB.CONFIRMED,))
            if it["path"] and (it.get("action") or it["suggestion"]) == IB.SELECT}


# ------------------------------------------------------------------ la entrega
def scope_rows(cfg: str, doc: dict, r: dict, rows: list[dict], scope: str) -> list[dict]:
    if scope == "client":
        ok = chosen_by(cfg, doc, r["id"])
        return [p for p in rows if os.path.normcase(p["path"]) in ok]
    return [p for p in rows if p["fav"]] if scope == "mine" else list(rows)


def folder_of(doc: dict, r: dict) -> str:
    """Una sola carpeta por persona, junto a las editadas de la primera sesión, aunque la noche tenga varias."""
    return os.path.join(PS.out_dir(doc["sessions"][0]), OUT_DIR, FD._clean_name(r["name"]) or r["id"])


def author(doc: dict, p: dict) -> str:
    return p["session"].get("photographer") or ", ".join(doc["photographers"][:1])


def use_state(doc: dict, uid: str, rows: list[dict]) -> tuple[bool, str]:
    if uid == "press" and any(not author(doc, p) for p in rows):
        return False, "Falta el nombre de quien hizo las fotos: ponlo en «Evento › Fotógrafos»."
    return True, ""


def _known(doc: dict) -> dict:
    return {os.path.normcase(f["path"]): f for d in doc["deliveries"] for f in d.get("files") or []}


def export(cfg: str, doc: dict, r: dict, rows: list[dict], uses: list[str], progress=None, cancel=lambda: False,
           faces=FD.find_face, send=None) -> dict:
    """Escribe la entrega de una persona: una carpeta por medida. Al repetirla, cada foto conserva su número y las copias de
    las que ya no van (hechas aquí y sin cambiar) se mandan a la Papelera (`send`). No toca el evento: `record_delivery`."""
    if NP.lost_text(doc):
        raise NotAllowed(NP.lost_text(doc))
    p = plan(cfg, doc, r, rows)
    if p["doubt"]:
        raise NotAllowed(f"Faltan {len(p['doubt'])} fotos por revisar en «Galería».")
    if not p["ok"]:
        raise NotAllowed("No queda ninguna foto que entregar.")
    ok, out = [], []
    for u in dict.fromkeys(uses):
        good, why = use_state(doc, u, p["ok"])
        ok.append(u) if good else out.append((USES[u]["name"], why))
    if not ok:
        raise NotAllowed([w for _n, w in out] or "Marca al menos una medida.")
    lost = [x for x in p["ok"] if not os.path.isfile(x["path"])]
    rows = [x for x in p["ok"] if os.path.isfile(x["path"])]
    if doc["date"]:
        when = dt.date.fromisoformat(doc["date"]).strftime("%d/%m/%Y")
    else:
        when = ""
    place = " · ".join(x for x in (doc["name"], doc["venue"]["name"], when) if x)
    specs = {u: dict(USES[u]) for u in ok}
    if "press" in specs:
        specs["press"]["credit"] = lambda x: {"author": author(doc, x), "caption": place}
    base, root = FD._clean_name(doc["name"]) or "Noche", folder_of(doc, r)
    mine = [f for f in (delivery_for(doc, r["id"]) or {}).get("files") or [] if f["profile"] in ok and
            os.path.normcase(f["path"]).startswith(os.path.normcase(root) + os.sep)]
    had = {(os.path.normcase(f["source"]), f["profile"]): f["path"] for f in mine}
    top: dict = {}                                      # el último número puesto en cada medida
    for (_s, u), p2 in had.items():
        m = re.search(r" - (\d+)(?:-\d+)?\.jpg$", p2, re.I)
        top[u] = max(top.get(u, 0), int(m.group(1)) if m else 0)

    def dest(x, _i, u):
        old = had.get((os.path.normcase(x["path"]), u))
        if old:
            return old
        top[u] = top.get(u, 0) + 1
        return os.path.join(root, USES[u]["name"], f"{base} - {top[u]:03d}.jpg")
    res = FD.write_files(rows, specs, _once(dest), _known(doc), faces, progress, cancel)
    res["gone"] = []
    if not res["cancelled"] and not res["errors"]:
        now = {os.path.normcase(f["path"]) for f in res["files"]} | {os.path.normcase(x["path"]) for x in lost}
        rest = [f["path"] for f in mine if FD.same_file(f) and os.path.normcase(f["path"]) not in now and os.path.normcase(f["source"]) not in now]
        if rest:
            try:
                (send or _trash)(rest)
            except OSError:
                pass
            res["gone"] = [x for x in rest if not os.path.exists(x)]
            if res["gone"]:
                n = len(res["gone"])
                res["notes"].append(f"{NM.count(n, 'copia')} de fotos que ya no van, a la Papelera.")
            if len(res["gone"]) < len(rest):
                res["notes"].append(f"{NM.count(len(rest) - len(res['gone']), 'copia')} de fotos que ya no van "
                                    "siguen en la carpeta: no se han podido quitar.")
    if lost:
        res["notes"].append(f"{len(lost)} no salen: su original está en el ZIP. Recupéralo en Events.")
    return dict(res, uses=ok, out=out, folder=root, left=p["out"])


def _once(dest):
    """`write_files` pregunta el destino más de una vez (para el disco): el mismo para la misma foto y medida."""
    seen: dict = {}

    def ask(x, i, u):
        k = (x["key"], u)
        if k not in seen:
            seen[k] = dest(x, i, u)
        return seen[k]
    return ask


def _trash(paths: list[str]) -> None:
    import engine as E
    E.send_to_trash(paths)


def record_delivery(doc: dict, r: dict, res: dict) -> dict | None:
    if not res["files"]:
        return None
    new = {os.path.normcase(f["path"]) for f in res["files"]} | {os.path.normcase(p) for p in res.get("gone") or []}
    for d in doc["deliveries"]:
        d["files"] = [f for f in d.get("files") or [] if os.path.normcase(f["path"]) not in new]
    old = next((d for d in doc["deliveries"] if d.get("who") == r["id"]), None)
    e = old or {"id": NM.new_id("e"), "who": r["id"], "files": [], "ref": "", "url": ""}
    e.update(name=r["name"], at=time.time(), uses=list(res["uses"]), folder=res["folder"], files=e["files"] + res["files"],
             last=[f["path"] for f in res["files"]])
    doc["deliveries"] = [d for d in doc["deliveries"] if d is not e and (d["files"] or d.get("ref"))] + [e]
    return e


def delivery_for(doc: dict, rid: str) -> dict | None:
    return next((d for d in doc["deliveries"] if d.get("who") == rid), None)


def publish_delivery(drive, cfg: str, doc: dict, r: dict, entry: dict, photos: list[dict], title: str = "",
                     days="default", comments: bool = True, progress=None) -> dict:
    """Sube la última entrega preparada, sin marca y a su medida. Lo retirado o cambiado desde entonces la para."""
    from collab.transport import module_share as MS
    if doc["privacy"]["private"]:
        raise NotAllowed("Es un evento privado: la entrega final se guarda en una carpeta de este equipo. Por Drive solo "
                         "salen las galerías por correo.")
    if NP.lost_text(doc):
        raise NotAllowed(NP.lost_text(doc))
    last = set(entry.get("last") or [])
    files = [f for f in entry["files"] if f["path"] in last]
    by = {os.path.normcase(p["path"]): p for p in photos}
    rows = {f["source"]: by.get(os.path.normcase(f["source"])) for f in files}
    p = plan(cfg, doc, r, [x for x in rows.values() if x])
    bad = [x["name"] for x, _w in p["out"]] + [x["name"] for x in p["doubt"]] + [os.path.basename(s) for s, x in rows.items()
                                                                                 if x is None]
    if bad:
        raise NotAllowed("Desde que la preparaste, estas ya no pueden salir: " + ", ".join(sorted(set(bad))[:8]) +
                         ". Vuelve a preparar la entrega.")
    old = [os.path.basename(f["path"]) for f in files if not FD.same_file(f)]
    if old or not files:
        raise NotAllowed("Estos archivos han cambiado o ya no están: " + ", ".join(old[:8]) +
                         ". Vuelve a preparar la entrega.")
    items = [MS.Item(f["path"], f"{USES[f['profile']]['name']} - {os.path.basename(f['path'])}", key=f["profile"],
                     source=f["source"], final=True) for f in files]
    ref = ref_of(doc, r["id"], "delivery")
    out = MS.publish(drive, cfg, MODULE, ref, title or f"{doc['name']} · {r['name']}", items, kind="delivery",
                     profile="delivery", days=days, comments=comments, progress=progress, prune=True)
    entry["ref"], entry["url"], entry["sent"] = ref, out["url"], [f["path"] for f in files]
    return out

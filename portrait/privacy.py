"""PORTRAIT STUDIO, privacidad (fase 7, sin Qt): qué se ha compartido, retirar un permiso y borrar las copias.

- `shared(cfg, doc)`: los enlaces vivos con fotos de esta sesión: los de Portrait (con el uso de cada entrega) y los
  que se hicieran desde otro módulo (la entrega de Events, una foto desde Studio…). `affected(…, uso)` = lo que toca
  al retirar ese permiso: enlaces y archivos ya hechos para ese uso. Retirar un permiso nunca quita nada solo: se
  avisa y se ofrece (`revoke`).
- `copies(cfg, doc)`: la lista **exacta** de lo que se puede borrar de esta sesión, por grupos, con lo que no se toca y
  por qué. `trash(…)` manda a la Papelera solo lo elegido de esa lista, comprobándolo otra vez. Nunca un original, ni un
  RAW, ni un ZIP, ni un archivo que alguien cambió después de hacerlo.
- `forget_faces`: las caras que «Personas» aprendió de estas sesiones (`conocidas.json`) y las decididas en ellas.

Todo queda en el registro del proyecto (sin nombres de archivo).
"""
from __future__ import annotations

import json
import os

import portrait.delivery as DV
import portrait.model as RM
import portrait.profiles as RP
from workspaces import photo_sessions as PS
from textos import claro

COPY_EXT = (".jpg", ".jpeg", ".png", ".webp", ".avif", ".tif", ".tiff", ".pdf")
GROUPS = {"delivery": "Entrega de retrato", "comp": "Comp card", "views": "Vistas con marca de las galerías",
          "events": "Entrega de Events (Color, Blanco y negro, tamaños y formatos)"}
EVENTS_DIRS = ("Entrega", "Otros tamaños", "Formatos", "Directo")
KEPT = "las fotos originales, los ZIP, el revelado y el retoque (no son copias de la foto) y las miniaturas de trabajo."


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


# ------------------------------------------------------------------ lo compartido
def shared(cfg: str, doc: dict) -> list[dict]:
    """[{link, title, kind, own, uses, who, status}] de los enlaces vivos con fotos de esta sesión. Mirar no crea nada."""
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    if not DV._db(cfg):
        return []
    refs = {DV.gallery_ref(doc), DV.private_ref(doc), DV.delivery_ref(doc)}
    dirs = [_norm(s["folder"]) + os.sep for s in doc["sessions"]]
    outs = {_norm(PS.out_dir(s)) for s in doc["sessions"]}
    ln = LD.Links.for_cfg(cfg)
    out = []
    try:
        for r in ln.all(active_only=True):
            own = r["origin"] == DV.MODULE and r["origin_ref"] in refs
            if not own:
                ref = _norm(r["origin_ref"].split("#")[0]) if os.path.isabs(r["origin_ref"].split("#")[0]) else ""
                hit = ref in outs or any((ref + os.sep).startswith(d) for d in dirs) if ref else False
                if not hit:
                    hit = any(_norm(f["path"].split("#")[0]).startswith(d) for f in DI.files_of(ln.st, r["id"])
                              if f["path"] for d in dirs)
                if not hit:
                    continue
            uses = sorted({u for e in doc["deliveries"] if e.get("ref") == r["origin_ref"] for u in e.get("uses") or []}) \
                if own else []
            people = next((g.get("people") or [] for g in doc["galleries"] if own and g.get("ref") == r["origin_ref"]), [])
            out.append({"link": r, "title": r["title"], "kind": LD.KINDS.get(r["kind"], r["kind"]), "own": own,
                        "uses": uses, "who": ", ".join(people) or "quien tenga el enlace", "status": LD.status(r)})
    finally:
        ln.close()
    return out


def affected(cfg: str, doc: dict, use: str) -> dict:
    """Lo que ya salió con un permiso que se retira: {links: los de ese uso, others: compartidos desde otro módulo, que
    no se sabe para qué, files: archivos hechos para ese uso, more: otros usos vigentes que van en esos enlaces}."""
    rows = shared(cfg, doc)
    links = [r for r in rows if use in r["uses"]]
    files = [f["path"] for e in doc["deliveries"] for f in e.get("files") or []
             if RP.EXPORTS.get(f.get("profile"), {}).get("use") == use and os.path.isfile(f["path"])]
    more = sorted({RM.CONSENT_USES.get(u, u) for r in links for u in r["uses"] if u != use})
    return {"links": links, "others": [r for r in rows if not r["own"]], "files": files, "more": more}


def revoke(cfg: str, doc: dict, recs: list[dict], drive, why: str) -> tuple[int, list[str]]:
    """Quita el acceso a esos enlaces. (cuántos, los que no se han podido, con el motivo). Lo que falla queda apuntado
    como pendiente y se reintenta solo; nunca se da por cerrado."""
    from collab.transport import drive as LD
    n, bad = 0, []
    ln = LD.Links.for_cfg(cfg)
    try:
        for r in recs:
            rec = r.get("link") if isinstance(r.get("link"), dict) else r
            try:
                ln.take_down(rec, drive, why)
            except Exception as e:  # noqa: BLE001 - se dice; los demás siguen
                bad.append(f"{rec['title']}: {claro(e)}")
                if rec["kind"] not in LD.PER_PERSON:            # los de por persona ya lo apuntan ellos
                    ln.mark_pending(rec["id"], f"{why}: {claro(e)}")
                RM.log(doc, "unshare_pending", f"No se ha podido quitar el acceso a «{rec['title']}»")
                continue
            RM.log(doc, "unshare", f"Se quita el acceso a «{rec['title']}» ({why})")
            n += 1
    finally:
        ln.close()
    return n, bad


# ------------------------------------------------------------------ las copias
def _originals(doc: dict) -> set[str]:
    """Todo lo que hay suelto en las carpetas de la sesión y lo que alguna copia dice que es su origen."""
    out = set()
    for s in doc["sessions"]:
        try:
            out |= {_norm(e.path) for e in os.scandir(s["folder"]) if e.is_file()}
        except OSError:
            pass
    return out | {_norm(f["source"]) for e in doc["deliveries"] for f in e.get("files") or []
                  if f.get("source") and f.get("how") != "graphics"}


def _item(group: str, path: str, ok: bool = True, why: str = "") -> dict:
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    return {"group": group, "path": path, "size": size, "ok": ok, "why": why}


def _events_copies(s: dict, stems: set[str]) -> list[dict]:
    """Lo que Events reveló de las fotos de esta sesión: por el nombre de la foto, en sus carpetas de entrega."""
    out = []
    base = PS.out_dir(s)
    for d in EVENTS_DIRS:
        for root, _dirs, names in os.walk(os.path.join(base, d)):
            for n in names:
                stem, ext = os.path.splitext(n)
                if ext.lower() in COPY_EXT and stem.lower() in stems:
                    out.append(_item("events", os.path.join(root, n)))
    return out


def copies(cfg: str, doc: dict) -> list[dict]:
    """[{group, path, size, ok, why}]: cada archivo una vez. `ok` False = se enseña, pero no se borra, y por qué."""
    import portrait.selection as SEL
    originals, seen, out = _originals(doc), set(), []

    def add(it):
        k = _norm(it["path"])
        if k in seen or not os.path.isfile(it["path"]):
            return
        seen.add(k)
        if k in originals:
            it["ok"], it["why"] = False, "es una foto original"
        out.append(it)

    for e in doc["deliveries"]:
        g = "comp" if e.get("design") else "delivery"
        for f in e.get("files") or []:
            same = DV.same_file(f)
            add(_item(g, f["path"], same, "" if same else "ha cambiado después de hacerla"))
        if e.get("design") and os.path.isfile(e["design"]):
            mine = _design_of(e["design"]) == doc["id"]
            add(_item("comp", e["design"], mine, "" if mine else "ese diseño ya no es de esta sesión"))
    views = os.path.join(cfg, "proteccion", "vistas")
    for g in doc["galleries"]:
        for p in g.get("views") or []:
            if _norm(p).startswith(_norm(views) + os.sep):
                add(_item("views", p))
    for s in doc["sessions"]:
        if os.path.isdir(s["folder"]):
            stems = {str(r.get("stem") or os.path.splitext(r["name"])[0]).lower() for r in SEL.photo_rows(s)}
            for it in _events_copies(s, stems):
                add(it)
    return out


def _design_of(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return str((json.load(f).get("portrait") or {}).get("project") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _trash(paths: list[str]) -> None:
    import engine as E
    E.send_to_trash(paths)


def trash(cfg: str, doc: dict, paths, send=None) -> dict:
    """A la Papelera, de lo elegido, solo lo que la lista de **ahora** permite. {done: [ruta], kept: [(ruta, motivo)]}."""
    now = {_norm(i["path"]): i for i in copies(cfg, doc)}
    go, kept = [], []
    for p in dict.fromkeys(paths):
        it = now.get(_norm(p))
        if it is None:
            kept.append((p, "ya no está o no es una copia de esta sesión"))
        elif not it["ok"]:
            kept.append((p, it["why"]))
        else:
            go.append(it["path"])
    done, send = [], send or _trash
    for i in range(0, len(go), 200):
        part = go[i:i + 200]
        err = ""
        try:
            send(part)
        except OSError as e:
            err = str(e)
        for p in part:                                       # lo que diga el disco, no lo que diga la orden
            if os.path.exists(p):
                kept.append((p, err or "no se ha podido mandar a la Papelera"))
            else:
                done.append(p)
    gone = {_norm(p) for p in done}
    for e in doc["deliveries"]:
        e["files"] = [f for f in e.get("files") or [] if _norm(f["path"]) not in gone]
        if e.get("design") and _norm(e["design"]) in gone:
            e["design"] = ""
    doc["deliveries"] = [e for e in doc["deliveries"] if e["files"] or e.get("design") or e.get("ref")]
    for g in doc["galleries"]:
        g["views"] = [p for p in g.get("views") or [] if _norm(p) not in gone]
    if done:
        RM.log(doc, "copies_deleted", f"{len(done)} copias a la Papelera" + (f" · {len(kept)} sin borrar" if kept else ""))
    return {"done": done, "kept": kept}


# ------------------------------------------------------------------ caras
def known_faces(doc: dict, library: str = "") -> int:
    """Cuántas personas recuerda «Personas» gracias a estas sesiones."""
    import people as P
    keys = {P.session_key(PS.out_dir(s)) for s in doc["sessions"]}
    return sum(1 for by in P.Known(library).people.values() if keys & set(by)) if keys else 0


def forget_faces(doc: dict, library: str = "") -> int:
    """Olvida las caras que «Personas» guardó de estas sesiones, sin tocar lo aprendido en otras. Cuántas personas."""
    import people as P
    known = P.Known(library)
    n = 0
    for s in doc["sessions"]:
        out = PS.out_dir(s)
        key = P.session_key(out)
        for name in [k for k, by in known.people.items() if key in by]:
            del known.people[name][key]
            n += 1
            if not known.people[name]:
                del known.people[name]
        P.forget_session(os.path.join(out, ".phootflow"))
        _forget_vectors(os.path.join(out, ".phootflow", "analisis.json"))
    if n:
        known.save()
    RM.log(doc, "faces_forgotten", f"{n} personas reconocidas" if n else "no había caras guardadas en Personas")
    return n


def _forget_vectors(path: str) -> None:
    """Quita del análisis de Events los datos con los que se reconoce a alguien; el resto del análisis sigue igual."""
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return
    n = 0
    for r in rows.values() if isinstance(rows, dict) else ():
        data = r.get("data") if isinstance(r, dict) else None
        if isinstance(data, dict) and data.get("people"):
            data["people"] = {}
            n += 1
    if n:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(rows, f)
        os.replace(path + ".tmp", path)

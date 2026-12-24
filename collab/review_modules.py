"""Adaptadores de revisión de BRAND STUDIO, SIGNAGE y TATTOO (C4, sin Qt; arquitectura §7.6).

Sus estados siguen en su módulo (una aplicación de marca, un proyecto de rotulación, un diseño de tatuaje). Cuando
se mandan a revisar, `request_*` crea la revisión común con sus archivos, y `sync(rv, rid, cfg)` lleva el resultado
de la revisión a su estado, en un solo sentido y sin retroceder nunca lo que ya está aprobado allí:

| Revisión | Aplicación de marca | Rotulación (proyecto) | Tatuaje (diseño) |
|---|---|---|---|
| lista, en revisión, cambios pedidos | en revisión | revisión del cliente (cambios: diseño) | en propuesta |
| aprobada o final | aprobada (bloqueada, como siempre) | aprobado (bloquea la variante activa) | aprobado |
| rechazada | borrador | diseño | descartado |

La revisión se ata a la huella de cada archivo: si el diseño cambia después, la revisión abre otra ronda.
"""
from __future__ import annotations

import os

from collab import review as RV
from collab.model import CollabError

OPEN = (RV.READY, RV.IN_REVIEW, RV.CHANGES)
DONE = (RV.APPROVED, RV.FINAL)


def _new(rv, title, items, origin, link_id, approvers, reviewers, mode, quorum, by) -> str:
    if not items:
        raise CollabError("No hay archivos que revisar")
    for r in rv.all(origin=origin, link_id=link_id):
        if rv.state(r["id"]) not in (RV.FINAL, RV.ARCHIVED, RV.REJECTED):
            return r["id"]                       # ya hay una abierta: esa
    r = rv.create(title, items, approvers=approvers or (RV.OWNER,), reviewers=reviewers, mode=mode, quorum=quorum,
                  origin=origin, link_id=link_id, by=by)
    rv.submit(r["id"], by=by)
    return r["id"]


# ------------------------------------------------------------------ entrega de Events
def request_events(rv, out: str, title: str = "", approvers=(), reviewers=(), mode="any", quorum=1,
                   by=RV.OWNER, folders=(("Entrega", "Color"),)) -> str:
    """La entrega de una sesión de Events (las fotos de `Entrega/Color` de su carpeta de salida). Events no tiene
    estado de revisión propio: el resultado se lee en la revisión y en su informe."""
    import engine as E
    items = []
    for parts in folders:
        d = os.path.join(out, *parts)
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else ():
            if os.path.splitext(f)[1].lower() in E.IMG_EXT:
                items.append({"path": os.path.join(d, f), "title": os.path.splitext(f)[0]})
    name = title or os.path.basename(os.path.dirname(os.path.abspath(out))) or "Entrega"
    return _new(rv, name, items, "events", os.path.normcase(os.path.abspath(out)), approvers, reviewers, mode,
                quorum, by)


# ------------------------------------------------------------------ marca
def request_brand(rv, cfg: str, brand_id: str, app_id: str, approvers=(), reviewers=(), mode="any", quorum=1,
                  by=RV.OWNER) -> str:
    from brand_core import store as BS
    b = BS.load(cfg, brand_id)
    g = next((a for a in (b or {}).get("applications", []) if a.get("id") == app_id), None)
    if not g:
        raise CollabError("No encuentro esa aplicación de la marca")
    path = (g.get("target") or {}).get("path", "")
    if not path or not os.path.isfile(path):
        raise CollabError("No se encuentra el diseño de la aplicación")
    return _new(rv, f"{b['name']} · {g.get('name', 'Aplicación')}", [{"path": path, "title": g.get("name", "")}],
                "brand", f"{brand_id}/{app_id}", approvers, reviewers, mode, quorum, by)


def _sync_brand(cfg, link_id, state) -> str | None:
    from brand_core import applications as BA
    from brand_core import store as BS
    bid, aid = link_id.split("/", 1)
    raw = BS.load_raw(cfg, bid)
    g = next((a for a in (raw or {}).get("applications", []) if a.get("id") == aid), None)
    if g is None:
        return None
    want = "approved" if state in DONE else "in_review" if state in OPEN else "draft" if state == RV.REJECTED else ""
    if not want or g.get("status") == want or g.get("status") in BA.LOCKED:
        return g.get("status")                  # lo aprobado o publicado allí no retrocede
    g["status"] = want
    BS.save(cfg, raw, bump=False)
    return want


# ------------------------------------------------------------------ rotulación
def request_signage(rv, cfg: str, pid: str, approvers=(), reviewers=(), mode="any", quorum=1, by=RV.OWNER) -> str:
    from signage import model as SM
    from signage import store as SS
    doc = SS.STORE.load(cfg, pid)
    v = SM.active_variant(doc)
    d = os.path.join(SS.sheets_dir(cfg, pid), v["id"])
    files = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith(".json"))
    items = [{"path": os.path.join(d, f), "title": f"{v.get('name', v['id'])} · {os.path.splitext(f)[0]}"}
             for f in files]
    return _new(rv, f"{doc.get('name', 'Rotulación')} · {v.get('name', '')}".strip(" ·"), items, "signage",
                f"{pid}/{v['id']}", approvers, reviewers, mode, quorum, by)


def _sync_signage(cfg, link_id, state) -> str | None:
    from signage import model as SM
    from signage import store as SS
    pid, vid = link_id.split("/", 1)
    try:
        doc = SS.STORE.load(cfg, pid)
    except (OSError, ValueError, KeyError):
        return None
    if doc.get("active_variant") != vid or doc["status"] in ("approved", "production", "delivered", "archived"):
        return doc["status"]                    # otra variante, o ya aprobado allí: no se toca
    want = ("approved" if state in DONE else "design" if state in (RV.CHANGES, RV.REJECTED)
            else "client_review" if state in OPEN else "")
    if want == "approved":
        from signage import client as CL
        if CL.why_not_approve(cfg, doc, SM.active_variant(doc)):
            return doc["status"]                # sin diseño no se aprueba (D-344)
    if want and want in SM.STATUSES and SM.set_status(doc, want, "Revisión de colaboración"):
        SS.STORE.save(cfg, doc)
    return doc["status"]


# ------------------------------------------------------------------ tatuaje
def _tattoo_path(doc, d) -> str:
    rec = (doc.get("assets") or {}).get(d.get("asset"), {})
    return rec.get("path", "")


def request_tattoo(rv, cfg: str, pid: str, design_id: str, approvers=(), reviewers=(), mode="any", quorum=1,
                   by=RV.OWNER) -> str:
    from tattoo import model as TM
    from tattoo import store as TS
    doc = TS.load(cfg, pid)
    d = TM.design(doc, design_id)
    path = _tattoo_path(doc, d) if d else ""
    if not path or not os.path.isfile(path):
        raise CollabError("No se encuentra el archivo del diseño")
    return _new(rv, f"{doc.get('name', 'Tatuaje')} · {d['name']}", [{"path": path, "title": d["name"]}], "tattoo",
                f"{pid}/{design_id}", approvers, reviewers, mode, quorum, by)


def _sync_tattoo(cfg, link_id, state) -> str | None:
    from tattoo import model as TM
    from tattoo import store as TS
    pid, did = link_id.split("/", 1)
    try:
        doc = TS.load(cfg, pid)
    except (OSError, ValueError, KeyError):
        return None
    d = TM.design(doc, did)
    if d is None:
        return None
    want = ("aprobado" if state in DONE else "propuesta" if state in OPEN
            else "descartado" if state == RV.REJECTED else "")
    if not want or d["status"] == want or d["status"] == "aprobado":
        return d["status"]
    TM.set_design(doc, did, status=want)
    TS.save(cfg, doc)
    return want


SYNC = {"brand": _sync_brand, "signage": _sync_signage, "tattoo": _sync_tattoo}


def sync(rv, rid: str, cfg: str) -> str | None:
    """Lleva el estado de la revisión al de su módulo. Devuelve el estado que queda allí (None = ya no existe)."""
    r = rv.get(rid)
    fn = SYNC.get((r or {}).get("origin", ""))
    if not fn:
        return None
    rv.refresh(rid)
    return fn(cfg, r["link_id"], rv.state(rid))

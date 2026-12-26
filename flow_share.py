"""FLOW · GALLERY y REVIEW: compartir con el cliente por Google Drive (sin Qt).

Una «compartición» (`doc["shares"]`) es una carpeta de Drive con enlace «cualquiera con el enlace puede comentar»:

    gallery   fotos (de la biblioteca de Flow: Events, Studio, Edits…) para que el cliente elija sus favoritas
    review    las páginas del documento como JPG para que el cliente apruebe o pida cambios

El cliente abre el enlace y comenta cada archivo en el visor de Drive (para comentar necesita iniciar sesión con
una cuenta de Google; para ver, no). Flow lee esos comentarios (`sync`), clasifica cada uno (`verdict`: aprueba /
pide cambios / nota) y saca el estado de cada archivo (`item_status`). Desde Flow se responde y se resuelve
(`reply`), y se deja de compartir (`stop`: quita el enlace, no borra nada).

Publicar otra vez (`publish`) es incremental: solo sube lo nuevo, sustituye el contenido de lo que cambió (mismo
archivo de Drive: el enlace y los comentarios se conservan) y manda a la papelera de Drive lo que ya no está.

El motor no pinta: recibe `render(item) -> ruta del JPG`; la vista (flow.py) hace el JPG con Qt. `drive` es un
`drive.Drive` (o cualquier objeto con los mismos métodos: las pruebas usan uno en memoria).
"""
from __future__ import annotations

import hashlib
import os
import re
import time
import uuid

KINDS = {"gallery": "Galería", "review": "Revisión"}
ROLE = "commenter"

APPROVE, CHANGE, NOTE = "approve", "change", "note"
VERDICTS = {APPROVE: "Aprobada", CHANGE: "Pide cambios", NOTE: "Nota"}
STATUS = {"pending": "Sin respuesta", "approved": "Aprobada", "changes": "Pide cambios", "noted": "Con notas"}
GALLERY_STATUS = {"pending": "Sin elegir", "approved": "Favorita", "changes": "Descartada", "noted": "Con notas"}

# Orden de las comprobaciones: lo explícito primero («sin cambios» aprueba aunque diga «cambios»; «no me gusta»
# pide cambios aunque diga «me gusta»).
_APPROVE_FIRST = re.compile(r"\b(sin cambios|no tocar|todo (bien|ok|perfecto)|aprobad[ao]s?|aprob[oó]|ok(ay)?|"
                            r"me gusta más|me quedo con)\b", re.I)
_CHANGE = re.compile(r"(\bno me gusta|\bno\b(?! problem)|\bcambi|\bquit|\bmuev|\bcorrig|\bborra|\bmenos\b|\bmás\b|"
                     r"\bmas\b|\bpon(er|ed|la|lo)?\b|\bsustitu|\breemplaz|\bmejor sin\b|\bfalta|\bdescart|"
                     r"[✗✘❌👎])", re.I)
_APPROVE = re.compile(r"(\bs[ií]\b|\bvale\b|\bperfect|\bgenial|\bme gusta|\bme encanta|\bfavorit|\bpreciosa|"
                      r"\bbonita|\bquedan?\b|\bme la quedo|\bestá bien|\besta bien|\belij|\belegid|\bescoj|\bescogid|"
                      r"\bla quiero\b|[✓✔♥❤💖😍👍⭐★])", re.I)


def verdict(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return NOTE
    if _APPROVE_FIRST.search(t):
        return APPROVE
    if _CHANGE.search(t):
        return CHANGE
    if _APPROVE.search(t):
        return APPROVE
    return NOTE


# ------------------------------------------------------------------ modelo
def shares(doc: dict) -> list[dict]:
    return doc.setdefault("shares", [])


def share(doc: dict, sid: str) -> dict | None:
    return next((s for s in shares(doc) if s["id"] == sid), None)


def new_share(doc: dict, kind: str, name: str) -> dict:
    if kind not in KINDS:
        raise ValueError(f"Tipo de compartición desconocido: {kind}")
    s = {"id": "s" + uuid.uuid4().hex[:10], "kind": kind, "name": name.strip() or KINDS[kind],
         "created": time.time(), "published": 0.0, "synced": 0.0, "folder_id": "", "link": "", "shared": False,
         "items": [], "comments": {}}
    shares(doc).append(s)
    return s


def delete_share(doc: dict, sid: str) -> None:
    """Solo lo quita de Flow (Drive no se toca: para eso `stop`)."""
    doc["shares"] = [s for s in shares(doc) if s["id"] != sid]


cfg_dir: str | None = None          # carpeta de datos al publicar (None = la de siempre); las pruebas la cambian


def gallery_items(records: list[dict], cfg_dir: str | None = None) -> list[dict]:
    """Fotos de la biblioteca (registros de `flow_assets`) → elementos de una galería. Las referencias «Solo
    referencia» (`references/`) nunca entran: `omitted(records)` dice cuántas se quedaron fuera. Tampoco lo que
    LIBRARY no deja publicar (`Catalog.privacy`, «no compartir»): `blocked(records)` dice cuáles y por qué."""
    from references import model as RM
    known = RM.ref_only_paths(cfg_dir or _cfg_default())
    out, seen = [], set()
    for r in records:
        if r.get("kind") not in ("photo", "image") or r["id"] in seen:
            continue
        if r.get("path") and RM.is_ref_only(r["path"], "", known):
            continue
        seen.add(r["id"])
        out.append({"key": r["id"], "name": _jpg_name(r.get("name") or r["id"]), "src": r["path"]})
    bad = {n for n, _w in _private(out, cfg_dir)}
    return [it for it in out if it["name"] not in bad]


def _private(items: list[dict], cfg: str | None = None) -> list[tuple[str, str]]:
    """(nombre, motivo) de los elementos de galería que LIBRARY no deja sacar del equipo. La regla es la de
    «Compartir…» de los módulos (`collab.transport.module_share.plan`): la misma para todos."""
    from collab.transport import module_share as MS
    probe = [MS.Item(path=it["src"], name=it["name"], source=it["src"]) for it in items
             if it.get("src") and os.path.isfile(it["src"])]
    if not probe:
        return []
    try:
        p = MS.plan(cfg or cfg_dir or _cfg_default(), probe)
    except Exception:  # noqa: BLE001 - sin LIBRARY no se sabe nada más: lo de siempre
        return []
    return [(n, w) for n, w in p["out"] if "Solo referencia" not in w]


def blocked(records: list[dict], cfg_dir: str | None = None) -> list[tuple[str, str]]:
    """Qué fotos no entran en la galería por privacidad, y por qué (para el aviso)."""
    from references import model as RM
    known = RM.ref_only_paths(cfg_dir or _cfg_default())
    items = [{"key": r["id"], "name": _jpg_name(r.get("name") or r["id"]), "src": r["path"]} for r in records
             if r.get("kind") in ("photo", "image") and r.get("path") and not RM.is_ref_only(r["path"], "", known)]
    return _private(items, cfg_dir)


def blocked_text(out: list[tuple[str, str]]) -> str:
    if not out:
        return ""
    head = ("1 foto no entra" if len(out) == 1 else f"{len(out)} fotos no entran") + " en la galería por privacidad:"
    lines = [f"· {n}: {w}" for n, w in out[:12]]
    if len(out) > 12:
        lines.append(f"· y {len(out) - 12} más")
    return "\n".join([head, *lines])


def omitted(records: list[dict], cfg_dir: str | None = None) -> int:
    """Cuántas de estas fotos son referencias que no se compartirán (para el aviso)."""
    from references import model as RM
    known = RM.ref_only_paths(cfg_dir or _cfg_default())
    return sum(1 for r in records if r.get("path") and RM.is_ref_only(r["path"], "", known))


def _cfg_default() -> str:
    from storage import home as H                # de la persona activa (D-447)
    return H.data()


def review_items(doc: dict, pages: list[int] | None = None) -> list[dict]:
    """Páginas del documento → elementos de una revisión (por id de página: sobreviven a reordenarlas)."""
    idx = range(len(doc["pages"])) if pages is None else pages
    out = []
    for i in idx:
        p = doc["pages"][i]
        label = p.get("name") or f"Página {i + 1}"
        out.append({"key": "p" + str(p["id"]), "name": f"{i + 1:03d} {_safe(label)}.jpg", "page": p["id"]})
    return out


def page_index(doc: dict, item: dict) -> int:
    for i, p in enumerate(doc["pages"]):
        if p["id"] == item.get("page"):
            return i
    return -1


def _safe(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "-", s).strip()[:80] or "archivo"


def _jpg_name(name: str) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name)
    return _safe(stem) + ".jpg"


def file_sig(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ Drive
def _take_out(drive, s: dict, it: dict, tries) -> bool:
    """Saca un archivo del enlace: fuera de la carpeta compartida, comprobado y a la papelera (la papelera de Drive
    sola no quita el acceso a quien tiene el enlace: `drive_people.retire_file`). False si sigue a la vista."""
    from collab.transport import drive_people as DP
    from collab.transport import module_share as MS
    box = drive.ensure_folder(MS.RETIRED, "root")
    if not tries.run(it["name"], DP.retire_file, drive, it["file_id"], box, s.get("folder_id") or "", it["name"]):
        return False
    s["comments"].pop(it["file_id"], None)
    return True


def _left_up(tries) -> RuntimeError:
    from collab.transport import drive_people as DP
    return DP.Blocked("No se ha podido sacar del enlace lo que ya no debe verse (sigue a la vista; se vuelve a "
                      "intentar al publicar otra vez):\n" + "\n".join(tries.failed))


def publish(drive, s: dict, items: list[dict], render, parent: str = "root", progress=None) -> dict:
    """Sube o actualiza la compartición. `items` = la lista deseada (de `gallery_items`/`review_items`);
    `render(item)` devuelve la ruta del JPG que se sube. Devuelve el recuento de lo hecho."""
    if not items:
        raise ValueError("No hay nada que compartir")
    out = _private([it for it in items if it.get("src")], cfg_dir)   # se vuelve a mirar al subir: pudo cambiar
    if out:
        gone = {n for n, _w in out}
        items = [it for it in items if it["name"] not in gone]       # una ya subida se quita del enlace (abajo)
        if not items:
            from collab.transport import drive_people as DP
            tries = DP.Attempts()
            for it in [x for x in s.get("items", []) if x["name"] in gone and x.get("file_id")]:
                if _take_out(drive, s, it, tries):                   # lo ya subido no se queda en el enlace
                    s["items"].remove(it)
            if tries.failed:
                raise _left_up(tries)
            raise ValueError("No queda nada que compartir:\n" + blocked_text(out))
    if not s.get("folder_id"):
        s["folder_id"] = drive.ensure_folder(s["name"], parent)
    old = {it["key"]: it for it in s["items"]}
    stats = {"uploaded": 0, "updated": 0, "unchanged": 0, "removed": 0, "blocked": out}
    new_items = []
    for n, it in enumerate(items):
        if progress:
            progress(n, len(items), it["name"])
        path = render(it)
        sig = file_sig(path)
        prev = old.pop(it["key"], None)
        rec = dict(it)
        if prev and prev.get("manual"):
            rec["manual"] = prev["manual"]
        if prev and prev.get("file_id"):
            rec["file_id"] = prev["file_id"]
            if prev.get("sig") == sig:
                stats["unchanged"] += 1
            else:
                drive.update_content(prev["file_id"], path)
                stats["updated"] += 1
        else:
            rec["file_id"] = drive.upload(path, s["folder_id"])
            stats["uploaded"] += 1
        rec["sig"] = sig
        new_items.append(rec)
    from collab.transport import drive_people as DP
    tries = DP.Attempts()
    for gone in old.values():          # ya no están: fuera del enlace y a la papelera (recuperables), con sus comentarios
        if gone.get("file_id"):
            if _take_out(drive, s, gone, tries):
                stats["removed"] += 1
            else:
                new_items.append(gone)                               # sigue arriba: apuntada, se reintenta
    s["items"] = new_items
    stats["still_shared"] = list(tries.failed)    # no se lanza: lo subido ya está apuntado y no debe perderse
    if not s.get("shared") or not s.get("link"):
        s["link"] = drive.share_link(s["folder_id"], ROLE)
        s["shared"] = True
    s["published"] = time.time()
    if progress:
        progress(len(items), len(items), "")
    return stats


def _comment(c: dict) -> dict:
    replies = [{"id": r.get("id", ""), "author": (r.get("author") or {}).get("displayName", ""),
                "me": bool((r.get("author") or {}).get("me")), "text": r.get("content", ""),
                "time": r.get("createdTime", ""), "action": r.get("action", "")}
               for r in c.get("replies", []) if not r.get("deleted")]
    return {"id": c["id"], "author": (c.get("author") or {}).get("displayName", ""), "text": c.get("content", ""),
            "time": c.get("createdTime", ""), "resolved": bool(c.get("resolved")),
            "verdict": verdict(c.get("content", "")), "replies": replies}


def sync(drive, s: dict, progress=None) -> dict:
    """Lee los comentarios de todos los archivos. Devuelve {nuevos, total}."""
    before = {c["id"] for cs in s["comments"].values() for c in cs}
    out = {}
    items = [it for it in s["items"] if it.get("file_id")]
    for n, it in enumerate(items):
        if progress:
            progress(n, len(items), it["name"])
        out[it["file_id"]] = [_comment(c) for c in drive.comments(it["file_id"])]
    s["comments"] = out
    s["synced"] = time.time()
    total = sum(len(v) for v in out.values())
    return {"new": len({c["id"] for cs in out.values() for c in cs} - before), "total": total}


def reply(drive, s: dict, file_id: str, comment_id: str, text: str, resolve: bool = False) -> None:
    text = text.strip() or ("Hecho." if resolve else "")
    if not text:
        raise ValueError("Escribe la respuesta")
    r = drive.reply(file_id, comment_id, text, resolve)
    for c in s["comments"].get(file_id, []):
        if c["id"] == comment_id:
            c["replies"].append({"id": r.get("id", ""), "author": "", "me": True, "text": text,
                                 "time": r.get("createdTime", ""), "action": "resolve" if resolve else ""})
            if resolve:
                c["resolved"] = True


def stop(drive, s: dict) -> int:
    """Deja de compartir: quita el enlace público de la carpeta (y de los archivos, por si se compartieron
    sueltos). Nada se borra; volver a publicar lo comparte de nuevo con el mismo contenido."""
    n = 0
    if s.get("folder_id"):
        n += drive.unshare(s["folder_id"])
    s["shared"] = False
    s["link"] = ""
    return n


# ------------------------------------------------------------------ estado
def item_comments(s: dict, item: dict) -> list[dict]:
    return s["comments"].get(item.get("file_id", ""), [])


def item_status(s: dict, item: dict) -> str:
    """pending / approved / changes / noted. Si lo has fijado a mano (`set_status`), eso. Si no, manda el último
    comentario con veredicto (aprueba / pide cambios); un cambio pedido y ya resuelto no cuenta."""
    if item.get("manual") in STATUS:
        return item["manual"]
    cs = sorted(item_comments(s, item), key=lambda c: c["time"])
    if not cs:
        return "pending"
    decided = [c for c in cs if c["verdict"] == APPROVE or (c["verdict"] == CHANGE and not c["resolved"])]
    if not decided:
        return "noted"
    return "approved" if decided[-1]["verdict"] == APPROVE else "changes"


def set_status(s: dict, key: str, status: str | None) -> None:
    """Corrige a mano el estado de un archivo (None = volver a lo que dicen los comentarios)."""
    for it in s["items"]:
        if it["key"] == key:
            if status in STATUS:
                it["manual"] = status
            else:
                it.pop("manual", None)


def status_label(s: dict, status: str) -> str:
    return (GALLERY_STATUS if s["kind"] == "gallery" else STATUS)[status]


def summary(s: dict) -> dict:
    out = {k: 0 for k in STATUS}
    for it in s["items"]:
        out[item_status(s, it)] += 1
    out["items"] = len(s["items"])
    out["open"] = sum(1 for cs in s["comments"].values() for c in cs if not c["resolved"])
    return out


def summary_text(s: dict) -> str:
    m = summary(s)
    lab = GALLERY_STATUS if s["kind"] == "gallery" else STATUS
    parts = [f"{m['items']} archivos"] + [f"{m[k]} {lab[k].lower()}" for k in ("approved", "changes", "noted",
                                                                                 "pending") if m[k]]
    if m["open"]:
        parts.append(f"{m['open']} comentarios abiertos")
    return " · ".join(parts)


def favorites(s: dict) -> list[str]:
    """Claves (ids de la biblioteca) de las fotos aprobadas/favoritas del cliente."""
    return [it["key"] for it in s["items"] if item_status(s, it) == "approved"]


def apply_favorites(lib, s: dict, tag: str = "") -> int:
    """Marca en la biblioteca de Flow las favoritas del cliente (favorita + etiqueta). Devuelve cuántas."""
    ids = [k for k in favorites(s) if k in lib.assets]
    if ids:
        lib.set_meta(ids, favorite=True, add_tag=tag or f"cliente: {s['name']}")
    return len(ids)


def report_text(s: dict) -> str:
    """Resumen legible (para copiar o guardar): estado y comentarios de cada archivo."""
    lines = [f"{KINDS[s['kind']]}: {s['name']}", summary_text(s)]
    if s.get("link"):
        lines.append(f"Enlace: {s['link']}")
    for it in s["items"]:
        lines.append("")
        lines.append(f"{it['name']} — {status_label(s, item_status(s, it))}")
        for c in sorted(item_comments(s, it), key=lambda c: c["time"]):
            mark = "✓ " if c["resolved"] else ""
            lines.append(f"  {mark}{c['author'] or 'Cliente'}: {c['text']}")
            for r in c["replies"]:
                lines.append(f"     ↳ {'Tú' if r['me'] else r['author']}: {r['text']}")
    return "\n".join(lines)

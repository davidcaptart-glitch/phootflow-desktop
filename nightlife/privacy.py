"""Alguien pide que quites sus fotos (N8, sin Qt), y el registro del evento.

`retire` marca las fotos («Retirada»: no vuelven a salir en ninguna galería ni entrega de este evento), las saca de lo que ya
está compartido y manda a la Papelera las copias que hizo la entrega, si siguen intactas. Los originales y lo editado en
Events, Studio o Edits se quedan. Lo que no se puede quitar de Drive (sin conexión) queda en `doc["pending"]` y se
reintenta (`retry`): nunca se da por quitado lo que sigue a la vista. Lo que alguien ya descargó no lo puede quitar el
programa: `message` da el texto para pedirlo.

El **registro** es un archivo aparte del proyecto al que solo se añade (`registro.jsonl`): ni Ctrl+Z ni volver a una versión
lo cambian. Está solo en este equipo y no sale con el evento al duplicarlo."""
from __future__ import annotations

import json
import os
import time

import nightlife.delivery as ND
import nightlife.model as NM
from workspaces import photo_delivery as FD
from textos import claro

LOG = "registro.jsonl"
KINDS = {"withdraw": "Retirada", "back": "Devuelta", "gallery": "Galería enviada", "answer": "Respuesta", "delivery": "Entrega",
         "close": "Acceso quitado", "pending": "Sin quitar todavía", "minor": "Menores"}


# ------------------------------------------------------------------ registro
def _log_path(cfg: str, doc: dict) -> str:
    from nightlife.store import STORE
    return os.path.join(STORE.project_dir(cfg, doc["id"]), LOG)


def log(cfg: str, doc: dict, kind: str, what: str, detail: str = "", now: float | None = None) -> None:
    path = _log_path(cfg, doc)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.time() if now is None else now, "kind": kind, "what": what, "detail": detail},
                           ensure_ascii=False) + "\n")


def read_log(cfg: str, doc: dict) -> list[dict]:
    """Lo último, primero. Una línea a medias (un corte de luz) no tapa las demás."""
    out = []
    try:
        with open(_log_path(cfg, doc), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("kind") in KINDS:
                    out.append(r)
    except OSError:
        pass
    return out[::-1]


def log_pdf(cfg: str, doc: dict, path: str) -> str:
    """El registro en PDF (A4), para guardarlo o enseñarlo."""
    from html import escape

    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument
    rows = "".join(f"<tr><td>{time.strftime('%d/%m/%Y %H:%M', time.localtime(r['at']))}</td><td><b>{KINDS[r['kind']]}</b></td>"
                   f"<td>{escape(r['what'])}</td><td>{escape(r['detail'])}</td></tr>" for r in reversed(read_log(cfg, doc)))
    part = path + ".part"
    w = QPdfWriter(part)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(15, 15, 15, 15),
                                QPageLayout.Millimeter))
    w.setResolution(120)
    w.setTitle(f"Registro de {doc['name']}")
    d = QTextDocument()
    d.setHtml(f"<h2>Registro de {escape(doc['name'])}</h2><p>{escape(doc['venue']['name'])} {doc['date']} · sacado el "
              f"{time.strftime('%d/%m/%Y %H:%M')}</p><table cellpadding='5' width='100%'>{rows}</table>")
    d.print_(w)
    del w
    os.replace(part, path)
    return path


# ------------------------------------------------------------------ dónde están
def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def _of_events(doc: dict, path: str, by_stem: dict) -> str:
    """La foto original de un archivo que Events compartió, si es de una sesión de este evento."""
    k = _norm(path)
    for s in doc["sessions"]:
        if k.startswith(_norm(s["folder"]) + os.sep) or s["out"] and k.startswith(_norm(s["out"]) + os.sep):
            return by_stem.get((s["id"], os.path.splitext(os.path.basename(k))[0]), "")
    return ""


def _links(cfg: str, doc: dict, photos=()) -> tuple[list, list]:
    """(los de este evento, los demás) vivos, cada uno con {original normalizado: nº de archivos} en `has`. De lo que
    compartió Events solo se buscan `photos`."""
    from collab.transport import drive as LD
    from collab.transport import drive_inbox as DI
    if not FD._db(cfg):
        return [], []
    ln = LD.Links.for_cfg(cfg)
    own, other = [], []
    by_stem = {(p["session"]["id"], os.path.normcase(p["stem"])): p["path"] for p in photos}
    try:
        for r in ln.all(active_only=True):
            has: dict = {}
            for f in DI.files_of(ln.st, r["id"]):
                src = f["path"].split("#", 1)[0]
                if r["origin"] == "events":
                    src = _of_events(doc, src, by_stem)
                if src:
                    has[_norm(src)] = has.get(_norm(src), 0) + 1
            mine = r["origin"] == ND.MODULE and r["origin_ref"].startswith(doc["id"])
            (own if mine else other).append(dict(r, has=has))
    finally:
        ln.close()
    return own, other


def _copies(doc: dict, paths: set) -> list[tuple[dict, dict]]:
    return [(d, f) for d in doc["deliveries"] for f in d.get("files") or [] if _norm(f["source"]) in paths]


def where(cfg: str, doc: dict, photos: list[dict]) -> dict:
    """De dónde se quitarían, sin tocar nada: {links: [(título, nº)], copies: [(a quién, nº)], other: [(título, nº)]}.
    `other` = compartidas desde otro sitio de PhootFlow: se dicen, no se tocan."""
    paths = {_norm(p["path"]) for p in photos}
    own, other = _links(cfg, doc, photos)

    def hit(rs):
        return [(r["title"], n) for r in rs if (n := len(paths & set(r["has"])))]
    by: dict = {}
    for d, f in _copies(doc, paths):
        if os.path.isfile(f["path"]):
            by[d["name"]] = by.get(d["name"], 0) + 1
    return {"links": hit(own), "copies": list(by.items()), "other": hit(other)}


# ------------------------------------------------------------------ quitarlas
def _take_out(cfg: str, drive, rec: dict, paths: set) -> int:
    """Saca esas fotos de un enlace. Si no queda ninguna, se cierra entero."""
    from collab.transport import module_share as MS
    from collab.transport import person_share as PSH
    here = paths & set(rec["has"])
    if here == set(rec["has"]):
        FD.close(cfg, drive, rec, "fotos retiradas")
        return len(here)
    if rec["kind"] == "private":
        PSH.remove_sources(drive, cfg, rec["origin_ref"], here)
    else:
        MS.remove_sources(drive, cfg, rec, here)
    return len(here)


def _trash(paths: list[str]) -> None:
    import engine as E
    E.send_to_trash(paths)


def retire(cfg: str, doc: dict, photos: list[dict], who: str, drive=None, send=None) -> dict:
    """{links: [(título, nº)], pending: [(título, motivo)], done: nº de copias, kept: [(ruta, motivo)], told: [a quién]}.
    Primero se marcan: pase lo que pase con Drive, no vuelven a salir."""
    now, batch = time.time(), NM.new_id("w")
    who = who.strip() or "Alguien"
    paths = {_norm(p["path"]) for p in photos}
    for p in photos:
        doc["withdrawn"][p["key"]] = {"at": now, "who": who[:120], "id": batch}
    res = {"id": batch, "links": [], "pending": [], "done": 0, "kept": [], "told": []}
    own, _other = _links(cfg, doc)
    keys = {p["key"] for p in photos}
    names = {g["ref"]: g["name"] for g in doc["galleries"] if g.get("ref")}
    names.update({d["ref"]: d["name"] for d in doc["deliveries"] if d.get("ref")})
    for rec in own:
        n = len(paths & set(rec["has"]))
        if not n:
            continue
        res["told"].append((names.get(rec["origin_ref"], rec["title"]), n))
        try:
            if drive is None:
                raise OSError("sin conexión con Drive")
            _take_out(cfg, drive, rec, paths)
            res["links"].append((rec["title"], n))
        except Exception as e:  # noqa: BLE001 - se dice y se reintenta
            res["pending"].append((rec["title"], str(e)))
            _pend(doc, rec, paths & set(rec["has"]), str(e))
    for g in doc["galleries"]:
        g["photos"] = [k for k in g.get("photos") or [] if k not in keys]
    go = []
    for _d, f in _copies(doc, paths):
        if FD.same_file(f):
            go.append(f["path"])
        elif os.path.isfile(f["path"]):
            res["kept"].append((f["path"], "ha cambiado después de hacerla: bórrala tú si toca"))
    err = ""
    if go:
        try:
            (send or _trash)(go)
        except OSError as e:
            err = str(e)
    gone = {_norm(p) for p in go if not os.path.exists(p)}            # lo que diga el disco, no lo que diga la orden
    res["kept"] += [(p, err or "no se ha podido mandar a la Papelera") for p in go if _norm(p) not in gone]
    res["done"] = len(gone)
    for d in doc["deliveries"]:
        d["files"] = [f for f in d.get("files") or [] if _norm(f["path"]) not in gone]
    doc["deliveries"] = [d for d in doc["deliveries"] if d["files"] or d.get("ref")]
    log(cfg, doc, "withdraw", f"{len(photos)} fotos de «{who}»", _count(res))
    for t, _w in res["pending"]:
        log(cfg, doc, "pending", t, "se volverá a intentar")
    return res


def _count(res: dict) -> str:
    bits = [f"{len(res['links'])} compartidos"] if res["links"] else []
    bits += [f"{res['done']} copias"] if res["done"] else []
    bits += [f"{len(res['kept'])} copias sin borrar"] if res["kept"] else []
    return " y ".join(bits) or "no estaban en ningún sitio"


def _pend(doc: dict, rec: dict, paths: set, why: str) -> None:
    old = next((x for x in doc["pending"] if x["link"] == rec["id"]), None)
    if old is None:
        old = {"link": rec["id"], "title": rec["title"], "paths": []}
        doc["pending"].append(old)
    old["paths"] = sorted(set(old["paths"]) | paths)
    old["why"] = why[:300]


def retry(cfg: str, doc: dict, drive) -> tuple[int, int]:
    """(quitadas, enlaces que siguen pendientes). Un enlace que ya no está abierto deja de estar pendiente."""
    if not doc["pending"] or drive is None:
        return 0, len(doc["pending"])
    own = {r["id"]: r for r in _links(cfg, doc)[0]}
    n, left = 0, []
    for x in doc["pending"]:
        rec = own.get(x["link"])
        todo = set(x["paths"]) & set(rec["has"]) if rec else set()
        if not todo:
            continue
        try:
            n += _take_out(cfg, drive, rec, todo)
            log(cfg, doc, "withdraw", x["title"], f"{len(todo)} fotos que estaban pendientes")
        except Exception as e:  # noqa: BLE001
            left.append(dict(x, why=str(e)[:300]))
    doc["pending"] = left
    return n, len(left)


def give_back(cfg: str, doc: dict, keys) -> int:
    """«Te equivocaste de foto»: vuelve a estar disponible. No se reenvía nada."""
    gone = [k for k in keys if doc["withdrawn"].pop(k, None) is not None]
    if gone:
        log(cfg, doc, "back", f"{len(gone)} fotos", "disponibles otra vez; no se ha reenviado nada")
    return len(gone)


def message(doc: dict, res: dict) -> str:
    n = max((x for _w, x in res["told"]), default=0)
    if not n:
        return ""
    return (f"Hola:\n\nUna persona que sale en las fotos de {doc['name']} nos ha pedido que las quitemos. Ya no están en lo "
            f"que te compartí. Si descargaste alguna, bórrala, por favor, y no la publiques: "
            f"{'era una foto' if n == 1 else f'eran hasta {n} fotos'} de esa noche. Si ya la has publicado, "
            "retírala.\n\nGracias.")


# ------------------------------------------------------------------ evento privado
def open_links(cfg: str, doc: dict) -> list[dict]:
    """Lo que está abierto a cualquiera con el enlace (galerías y entregas; las de por correo no)."""
    return [r for r in _links(cfg, doc)[0] if r["kind"] != "private"]


def close_open(cfg: str, doc: dict, drive) -> tuple[int, list[str]]:
    """Cierra lo abierto al pasar el evento a privado. (cuántos, los que no se han podido)."""
    n, bad = 0, []
    for rec in open_links(cfg, doc):
        try:
            if drive is None:
                raise OSError("sin conexión con Drive")
            FD.close(cfg, drive, rec, "evento privado")
            log(cfg, doc, "close", rec["title"], "el evento es privado")
            n += 1
        except Exception as e:  # noqa: BLE001 - se dice; los demás siguen
            bad.append(f"{rec['title']}: {claro(e)}")
    return n, bad


# ------------------------------------------------------------------ menores
def mark_minors(cfg: str, doc: dict, keys, signer: str | None) -> None:
    """`signer` '' = sale un menor y nadie ha firmado; un nombre = quién firma; None = no sale ningún menor."""
    keys = list(keys)
    for k in keys:
        doc["minor_photos"].pop(k, None)
        if signer is not None:
            doc["minor_photos"][k] = signer.strip()[:120]
    log(cfg, doc, "minor", f"{len(keys)} fotos", "sin menores" if signer is None else f"firma {signer}" if signer else
        "sin firma: no salen")

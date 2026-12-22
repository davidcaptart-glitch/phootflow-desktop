"""FLOW · comentarios sin leer de las comparticiones (sin interfaz).

Lo que ha escrito el cliente desde la última vez que se miró: comentarios nuevos y respuestas nuevas de otros (las
tuyas no cuentan). `s["seen"]` guarda, por comentario, cuántas respuestas de otros había al verlo; un comentario que
no está ahí es nuevo. `check(drive, doc)` sincroniza las comparticiones publicadas (`flow_share.sync`) y devuelve lo
que hay sin leer, para que la ventana avise (bandeja de Windows, insignia en la pestaña) o lo haga en segundo plano
cada cierto tiempo; `mark_seen` lo da por visto (todo, una compartición o un archivo).
La primera vez que se usa en una compartición que ya tenía comentarios, lo anterior se da por visto (`baseline`).

COLLABORATION C3: `check` deja además lo sincronizado en la bandeja común (`collab.inbox`, por
`collab.transport.drive_inbox.from_flow`), como propuestas que confirma el dueño; lo que ya había la primera vez
entra como leído. Si la bandeja falla, el aviso de Flow sigue igual.
"""
from __future__ import annotations

import time

import flow_share as SH


def _others(c: dict) -> int:
    return sum(1 for r in c.get("replies", []) if not r.get("me"))


def _seen(s: dict) -> dict:
    seen = s.get("seen")
    if not isinstance(seen, dict):
        seen = s["seen"] = {}
    return seen


def baseline(s: dict) -> None:
    """Da por visto todo lo que hay (al empezar a vigilar una compartición antigua)."""
    seen = _seen(s)
    for cs in s.get("comments", {}).values():
        for c in cs:
            seen[c["id"]] = _others(c)
    s["seen_at"] = time.time()


def unread(s: dict) -> list[dict]:
    """[{item, comment, kind: "new"|"reply", n}] de una compartición, en orden de fecha."""
    if "seen" not in s:
        baseline(s)
        return []
    seen = _seen(s)
    by_file = {it.get("file_id"): it for it in s.get("items", []) if it.get("file_id")}
    out = []
    for fid, cs in s.get("comments", {}).items():
        it = by_file.get(fid)
        if not it:
            continue
        for c in cs:
            if c["id"] not in seen:
                out.append({"item": it, "comment": c, "kind": "new", "n": 1 + _others(c), "time": c["time"]})
            elif _others(c) > seen[c["id"]]:
                last = max((r["time"] for r in c["replies"] if not r.get("me")), default=c["time"])
                out.append({"item": it, "comment": c, "kind": "reply", "n": _others(c) - seen[c["id"]],
                            "time": last})
    return sorted(out, key=lambda u: u["time"])


def unread_count(doc: dict) -> int:
    return sum(u["n"] for s in SH.shares(doc) for u in unread(s))


def mark_seen(s: dict, file_id: str | None = None, cfg_dir: str | None = None) -> int:
    """Da por visto lo de la compartición (o solo lo de un archivo). Devuelve cuántos comentarios marcó.
    Con `cfg_dir`, lo mismo en la bandeja común: leído en Flow = leído allí (un solo contador)."""
    if cfg_dir:
        _seen_in_inbox(cfg_dir, s["id"], file_id)
    seen = _seen(s)
    n = 0
    for fid, cs in s.get("comments", {}).items():
        if file_id and fid != file_id:
            continue
        for c in cs:
            if seen.get(c["id"]) != _others(c):
                seen[c["id"]] = _others(c)
                n += 1
    s["seen_at"] = time.time()
    return n


def check(drive, doc: dict, progress=None) -> list[dict]:
    """Sincroniza las comparticiones publicadas del documento y devuelve [{share, unread: [...]}] con algo nuevo.
    Lo que falle en una (red, permisos) no para las demás: va en `error`."""
    out = []
    for s in SH.shares(doc):
        if not s.get("folder_id") or not any(it.get("file_id") for it in s.get("items", [])):
            continue
        first = "seen" not in s
        try:
            SH.sync(drive, s, progress)
        except Exception as e:
            out.append({"share": s, "unread": [], "error": str(e)})
            continue
        _to_inbox(drive, doc, s, first)
        if first:
            baseline(s)
            continue
        u = unread(s)
        if u:
            out.append({"share": s, "unread": u})
    return out


def _to_inbox(drive, doc: dict, s: dict, first: bool) -> int:
    """Lo sincronizado de una compartición, a la bandeja común (nunca hace fallar el aviso de Flow)."""
    try:
        from collab import inbox as IB
        from collab.transport import drive_inbox as DI
        from collab.transport import flow_compat as FC
        cfg = FC.cfg_dir or getattr(drive, "cfg", None)
        if not cfg:
            return 0
        box = IB.Inbox.for_cfg(cfg)
        try:
            before = {r["id"] for r in box.items(states=(), origin="flow", link_id=s["id"])}
            n = DI.from_flow(box, {"shares": [s]})
            if first and n:                    # lo de antes de vigilar la compartición: en la bandeja, ya leído
                box.mark_seen([r["id"] for r in box.items(origin="flow", link_id=s["id"]) if r["id"] not in before])
            return n
        finally:
            box.close()
    except Exception:  # noqa: BLE001 - la bandeja nunca tumba el aviso de Flow
        return 0


def _seen_in_inbox(cfg_dir: str, share_id: str, file_id: str | None) -> int:
    """Las propuestas nuevas de esa compartición (o de ese archivo) pasan a leídas; nunca falla."""
    try:
        from collab import inbox as IB
        box = IB.Inbox.for_cfg(cfg_dir)
        try:
            ids = [r["id"] for r in box.items(states=(IB.NEW,), origin="flow", link_id=share_id)
                   if not file_id or r["file_id"] == file_id]
            return box.mark_seen(ids) if ids else 0
        finally:
            box.close()
    except Exception:  # noqa: BLE001 - la bandeja nunca tumba Flow
        return 0


def message(doc: dict, found: list[dict]) -> str:
    """Una línea para el aviso: «Ana: 2 comentarios nuevos en «Revisión del álbum» (pág. 3, 7)»."""
    parts = []
    for f in found:
        u = f["unread"]
        if not u:
            continue
        n = sum(x["n"] for x in u)
        who = sorted({x["comment"]["author"] for x in u if x["kind"] == "new"} |
                     {r["author"] for x in u if x["kind"] == "reply" for r in x["comment"]["replies"][-x["n"]:]
                      if not r.get("me")})
        where = []
        for x in u:
            k = SH.page_index(doc, x["item"])
            label = f"pág. {k + 1}" if k >= 0 else x["item"]["name"].rsplit(".", 1)[0]
            if label not in where:
                where.append(label)
        lead = (", ".join(w for w in who if w) + ": ") if any(who) else ""
        parts.append(f"{lead}{n} {'comentario nuevo' if n == 1 else 'comentarios nuevos'} en «{f['share']['name']}»"
                     f" ({', '.join(where[:6])}{'…' if len(where) > 6 else ''})")
    return " · ".join(parts)

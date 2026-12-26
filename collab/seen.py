"""Qué ha visto cada persona de COLLABORATION (D-233, sin Qt): el número y el punto del botón «Colaboración ▴».

Cuenta (`KINDS`), de lo que hay en `colab.db`:
- `reply`: respuestas de clientes en la bandeja que esperan decisión (`collab.inbox`, nuevas o leídas sin decidir);
- `comment`: comentarios de revisiones de otros, abiertos (`collab.review`);
- `mention`: comentarios abiertos que te mencionan (cuentan como mención, no también como comentario);
- `expiring`: enlaces que caducan en los próximos 7 días (`collab.transport.drive.Links`; prorrogarlo es otro aviso);
- `pending`: accesos que se quisieron quitar y siguen pendientes.

Reglas:
- **Lo tuyo nunca cuenta**: comentarios escritos por ti (`me`, y el dueño «Tú»).
- **Visto** = por persona y elemento (tabla `seen`): `mark_seen()` al abrir el panel (todo lo que hay), `mark_file(ruta)`
  al abrir ese archivo (lo suyo). Lo visto deja de sumar al número.
- **Lo que espera decisión** (`reply`, `pending`) sigue como **punto** hasta decidirlo, aunque ya se haya visto.
- `summary` es rápido (consultas sobre índices, sin abrir Drive) y **sin `colab.db` no crea nada** (devuelve ceros).
  La barra lo pide en un hilo (`summary_async`): nunca la frena.
"""
from __future__ import annotations

import os
import threading
import time

from collab.review import OWNER  # noqa: F401 - se usaba desde aquí

KINDS = ("reply", "comment", "mention", "expiring", "pending")
NEEDS_DECISION = ("reply", "pending")
WARN_DAYS = 7
DAY = 86400.0
_WORDS = {"reply": ("respuesta", "respuestas"), "comment": ("comentario", "comentarios"),
          "mention": ("mención", "menciones"), "expiring": ("enlace caduca", "enlaces caducan"),
          "pending": ("acceso pendiente de quitar", "accesos pendientes de quitar")}

_DDL = """
create table if not exists seen (
    principal text not null, kind text not null, item text not null, at real not null,
    primary key (principal, kind, item));
"""


def db_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "colaboracion", "colab.db")


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)) if p else ""


def text_of(parts: dict) -> str:
    """«3 respuestas · 1 comentario · 1 enlace caduca» (solo lo que hay)."""
    out = []
    for k in KINDS:
        n = parts.get(k, 0)
        if n:
            one, many = _WORDS[k]
            out.append(f"{n} {one if n == 1 else many}")
    return " · ".join(out)


class Seen:
    def __init__(self, store, me: str | None = None, person_fn=None):
        self.st = store
        with self.st._lock:
            self.st._db.executescript(_DDL)
        from collab import identity as ID
        self.who = ID.Who(store, person_fn)
        self.me = me or self.who.me                       # la persona que ha entrado (D-447), o «Tú» sin cuenta

    @classmethod
    def open(cls, cfg_dir: str, me: str | None = None) -> "Seen | None":
        """None si en este equipo no hay nada compartido (no se crea `colab.db`)."""
        if not os.path.isfile(db_path(cfg_dir)):
            return None
        from collab.store import Store
        return cls(Store(db_path(cfg_dir)), me)

    def close(self) -> None:
        self.st.close()

    # ------------------------------------------------------------------ lo que hay
    def _tables(self) -> set:
        return {r["name"] for r in self.st.q("select name from sqlite_master where type = 'table'")}

    def items(self, now: float | None = None) -> list[dict]:
        """Todo lo que cuenta ahora: {kind, ref, title, text, path, at, decide (espera decisión), seen}."""
        now = time.time() if now is None else now
        t = self._tables()
        out: list[dict] = []
        if "inbox_item" in t:
            for r in self.st.q("select * from inbox_item where state in ('new', 'seen') order by received"):
                out.append({"kind": "reply", "ref": r["id"], "title": r["title"], "text": r["text"],
                            "who": r["author"], "path": r["shown"] or r["path"], "at": r["received"],
                            "origin": r["origin"], "link_id": r["link_id"]})
        if "review_comment" in t:
            import json
            mine = {self.me} | (self.who.mine() if self.me == self.who.me else set())
            for r in self.st.q("select c.*, q.title qtitle, q.origin qorigin, q.link_id qlink, "
                               "coalesce(i.path, '') ipath, coalesce(i.title, '') ititle from review_comment c "
                               "join review_request q on q.id = c.review_id "
                               "left join review_item i on i.review_id = c.review_id and i.key = c.key "
                               "where c.status = 'open' and q.state != 'archived' order by c.created"):
                if r["author"] in mine:
                    continue                                     # lo tuyo nunca cuenta
                kind = "mention" if self.me in json.loads(r["mentions"] or "[]") else "comment"
                out.append({"kind": kind, "ref": r["id"], "title": r["ititle"] or r["qtitle"], "text": r["body"],
                            "who": r["author"], "path": r["ipath"], "at": r["created"], "origin": r["qorigin"],
                            "link_id": r["qlink"], "review": r["review_id"]})
        if "drive_link" in t:
            for r in self.st.q("select * from drive_link where revoked_at is null and expires is not null and "
                               "expires > ? and expires <= ? order by expires", (now, now + WARN_DAYS * DAY)):
                left = max(0, int(-(-(r["expires"] - now) // DAY)))
                out.append({"kind": "expiring", "ref": f"{r['id']}@{r['expires']}", "title": r["title"],
                            "text": f"Caduca en {left} día{'s' if left != 1 else ''}", "who": "", "path": "",
                            "at": r["expires"], "origin": r["origin"], "link_id": r["id"]})
            for r in self.st.q("select * from drive_link where revoked_at is null and revoked_why like 'pendiente%' "
                               "order by updated"):
                out.append({"kind": "pending", "ref": f"{r['id']}#pending", "title": r["title"],
                            "text": "Pendiente de quitar el acceso", "who": "", "path": "", "at": r["updated"],
                            "origin": r["origin"], "link_id": r["id"]})
        seen = {(r["kind"], r["item"]) for r in self.st.q("select kind, item from seen where principal = ?",
                                                         (self.me,))}
        for it in out:
            it["decide"] = it["kind"] in NEEDS_DECISION
            it["seen"] = (it["kind"], it["ref"]) in seen
        return out

    def summary(self, now: float | None = None) -> dict:
        """{count (sin ver), dot (algo espera decisión), parts {kind: n sin ver}, text, decide (n)}."""
        its = self.items(now)
        parts = {k: 0 for k in KINDS}
        for it in its:
            if not it["seen"]:
                parts[it["kind"]] += 1
        decide = sum(1 for it in its if it["decide"])
        return {"count": sum(parts.values()), "dot": decide > 0, "decide": decide, "parts": parts,
                "text": text_of(parts)}

    # ------------------------------------------------------------------ marcar
    def _mark(self, its) -> int:
        now = time.time()
        n = 0
        with self.st.tx() as db:
            for it in its:
                if not it["seen"]:
                    db.execute("insert or ignore into seen values (?, ?, ?, ?)", (self.me, it["kind"], it["ref"], now))
                    n += 1
        return n

    def mark_seen(self) -> int:
        """Abrir el panel: todo lo de ahora queda visto (lo que espera decisión sigue como punto)."""
        return self._mark(self.items())

    def mark_file(self, path: str) -> int:
        """Abrir un archivo: lo suyo queda visto."""
        p = _norm(path)
        return self._mark([it for it in self.items() if it["path"] and _norm(it["path"]) == p]) if p else 0


def summary(cfg_dir: str, me: str | None = None, now: float | None = None) -> dict:
    """Para la barra. Nunca lanza; sin `colab.db`, ceros (y no crea nada)."""
    empty = {"count": 0, "dot": False, "decide": 0, "parts": {k: 0 for k in KINDS}, "text": ""}
    try:
        s = Seen.open(cfg_dir, me)
    except Exception:  # noqa: BLE001
        return empty
    if s is None:
        return empty
    try:
        return s.summary(now)
    except Exception:  # noqa: BLE001 - la barra nunca se cae por esto
        return empty
    finally:
        s.close()


def summary_async(cfg_dir: str, done, me: str | None = None) -> threading.Thread:
    """`summary` en un hilo; `done(resumen)` desde ese hilo (quien pinte, que lo pase al principal)."""
    t = threading.Thread(target=lambda: done(summary(cfg_dir, me)), name="collab-seen", daemon=True)
    t.start()
    return t


def mark(cfg_dir: str, path: str | None = None, me: str | None = None) -> int:
    """`mark_seen` (sin ruta) o `mark_file(ruta)`; sin `colab.db` no hace nada."""
    try:
        s = Seen.open(cfg_dir, me)
    except Exception:  # noqa: BLE001
        return 0
    if s is None:
        return 0
    try:
        return s.mark_file(path) if path else s.mark_seen()
    finally:
        s.close()

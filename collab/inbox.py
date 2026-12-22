"""Bandeja de COLLABORATION (C3, sin Qt): lo que vuelve del cliente, siempre como **propuesta** (D-20).

Lo que el cliente escribe en Drive (comentarios y respuestas en las fotos de una entrega de Events, una galería o una
revisión de Flow) llega aquí como `inbox_item`, una sola vez por comentario o respuesta (`propose`, por sus ids de
Drive). Lo que se deduce del texto (`flow_share.verdict`: elegida / pide cambios / nota) es solo la **sugerencia**:
nada se aplica hasta que el dueño lo confirma, y al confirmar puede elegir otra acción.

Al confirmar (`confirm`):
- «Elegida» (`SELECT`) → `ratings.client` de la foto (lo ven Studio, el XMP, la biblioteca de Flow y LIBRARY) y la
  foto entra en la selección del cliente de ese enlace (`selection`, con su propósito).
- «Pide cambios» (`RETOUCH`) → una tarea «retocar» abierta (`task`) con el texto del cliente.
- «Nota» → solo se da por leída.
Cada confirmación guarda lo que había antes (`effect`) y `undo` lo devuelve: la marca del cliente vuelve a como
estaba (si otra propuesta confirmada sigue eligiendo esa foto, se queda), la foto sale de la selección y la tarea se
cancela. Descartar (`dismiss`) no cambia nada. Todo pasa por el registro de actividad (solo añadir).

Lo que Drive no permite, y la interfaz debe decir: el cliente no «selecciona» en Drive, comenta; la elección es
siempre una lectura de su texto que confirma el dueño, y su nombre es el de su cuenta de Google, sin verificar.
"""
from __future__ import annotations

import json
import os
import time

from collab import model as M
from collab.store import Store

SELECT, RETOUCH, NOTE = "select", "retouch", "note"
ACTIONS = {SELECT: "Elegida por el cliente", RETOUCH: "Pide cambios", NOTE: "Nota"}
NEW, SEEN, CONFIRMED, DISMISSED, UNDONE = "new", "seen", "confirmed", "dismissed", "undone"
STATES = {NEW: "Por decidir", SEEN: "Leída", CONFIRMED: "Confirmada", DISMISSED: "Descartada", UNDONE: "Deshecha"}
OPEN = (NEW, SEEN)
PURPOSES = {"favorites": "Favoritas", "album": "Álbum", "retouch": "Retoque", "print": "Impresión"}
TASK_STATES = {"open": "Por hacer", "done": "Hecha", "cancelled": "Cancelada"}
DRIVE_LIMITS = ("En Drive el cliente no elige: comenta. Lo que se lee en su comentario es una propuesta que confirmas tú.",
                "El nombre del cliente es el de su cuenta de Google; Drive no lo verifica.")

_DDL = """
create table if not exists inbox_item (
    id text primary key, source text not null default 'drive', origin text not null, link_id text not null default '',
    file_id text not null default '', comment_id text not null default '', reply_id text not null default '',
    path text not null default '', title text not null default '', author text not null default '',
    text text not null default '', at text not null default '', received real not null,
    suggestion text not null, hint text not null default '', version text not null default '',
    shown text not null default '',
    action text not null default '', state text not null default 'new',
    decided_at real, effect text not null default '{}',
    unique (source, file_id, comment_id, reply_id));
create index if not exists inbox_state on inbox_item (state, received);
create table if not exists selection (
    id text primary key, origin text not null, link_id text not null default '', purpose text not null,
    title text not null default '', created real not null, unique (origin, link_id, purpose));
create table if not exists selection_item (
    selection_id text not null references selection(id) on delete cascade, path text not null,
    inbox_id text not null default '', added real not null, removed_at real, primary key (selection_id, path));
create table if not exists task (
    id text primary key, kind text not null, path text not null default '', title text not null default '',
    text text not null default '', origin text not null default '', link_id text not null default '',
    inbox_id text not null default '', version text not null default '', shown text not null default '',
    state text not null default 'open',
    created real not null, done_at real);
create index if not exists task_state on task (state, created);
"""


MIXED = "Dice que le gusta y pide cambios a la vez: decide tú."
_NO_LIKE = None


def read_text(text: str) -> tuple[str, str]:
    """(acción sugerida, por qué) de lo que escribió el cliente (`flow_share.verdict`). Solo sugerencia. Si dice
    las dos cosas («me encanta, pero más clara») no se sugiere nada: nunca una elegida por adivinar."""
    global _NO_LIKE
    import re
    import flow_share as FS
    t = (text or "").strip()
    v = FS.verdict(t)
    if v == FS.CHANGE and not FS._APPROVE_FIRST.search(t):
        if _NO_LIKE is None:
            _NO_LIKE = re.compile(r"\bno me gusta\b", re.I)
        if FS._APPROVE.search(_NO_LIKE.sub(" ", t)):           # «no me gusta» no cuenta como «me gusta»
            return NOTE, MIXED
    return (SELECT if v == FS.APPROVE else RETOUCH if v == FS.CHANGE else NOTE), ""


def suggestion_of(text: str) -> str:
    return read_text(text)[0]


def file_version(path: str) -> str:
    """Huella del contenido (MD5, la misma que da Drive en `md5Checksum`); "" si no se puede leer."""
    import hashlib
    try:
        h = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


class Inbox:
    def __init__(self, store: Store):
        self.st = store
        with self.st._lock:
            self.st._db.executescript(_DDL)
            for table, col in (("inbox_item", "hint"), ("inbox_item", "version"), ("inbox_item", "shown"),
                               ("task", "version"), ("task", "shown")):
                cols = {r[1] for r in self.st._db.execute(f"pragma table_info({table})")}
                if col not in cols:                               # bandejas de la primera versión de C3a
                    self.st._db.execute(f"alter table {table} add column {col} text not null default ''")

    @classmethod
    def for_cfg(cls, cfg_dir: str) -> "Inbox":
        return cls(Store.for_cfg(cfg_dir))

    def close(self) -> None:
        self.st.close()

    # ------------------------------------------------------------------ llegar
    def propose(self, origin: str, file_id: str, comment_id: str, text: str, *, reply_id: str = "",
                link_id: str = "", path: str = "", title: str = "", author: str = "", at: str = "",
                suggestion: str | None = None, version: str | None = None, shown: str = "",
                now: float | None = None) -> dict | None:
        """Anota lo que escribió el cliente. Devuelve la propuesta nueva o None si ya estaba (mismo comentario o
        respuesta de Drive): recoger dos veces no duplica nada y lo ya decidido no vuelve. `version` = la huella
        de lo que vio el cliente (el `md5Checksum` de Drive); sin ella, la del archivo de este equipo ahora.
        `shown` = el archivo que vio el cliente si no es el que se marca (la foto de Entrega de su original)."""
        if not file_id or not comment_id:
            raise ValueError("Falta el archivo o el comentario de Drive.")
        if self.st.one("select id from inbox_item where source = 'drive' and file_id = ? and comment_id = ? "
                       "and reply_id = ?", (file_id, comment_id, reply_id)):
            return None
        sug, hint = (suggestion, "") if suggestion in ACTIONS else read_text(text)
        seen_file = shown or path
        ver = version if version is not None else file_version(seen_file) if seen_file else ""
        rec = {"id": M.new_id("in"), "source": "drive", "origin": origin, "link_id": link_id, "file_id": file_id,
               "comment_id": comment_id, "reply_id": reply_id, "path": path, "title": title or os.path.basename(path),
               "author": author, "text": text, "at": at, "received": time.time() if now is None else now,
               "suggestion": sug, "hint": hint, "version": ver, "shown": shown}
        with self.st.tx() as db:
            self.st.insert(db, "inbox_item", rec)
            self.st.log(db, "inbox.propose", "", author or "cliente", rec["id"],
                        f"{origin} · {ACTIONS[sug]} · {rec['title']}")
        return self.get(rec["id"])

    # ------------------------------------------------------------------ leer
    def get(self, iid: str) -> dict | None:
        r = self.st.one("select * from inbox_item where id = ?", (iid,))
        if r is not None:
            r["effect"] = json.loads(r["effect"] or "{}")
        return r

    def items(self, states=OPEN, origin: str | None = None, link_id: str | None = None,
              path: str | None = None) -> list[dict]:
        sql, args = "select * from inbox_item where 1 = 1", []
        if states:
            sql += f" and state in ({', '.join('?' * len(states))})"
            args += list(states)
        for col, v in (("origin", origin), ("link_id", link_id)):
            if v is not None:
                sql += f" and {col} = ?"
                args.append(v)
        out = self.st.q(sql + " order by received, rowid", args)
        if path is not None:
            out = [r for r in out if _norm(r["path"]) == _norm(path)]
        for r in out:
            r["effect"] = json.loads(r["effect"] or "{}")
        return out

    def counts(self) -> dict:
        """{estado: n} y `pending` = lo que espera decisión (nuevas y leídas sin decidir)."""
        rows = self.st.q("select state, count(*) n from inbox_item group by state")
        out = {r["state"]: r["n"] for r in rows}
        out["pending"] = sum(out.get(s, 0) for s in OPEN)
        out["new"] = out.get(NEW, 0)
        return out

    # ------------------------------------------------------------------ decidir
    def mark_seen(self, ids) -> int:
        n = 0
        with self.st.tx() as db:
            for iid in ids:
                n += db.execute("update inbox_item set state = ? where id = ? and state = ?",
                                (SEEN, iid, NEW)).rowcount
        return n

    def confirm(self, iid: str, action: str | None = None, purpose: str = "favorites") -> dict:
        """Aplica la propuesta (la acción sugerida o la que elija el dueño) y guarda lo de antes para deshacer."""
        it = self._open(iid)
        act = action or it["suggestion"]
        if act not in ACTIONS:
            raise ValueError(f"Acción desconocida: {act}")
        if act in (SELECT, RETOUCH) and not it["path"]:
            raise M.CollabError("No se sabe qué foto de este equipo es: no se puede aplicar, solo descartar.")
        now = time.time()
        effect: dict = {"action": act}
        if act == SELECT:
            import ratings as RT
            base = self._base_before(it["path"])            # si otra la elige ya, lo de antes es lo de esa
            effect["client_before"] = bool(RT.read(it["path"])["client"]) if base is None else base
            RT.write(it["path"], client=True)
        try:
            self._apply(iid, it, act, purpose, effect, now)
        except Exception:
            if act == SELECT:
                import ratings as RT
                RT.write(it["path"], client=effect["client_before"])    # nada a medias
            raise
        return self.get(iid)

    def _apply(self, iid: str, it: dict, act: str, purpose: str, effect: dict, now: float) -> None:
        with self.st.tx() as db:
            if act == SELECT:
                sid = self._selection(db, it, purpose, now)
                db.execute("insert into selection_item (selection_id, path, inbox_id, added) values (?,?,?,?) "
                           "on conflict (selection_id, path) do update set removed_at = null, inbox_id = excluded.inbox_id",
                           (sid, it["path"], iid, now))
                effect["selection"] = sid
            elif act == RETOUCH:
                tid = M.new_id("tk")
                self.st.insert(db, "task", {"id": tid, "kind": "retouch", "path": it["path"], "title": it["title"],
                                            "text": it["text"], "origin": it["origin"], "link_id": it["link_id"],
                                            "inbox_id": iid, "version": it["version"], "shown": it.get("shown", ""),
                                            "created": now})
                effect["task"] = tid
            self.st.update(db, "inbox_item", {"id": iid},
                           {"state": CONFIRMED, "action": act, "decided_at": now, "effect": effect})
            self.st.log(db, "inbox.confirm", "", "owner", iid, f"{ACTIONS[act]} · {it['title']}")

    def confirm_external(self, iid: str, action: str, effect: dict) -> dict:
        """Marca confirmada una propuesta cuyo efecto lo ha hecho otro (una decisión de `collab.review`, por
        `review_flow.confirm_proposal`). `undo` lo deshace con `effect["review_decision"]`."""
        it = self._open(iid)
        if action not in ACTIONS:
            raise ValueError(f"Acción desconocida: {action}")
        with self.st.tx() as db:
            self.st.update(db, "inbox_item", {"id": iid}, {"state": CONFIRMED, "action": action,
                                                           "decided_at": time.time(),
                                                           "effect": dict(effect, action=action)})
            self.st.log(db, "inbox.confirm", "", "owner", iid, f"{ACTIONS[action]} · {it['title']}")
        return self.get(iid)

    def dismiss(self, iid: str) -> dict:
        self._open(iid)
        with self.st.tx() as db:
            self.st.update(db, "inbox_item", {"id": iid}, {"state": DISMISSED, "decided_at": time.time()})
            self.st.log(db, "inbox.dismiss", "", "owner", iid)
        return self.get(iid)

    def undo(self, iid: str) -> dict:
        """Deshace una confirmación (o devuelve a la bandeja una descartada)."""
        it = self.get(iid)
        if it is None:
            raise ValueError("Esa propuesta no existe.")
        if it["state"] == DISMISSED:
            with self.st.tx() as db:
                self.st.update(db, "inbox_item", {"id": iid}, {"state": SEEN, "decided_at": None})
                self.st.log(db, "inbox.reopen", "", "owner", iid)
            return self.get(iid)
        if it["state"] != CONFIRMED:
            raise M.CollabError("Solo se deshace lo confirmado.")
        eff, now = it["effect"], time.time()
        with self.st.tx() as db:
            if eff.get("selection"):
                db.execute("update selection_item set removed_at = ? where selection_id = ? and path = ? "
                           "and inbox_id = ?", (now, eff["selection"], it["path"], iid))
            if eff.get("task"):
                db.execute("update task set state = 'cancelled', done_at = ? where id = ? and state = 'open'",
                           (now, eff["task"]))
            if eff.get("review_decision"):          # una decisión de revisión confirmada aquí: deja de contar
                db.execute("update review_decision set withdrawn_at = ? where id = ? and withdrawn_at is null",
                           (now, eff["review_decision"]))
            self.st.update(db, "inbox_item", {"id": iid}, {"state": UNDONE, "decided_at": now})
            self.st.log(db, "inbox.undo", "", "owner", iid, ACTIONS.get(eff.get("action"), ""))
        out = self.get(iid)
        if eff.get("action") == SELECT and not self._still_selected(it["path"]):
            import ratings as RT
            if RT.read(it["path"])["client"] is True:            # como lo dejó la confirmación
                RT.write(it["path"], client=bool(eff.get("client_before")))
            else:
                out["warning"] = ("La marca del cliente de esta foto se cambió después de confirmar: "
                                  "no se ha tocado.")
        return out

    # ------------------------------------------------------------------ selecciones y tareas
    def selections(self) -> list[dict]:
        out = self.st.q("select * from selection order by created")
        for s in out:
            s["count"] = self.st.one("select count(*) n from selection_item where selection_id = ? and removed_at "
                                     "is null", (s["id"],))["n"]
        return out

    def selection_paths(self, sid: str) -> list[str]:
        return [r["path"] for r in self.st.q("select path from selection_item where selection_id = ? and "
                                             "removed_at is null order by added", (sid,))]

    def client_selected(self) -> list[str]:
        """Todas las fotos que el dueño ha confirmado como elegidas por un cliente (sin repetir)."""
        rows = self.st.q("select distinct path from selection_item where removed_at is null order by path")
        return [r["path"] for r in rows]

    def tasks(self, states=("open",)) -> list[dict]:
        if not states:
            return self.st.q("select * from task order by created")
        return self.st.q(f"select * from task where state in ({', '.join('?' * len(states))}) order by created",
                         list(states))

    def finish_task(self, tid: str, state: str = "done") -> None:
        if state not in ("done", "cancelled"):
            raise ValueError(state)
        with self.st.tx() as db:
            db.execute("update task set state = ?, done_at = ? where id = ?", (state, time.time(), tid))
            self.st.log(db, f"task.{state}", "", "owner", tid)

    # ------------------------------------------------------------------ internas
    def changed_since(self, rec: dict) -> bool:
        """La foto ya no es la que comentó el cliente (se reexportó o se retocó): sirve para una propuesta o una
        tarea. Sin huella guardada no se sabe y se dice que no."""
        f = rec.get("shown") or rec.get("path")
        return bool(rec.get("version") and f and file_version(f) not in ("", rec["version"]))

    def _open(self, iid: str) -> dict:
        it = self.get(iid)
        if it is None:
            raise ValueError("Esa propuesta no existe.")
        if it["state"] not in OPEN:
            raise M.CollabError("Esa propuesta ya está decidida.")
        return it

    def _selection(self, db, it: dict, purpose: str, now: float) -> str:
        if purpose not in PURPOSES:
            raise ValueError(f"Propósito desconocido: {purpose}")
        row = db.execute("select id from selection where origin = ? and link_id = ? and purpose = ?",
                         (it["origin"], it["link_id"], purpose)).fetchone()
        if row:
            return row["id"]
        sid = M.new_id("se")
        self.st.insert(db, "selection", {"id": sid, "origin": it["origin"], "link_id": it["link_id"],
                                         "purpose": purpose, "title": PURPOSES[purpose], "created": now})
        return sid

    def _base_before(self, path: str) -> bool | None:
        row = self.st.one("select inbox_id from selection_item where path = ? and removed_at is null "
                          "order by added limit 1", (path,))
        it = self.get(row["inbox_id"]) if row and row["inbox_id"] else None
        return None if it is None else bool(it["effect"].get("client_before"))

    def _still_selected(self, path: str) -> bool:
        return bool(self.st.one("select 1 from selection_item where path = ? and removed_at is null", (path,)))

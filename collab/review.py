"""Revisión y aprobación de COLLABORATION (C4, sin Qt; arquitectura §7.6). Amplía FLOW REVIEW: no es otro sistema.

Una solicitud (`review_request`) reúne elementos (archivos de este equipo) con quién revisa y quién aprueba
(`review_participant`), y un modo: `any` (basta un aprobador), `all` (todos) o `quorum` (N de ellos).

- **La aprobación vale para una versión**: cada elemento lleva la huella SHA-256 de su contenido (la de
  `storage.registry`). Si el archivo cambia (`refresh`), empieza una ronda nueva: el elemento vuelve a «Listo para
  revisión» y lo decidido queda guardado sobre la versión vieja (`history`), nunca se traslada.
- Cuenta la última decisión de cada persona sobre la versión actual. «Pide cambios» de cualquiera gana: un elemento
  con cambios pedidos no está aprobado aunque alguien lo apruebe. Lo que decide el dueño a mano («Tú») manda sobre
  todo lo demás (es el «fijar a mano» de Flow).
- Estados de la solicitud: DRAFT → READY_FOR_REVIEW → IN_REVIEW → CHANGES_REQUESTED → (nueva versión) → …
  → APPROVED → FINAL → ARCHIVED, o REJECTED → ARCHIVED. Los de en medio se calculan; DRAFT, REJECTED, FINAL y
  ARCHIVED se guardan.
- `finalize` (solo aprobada): bloquea la versión aprobada de cada archivo en el registro (`role = final`,
  `lock`) y, si se da LIBRARY, pone el archivo «Aprobado» (reflejo: LIBRARY nunca lo decide).
- Comentarios con hilos (`parent`), menciones (@Nombre de un participante), resolver y reabrir; sin ancla (los de
  Drive llegan así). Un comentario se queda en la versión en la que se escribió.

Lo que llega de Drive (un «aprobado» escrito en un comentario) entra como decisión **sin verificar**
(`verified = False`): Drive no dice quién es la persona de verdad. Las del dueño a mano llevan `transport = manual`.
"""
from __future__ import annotations

import json
import os
import re
import time

from collab import identity as ID
from collab import model as M
from collab.store import Store
from textos import claro

DRAFT, READY, IN_REVIEW, CHANGES, APPROVED, REJECTED, FINAL, ARCHIVED = (
    "draft", "ready_for_review", "in_review", "changes_requested", "approved", "rejected", "final", "archived")
STATES = {DRAFT: "Borrador", READY: "Listo para revisión", IN_REVIEW: "En revisión",
          CHANGES: "Cambios pedidos", APPROVED: "Aprobado", REJECTED: "Rechazado", FINAL: "Final",
          ARCHIVED: "Archivado"}
STORED = (DRAFT, REJECTED, FINAL, ARCHIVED)           # los demás se calculan
MODES = {"any": "Basta un aprobador", "all": "Todos los aprobadores", "quorum": "Un número de aprobadores"}
ROLES = {"reviewer": "Revisa", "approver": "Aprueba"}
DECISIONS = {"approved": "Aprobado", "changes": "Pide cambios", "rejected": "Rechazado"}
TRANSPORTS = ("manual", "drive", "local", "cloud")
OWNER = ID.OWNER                 # «Tú»: quien usa este equipo sin cuenta (con cuenta, firma ella: `collab.identity`)

_DDL = """
create table if not exists review_request (
    id text primary key, title text not null, origin text not null default '', link_id text not null default '',
    mode text not null default 'any', quorum integer not null default 1, state text not null default 'draft',
    due real, created real not null, created_by text not null default '', final_at real, archived_at real,
    note text not null default '');
create table if not exists review_item (
    review_id text not null references review_request(id) on delete cascade, key text not null,
    path text not null default '', title text not null default '', version text not null default '',
    round integer not null default 1, ord integer not null default 0, file_ref text not null default '',
    removed_at real, primary key (review_id, key));
create table if not exists review_participant (
    review_id text not null references review_request(id) on delete cascade, principal text not null,
    role text not null, primary key (review_id, principal));
create table if not exists review_decision (
    id text primary key, review_id text not null, key text not null, version text not null, principal text not null,
    decision text not null, note text not null default '', comment_id text not null default '', at real not null,
    transport text not null default 'manual', external_id text not null default '', verified integer not null default 0);
create index if not exists review_decision_item on review_decision (review_id, key, version);
create table if not exists review_comment (
    id text primary key, review_id text not null, key text not null default '', version text not null default '',
    parent text not null default '', author text not null, body text not null, mentions text not null default '[]',
    status text not null default 'open', created real not null, edited real, resolved_by text not null default '',
    resolved_at real, source text not null default 'local', external_id text not null default '',
    anchor text not null default '');
create index if not exists review_comment_item on review_comment (review_id, key);
create table if not exists review_version (
    review_id text not null, key text not null, version text not null, seen_at real not null,
    primary key (review_id, key, version));
"""


def version_of(path: str) -> str:
    """La huella del contenido (SHA-256, la de `storage.registry`); vacío si no se puede leer."""
    from storage import registry as R
    try:
        return R.content_hash(path) if path and os.path.isfile(path) else ""
    except OSError:
        return ""


class Reviews:
    def __init__(self, store: Store, owns: bool = False, person_fn=None):
        self.st = store
        self._owns = owns
        with store._lock:
            store._db.executescript(_DDL)
            cols = {r[1] for r in store._db.execute("pragma table_info(review_comment)")}
            if "anchor" not in cols:                 # bases de antes del ancla
                store._db.execute("alter table review_comment add column anchor text not null default ''")
            cols = {r[1] for r in store._db.execute("pragma table_info(review_decision)")}
            if "withdrawn_at" not in cols:
                store._db.execute("alter table review_decision add column withdrawn_at real")
        self.who = ID.Who(store, person_fn)             # quién firma (D-447): la persona que ha entrado

    @classmethod
    def for_cfg(cls, cfg_dir: str, person_fn=None) -> "Reviews":
        return cls(Store.for_cfg(cfg_dir), owns=True, person_fn=person_fn)

    def close(self) -> None:
        if self._owns:
            self.st.close()

    # ------------------------------------------------------------------ solicitud
    def create(self, title: str, items=(), approvers=(), reviewers=(), mode: str = "any", quorum: int = 1,
               origin: str = "", link_id: str = "", due: float | None = None, by: str = OWNER,
               now: float | None = None) -> dict:
        """Nueva solicitud en borrador. `items` = [{key?, path, title?}]; la versión se fija al pedir la revisión."""
        by = self.who.by(by)
        if mode not in MODES:
            raise M.CollabError(f"Modo desconocido: {mode}")
        if not (title or "").strip():
            raise M.CollabError("La revisión necesita un título")
        now = time.time() if now is None else now
        rid = M.new_id("rv_")
        with self.st.tx() as db:
            db.execute("insert into review_request (id, title, origin, link_id, mode, quorum, state, due, created, "
                       "created_by) values (?,?,?,?,?,?,?,?,?,?)",
                       (rid, title.strip(), origin, link_id, mode, max(1, int(quorum)), DRAFT, due, now, by))
            for p in approvers:
                db.execute("insert or replace into review_participant values (?,?,?)", (rid, p, "approver"))
            for p in reviewers:
                db.execute("insert or ignore into review_participant values (?,?,?)", (rid, p, "reviewer"))
            self.st.log(db, "review.create", "", by, rid, title)
        self.add_items(rid, items, by=by)
        return self.get(rid)

    def get(self, rid: str) -> dict | None:
        r = self.st.one("select * from review_request where id = ?", (rid,))
        if r:
            r["participants"] = self.participants(rid)
        return r

    def all(self, states=(), origin: str = "", link_id: str = "") -> list[dict]:
        out = []
        for r in self.st.q("select * from review_request order by created"):
            if origin and r["origin"] != origin or link_id and r["link_id"] != link_id:
                continue
            r["status"] = self.state(r["id"])
            if not states or r["status"] in states:
                out.append(r)
        return out

    def participants(self, rid: str) -> list[dict]:
        return self.st.q("select principal, role from review_participant where review_id = ? order by role, principal",
                         (rid,))

    def approvers(self, rid: str) -> list[str]:
        return [p["principal"] for p in self.participants(rid) if p["role"] == "approver"]

    def set_participant(self, rid: str, principal: str, role: str | None, by: str = OWNER) -> None:
        """Añade, cambia de papel o (role None) quita a alguien. Sus decisiones pasadas se quedan."""
        by = self.who.by(by)
        self._editable(rid)
        if role is not None and role not in ROLES:
            raise M.CollabError(f"Papel desconocido: {role}")
        with self.st.tx() as db:
            if role is None:
                db.execute("delete from review_participant where review_id = ? and principal = ?", (rid, principal))
            else:
                db.execute("insert or replace into review_participant values (?,?,?)", (rid, principal, role))
            self.st.log(db, "review.participant", "", by, rid, f"{principal}: {role or 'fuera'}")

    def set_mode(self, rid: str, mode: str, quorum: int = 1, by: str = OWNER) -> None:
        by = self.who.by(by)
        self._editable(rid)
        if mode not in MODES:
            raise M.CollabError(f"Modo desconocido: {mode}")
        with self.st.tx() as db:
            db.execute("update review_request set mode = ?, quorum = ? where id = ?", (mode, max(1, int(quorum)), rid))
            self.st.log(db, "review.mode", "", by, rid, f"{mode} {quorum}")

    def _req(self, rid: str) -> dict:
        r = self.st.one("select * from review_request where id = ?", (rid,))
        if not r:
            raise M.CollabError("Revisión desconocida")
        return r

    def _editable(self, rid: str) -> dict:
        r = self._req(rid)
        if r["state"] in (FINAL, ARCHIVED):
            raise M.CollabError("Esta revisión ya está cerrada")
        return r

    # ------------------------------------------------------------------ elementos
    def add_items(self, rid: str, items, by: str = OWNER) -> int:
        by = self.who.by(by)
        r = self._editable(rid)
        n = 0
        with self.st.tx() as db:
            top = db.execute("select coalesce(max(ord), -1) from review_item where review_id = ?", (rid,)).fetchone()[0]
            for it in items:
                path = os.path.abspath(it["path"]) if it.get("path") else ""
                key = it.get("key") or (os.path.normcase(path) if path else M.new_id("it_"))
                ver = it.get("version") or (version_of(path) if r["state"] != DRAFT else "")
                top += 1
                cur = db.execute("insert or ignore into review_item (review_id, key, path, title, version, ord, "
                                 "file_ref) values (?,?,?,?,?,?,?)",
                                 (rid, key, path, it.get("title") or os.path.basename(path), ver, top,
                                  it.get("file_ref", "")))
                if not cur.rowcount:            # ya estaba (quizá quitado): vuelve
                    db.execute("update review_item set removed_at = null where review_id = ? and key = ?", (rid, key))
                elif ver:
                    self._seen(db, rid, key, ver, it.get("seen_at"))
                n += 1
            self.st.log(db, "review.items", "", by, rid, f"+{n}")
        return n

    def remove_item(self, rid: str, key: str, by: str = OWNER) -> None:
        """Lo saca de la revisión; sus decisiones y comentarios se conservan."""
        by = self.who.by(by)
        self._editable(rid)
        with self.st.tx() as db:
            db.execute("update review_item set removed_at = ? where review_id = ? and key = ?", (time.time(), rid, key))
            self.st.log(db, "review.remove_item", "", by, rid, key)

    def items(self, rid: str, with_state: bool = True) -> list[dict]:
        rows = self.st.q("select * from review_item where review_id = ? and removed_at is null order by ord", (rid,))
        if with_state:
            req = self._req(rid)
            for it in rows:
                it.update(self._item_status(req, it))
        return rows

    def item(self, rid: str, key: str) -> dict:
        it = self.st.one("select * from review_item where review_id = ? and key = ?", (rid, key))
        if not it or it["removed_at"]:
            raise M.CollabError("Ese elemento no está en la revisión")
        return it

    # ------------------------------------------------------------------ ciclo
    def submit(self, rid: str, by: str = OWNER, now: float | None = None) -> dict:
        """Pide la revisión: fija la versión de cada elemento. Sin aprobadores no se puede."""
        by = self.who.by(by)
        r = self._req(rid)
        if r["state"] != DRAFT:
            raise M.CollabError("Esta revisión ya se pidió")
        if not self.approvers(rid):
            raise M.CollabError("Falta quién apruebe")
        its = self.items(rid, with_state=False)
        if not its:
            raise M.CollabError("No hay nada que revisar")
        missing = [it["title"] for it in its if it["path"] and not os.path.isfile(it["path"])]
        if missing:
            raise M.CollabError("No se encuentra: " + ", ".join(missing[:5]))
        with self.st.tx() as db:
            for it in its:
                if it["path"]:                  # sin archivo aquí (una página subida): la versión que se dio
                    v = version_of(it["path"])
                    db.execute("update review_item set version = ? where review_id = ? and key = ?",
                               (v, rid, it["key"]))
                    self._seen(db, rid, it["key"], v, now)
            db.execute("update review_request set state = ? where id = ?", (READY, rid))
            self.st.log(db, "review.submit", "", by, rid, f"{len(its)} elementos")
        from collab import review_views as RVW      # la vista de lo que se enseña, para comparar rondas
        RVW.snapshot(self, rid)
        return self.get(rid)

    @staticmethod
    def _seen(db, rid: str, key: str, version: str, at: float | None = None) -> None:
        db.execute("insert or ignore into review_version values (?,?,?,?)",
                   (rid, key, version, time.time() if at is None else at))

    def versions(self, rid: str, key: str) -> list[dict]:
        """Las versiones de un elemento con cuándo se vieron (o se publicaron), de la más antigua a la actual."""
        return self.st.q("select version, seen_at from review_version where review_id = ? and key = ? "
                         "order by seen_at, rowid", (rid, key))

    def version_at(self, rid: str, key: str, t: float | None) -> str | None:
        """La versión que había en el momento `t` (la última vista hasta entonces; si `t` es anterior a todas, la
        primera que se vio). None si no se sabe (sin fecha o sin versiones): lo de ese momento no cuenta."""
        vs = self.versions(rid, key)
        if t is None or not vs:
            return None
        before = [v for v in vs if v["seen_at"] <= t]
        return (before[-1] if before else vs[0])["version"]

    def refresh(self, rid: str, by: str = OWNER, versions: dict | None = None,
                seen_at: float | None = None) -> list[str]:
        """Mira si algún archivo cambió: los que sí empiezan una ronda nueva (lo de antes queda en su versión).
        `versions` = {clave: huella} de lo que no es un archivo de este equipo (una página subida a Drive), y
        `seen_at` cuándo se publicó esa versión (si no, ahora). Devuelve las claves que cambiaron. Una revisión final o
        archivada no cambia."""
        by = self.who.by(by)
        r = self._req(rid)
        if r["state"] in (DRAFT, FINAL, ARCHIVED):
            return []
        changed = []
        versions = versions or {}
        with self.st.tx() as db:
            for it in self.st.q("select * from review_item where review_id = ? and removed_at is null", (rid,)):
                v = versions.get(it["key"]) or (version_of(it["path"]) if it["path"] else "")
                if v and it["version"] and v != it["version"]:
                    db.execute("update review_item set version = ?, round = round + 1 where review_id = ? and key = ?",
                               (v, rid, it["key"]))
                    self._seen(db, rid, it["key"], it["version"], 0.0)       # la anterior, por si no constaba
                    self._seen(db, rid, it["key"], v, seen_at)
                    changed.append(it["key"])
            if changed:
                if r["state"] == REJECTED:      # una versión nueva reabre la revisión
                    db.execute("update review_request set state = ? where id = ?", (READY, rid))
                self.st.log(db, "review.new_version", "", by, rid, ", ".join(changed)[:500])
        if changed:
            from collab import review_views as RVW
            RVW.snapshot(self, rid, set(changed))
        return changed

    def decide(self, rid: str, key: str, principal: str, decision: str, note: str = "", transport: str = "manual",
               verified: bool | None = None, external_id: str = "", comment_id: str = "",
               now: float | None = None, version: str | None = None) -> dict:
        """Una decisión de `principal` sobre la versión actual del elemento. Quien no participa no decide (salvo
        el dueño, «Tú», que siempre puede). Una decisión que llega de Drive queda sin verificar."""
        principal = self.who.by(principal)
        r = self._editable(rid)
        if r["state"] == DRAFT:
            raise M.CollabError("Primero hay que pedir la revisión")
        if decision not in DECISIONS:
            raise M.CollabError(f"Decisión desconocida: {decision}")
        if transport not in TRANSPORTS:
            raise M.CollabError(f"Origen desconocido: {transport}")
        roles = {p["principal"]: p["role"] for p in self.participants(rid)}
        if (principal != self.who.me and principal.startswith(ID.PREFIX) and transport in ("manual", "local")
                and self.who.person is not None):
            raise M.CollabError("Solo puedes decidir tú: no en nombre de otra cuenta")      # D-447
        if not self.who.is_owner(principal) and principal not in roles:
            raise M.CollabError(f"{principal} no participa en esta revisión")
        if decision == "approved" and not self.who.is_owner(principal) and roles.get(principal) != "approver":
            raise M.CollabError(f"{principal} revisa pero no aprueba")
        it = self.item(rid, key)
        if external_id and self.st.one("select id from review_decision where review_id = ? and external_id = ?",
                                       (rid, external_id)):
            return {}                            # ya estaba (la misma respuesta de Drive)
        if verified is None:
            verified = transport in ("manual", "local", "cloud")
        d = {"id": M.new_id("dc_"), "review_id": rid, "key": key,
             "version": it["version"] if version is None else version, "principal": principal,
             "decision": decision, "note": note, "comment_id": comment_id,
             "at": time.time() if now is None else now, "transport": transport, "external_id": external_id,
             "verified": int(bool(verified))}
        with self.st.tx() as db:
            db.execute(f"insert into review_decision ({','.join(d)}) values ({','.join('?' * len(d))})",
                       tuple(d.values()))
            if r["state"] == READY:
                pass                                  # el estado se calcula
            self.st.log(db, "review.decide", "", principal, rid, f"{key}: {decision}")
        return d

    def import_decision(self, rid: str, key: str, version: str, principal: str, decision: str, note: str = "",
                        at: float | None = None, transport: str = "manual", external_id: str = "") -> bool:
        """Trae una decisión hecha antes en otro sitio, sobre la versión que tuviera (o «desconocida…» si no se puede
        saber). No comprueba permisos: es una migración. Una sola vez por `external_id`."""
        self._req(rid)
        if decision not in DECISIONS:
            raise M.CollabError(f"Decisión desconocida: {decision}")
        if external_id and self.st.one("select id from review_decision where review_id = ? and external_id = ?",
                                       (rid, external_id)):
            return False
        d = {"id": M.new_id("dc_"), "review_id": rid, "key": key, "version": version, "principal": principal,
             "decision": decision, "note": note, "comment_id": "", "at": time.time() if at is None else at,
             "transport": transport, "external_id": external_id, "verified": int(transport != "drive")}
        with self.st.tx() as db:
            db.execute(f"insert into review_decision ({','.join(d)}) values ({','.join('?' * len(d))})",
                       tuple(d.values()))
            self.st.log(db, "review.import", "", principal, rid, f"{key}: {decision}")
        return True

    def reject(self, rid: str, by: str = OWNER, note: str = "") -> None:
        """Rechaza la solicitud entera (la decide el dueño). Una versión nueva la reabre (`refresh`)."""
        by = self.who.by(by)
        self._editable(rid)
        with self.st.tx() as db:
            db.execute("update review_request set state = ?, note = ? where id = ?", (REJECTED, note, rid))
            self.st.log(db, "review.reject", "", by, rid, note)

    def finalize(self, rid: str, registry=None, catalog=None, by: str = OWNER, now: float | None = None) -> dict:
        """Solo una revisión aprobada. Bloquea en el registro la versión aprobada de cada archivo (`final`) y, con
        LIBRARY, lo marca «Aprobado». Si un archivo cambió desde que se aprobó, no se cierra (habría que revisarlo).
        Devuelve {locked, library, problems}."""
        by = self.who.by(by)
        if self.refresh(rid, by):
            raise M.CollabError("Algún archivo ha cambiado desde que se aprobó: vuelve a revisarlo")
        if self.state(rid) != APPROVED:
            raise M.CollabError("Solo se cierra una revisión aprobada")
        now = time.time() if now is None else now
        out = {"locked": 0, "library": 0, "problems": []}
        for it in self.items(rid, with_state=False):
            if not it["path"]:
                continue
            if registry is not None:
                try:
                    f = registry.register(it["path"], file_hash=it["version"] or None)
                    fid = f.get("id") or f.get("file_id")
                    ver = next((v for v in registry.versions(fid) if v["id"] == it["version"]), None)
                    if ver and not ver.get("locked"):
                        registry.set_role(fid, it["version"], "final", label=self._req(rid)["title"])
                    if ver:
                        registry.lock(fid, it["version"])
                        out["locked"] += 1
                        with self.st.tx() as db:
                            db.execute("update review_item set file_ref = ? where review_id = ? and key = ?",
                                       (fid, rid, it["key"]))
                    else:
                        out["problems"].append(f"{it['title']}: el registro no tiene esa versión")
                except Exception as e:  # noqa: BLE001 - un archivo no para los demás
                    out["problems"].append(f"{it['title']}: {claro(e)}")
            if catalog is not None:
                try:
                    from library import catalog as LC
                    a = catalog.asset(LC.asset_id(it["path"]))
                    if a:
                        catalog.update_asset(a["id"], by=by, source="review", status="approved")
                        out["library"] += 1
                except Exception as e:  # noqa: BLE001
                    out["problems"].append(f"{it['title']} (LIBRARY): {claro(e)}")
        with self.st.tx() as db:
            db.execute("update review_request set state = ?, final_at = ? where id = ?", (FINAL, now, rid))
            self.st.log(db, "review.final", "", by, rid, json.dumps(out, ensure_ascii=False)[:500])
        return out

    def archive(self, rid: str, by: str = OWNER) -> None:
        by = self.who.by(by)
        st = self.state(rid)
        if st not in (FINAL, REJECTED, APPROVED):
            raise M.CollabError("Solo se archiva una revisión final, aprobada o rechazada")
        with self.st.tx() as db:
            db.execute("update review_request set state = ?, archived_at = ? where id = ?",
                       (ARCHIVED, time.time(), rid))
            self.st.log(db, "review.archive", "", by, rid, st)

    # ------------------------------------------------------------------ estado
    def _latest(self, rid: str, key: str, version: str) -> dict[str, dict]:
        out = {}
        for d in self.st.q("select * from review_decision where review_id = ? and key = ? and version = ? "
                           "and withdrawn_at is null order by at, rowid", (rid, key, version)):
            out[d["principal"]] = d
        return out

    def _item_status(self, req: dict, it: dict) -> dict:
        latest = self._latest(req["id"], it["key"], it["version"])
        approvers = self.approvers(req["id"])
        ok = [p for p, d in latest.items() if d["decision"] == "approved" and (p in approvers or self.who.is_owner(p))]
        need = {"any": 1, "all": max(1, len(approvers)), "quorum": min(max(1, req["quorum"]),
                                                                       max(1, len(approvers)))}[req["mode"]]
        comments = self.st.one("select count(*) n from review_comment where review_id = ? and key = ? and version = ?",
                               (req["id"], it["key"], it["version"]))["n"]
        own = max((d for p, d in latest.items() if self.who.is_owner(p)), key=lambda d: d["at"], default=None)
        if own:                                   # lo que decides tú a mano manda (el «fijado a mano» de Flow)
            st = {"approved": APPROVED, "changes": CHANGES, "rejected": REJECTED}[own["decision"]]
        elif any(d["decision"] == "changes" for d in latest.values()):
            st = CHANGES
        elif any(d["decision"] == "rejected" for d in latest.values()):
            st = REJECTED
        elif any(self.who.is_owner(p) for p in ok) or len(ok) >= need:
            st = APPROVED
        elif latest or comments:
            st = IN_REVIEW
        else:
            st = READY
        return {"status": st, "approved_by": ok, "need": need, "unverified": [p for p in ok if not
                                                                              latest[p]["verified"]],
                "decisions": list(latest.values())}

    def state(self, rid: str) -> str:
        r = self._req(rid)
        if r["state"] in STORED:
            return r["state"]
        sts = [it["status"] for it in self.items(rid)]
        if not sts:
            return READY
        if all(s == APPROVED for s in sts):
            return APPROVED
        if any(s in (CHANGES, REJECTED) for s in sts):
            return CHANGES
        if any(s != READY for s in sts):
            return IN_REVIEW
        return READY

    def withdraw(self, decision_id: str, by: str = OWNER, why: str = "") -> bool:
        """Retira una decisión (se deshizo lo que la confirmó, o se quitó lo fijado a mano). Queda en el historial,
        marcada; deja de contar."""
        by = self.who.by(by)
        d = self.st.one("select * from review_decision where id = ?", (decision_id,))
        if not d or d.get("withdrawn_at"):
            return False
        with self.st.tx() as db:
            db.execute("update review_decision set withdrawn_at = ? where id = ?", (time.time(), decision_id))
            self.st.log(db, "review.withdraw", "", by, d["review_id"], f"{d['key']}: {d['decision']} {why}"[:300])
        return True

    def history(self, rid: str, key: str) -> list[dict]:
        """Todo lo decidido sobre un elemento, en todas sus versiones (la vieja conserva su aprobación)."""
        return self.st.q("select * from review_decision where review_id = ? and key = ? order by at, rowid",
                         (rid, key))

    # ------------------------------------------------------------------ comentarios
    def comment(self, rid: str, author: str, body: str, key: str = "", parent: str = "", source: str = "local",
                external_id: str = "", now: float | None = None, anchor=None,
                version: str | None = None) -> dict | None:
        """Un comentario (o respuesta, con `parent`) sobre un elemento en su versión actual, o general (`key` vacío).
        Las menciones son @Nombre de un participante. Uno de Drive ya traído no se repite (`external_id`)."""
        author = self.who.by(author)
        self._req(rid)
        if not (body or "").strip():
            raise M.CollabError("El comentario está vacío")
        if external_id and self.st.one("select id from review_comment where review_id = ? and external_id = ?",
                                       (rid, external_id)):
            return None
        ver = (version if version is not None else self.item(rid, key)["version"]) if key else ""
        if parent:
            p = self.st.one("select * from review_comment where id = ? and review_id = ?", (parent, rid))
            if not p:
                raise M.CollabError("No existe el comentario al que respondes")
            key, ver = p["key"], p["version"]
        names = [p["principal"] for p in self.participants(rid)] + [OWNER]
        mentions = [n for n in names if re.search(r"(?<!\w)@" + re.escape(n) + r"(?!\w)", body, re.I)]
        c = {"id": M.new_id("cm_"), "review_id": rid, "key": key, "version": ver, "parent": parent, "author": author,
             "body": body.strip(), "mentions": json.dumps(mentions, ensure_ascii=False), "status": "open",
             "created": time.time() if now is None else now, "source": source, "external_id": external_id,
             "anchor": json.dumps(anchor, ensure_ascii=False) if anchor else ""}
        with self.st.tx() as db:
            db.execute(f"insert into review_comment ({','.join(c)}) values ({','.join('?' * len(c))})",
                       tuple(c.values()))
            self.st.log(db, "review.comment", "", author, rid, f"{key}: {body[:200]}")
        c["mentions"] = mentions
        return c

    def comments(self, rid: str, key: str | None = None, version: str | None = None) -> list[dict]:
        """Los hilos: cada comentario raíz con `replies`. `version` None = todas (los de otra versión llevan
        `old = True`)."""
        sql, args = "select * from review_comment where review_id = ?", [rid]
        if key is not None:
            sql += " and key = ?"
            args.append(key)
        rows = self.st.q(sql + " order by created, rowid", args)
        cur = {it["key"]: it["version"] for it in self.items(rid, with_state=False)}
        by_id = {}
        roots = []
        for c in rows:
            c["mentions"] = json.loads(c["mentions"] or "[]")
            c["anchor"] = json.loads(c["anchor"]) if c.get("anchor") else None
            c["old"] = bool(c["key"]) and c["version"] != cur.get(c["key"], c["version"])
            c["replies"] = []
            by_id[c["id"]] = c
        for c in rows:
            if version is not None and c["version"] != version:
                continue
            if c["parent"] and c["parent"] in by_id:
                by_id[c["parent"]]["replies"].append(c)
            elif not c["parent"]:
                roots.append(c)
        return roots

    def resolve(self, cid: str, by: str = OWNER, reopen: bool = False) -> None:
        by = self.who.by(by)
        c = self.st.one("select * from review_comment where id = ?", (cid,))
        if not c:
            raise M.CollabError("Comentario desconocido")
        with self.st.tx() as db:
            if reopen:
                db.execute("update review_comment set status = 'open', resolved_by = '', resolved_at = null "
                           "where id = ?", (cid,))
            else:
                db.execute("update review_comment set status = 'resolved', resolved_by = ?, resolved_at = ? "
                           "where id = ?", (by, time.time(), cid))
            self.st.log(db, "review.reopen" if reopen else "review.resolve", "", by, c["review_id"], cid)

    def mentions_of(self, principal: str) -> list[dict]:
        """Comentarios abiertos donde se menciona a alguien (para su aviso)."""
        return [c for c in self.st.q("select * from review_comment where status = 'open' order by created")
                if principal in json.loads(c["mentions"] or "[]")]

    # ------------------------------------------------------------------ informe
    def report(self, rid: str) -> dict:
        """Todo lo necesario para el informe (PDF u otra vista), sin pintar nada."""
        r = self.get(rid)
        if not r:
            raise M.CollabError("Revisión desconocida")
        r["status"] = self.state(rid)
        r["items"] = []
        for it in self.items(rid):
            it["history"] = self.history(rid, it["key"])
            it["threads"] = self.comments(rid, it["key"])
            r["items"].append(it)
        r["general"] = self.comments(rid, "")
        return r

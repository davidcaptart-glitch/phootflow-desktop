"""Espacios, personas e invitaciones de COLLABORATION (sin Qt).

Un espacio apunta a su contexto (entidad, proyecto, sesión, documento) y nunca lo copia. Una persona solo es
principal: su nombre y, si se da, su correo (guardado en este equipo; en Cloud solo irá la huella). Pertenecer a un
espacio **no da nada** por sí solo: lo que ve sale de su rol, su alcance y los grants de cada Share.

Las invitaciones devuelven el token **una sola vez**; aquí solo se guarda su huella.
"""
from __future__ import annotations

import time

from collab import model as M
from collab import roles as R
from collab.model import CollabError


def _scope(items, represents) -> dict:
    out = {} if items is None else {"items": list(items)}
    if represents:
        out["represents"] = list(represents)
    return out


class Spaces:
    def __init__(self, store, cfg_dir: str | None = None):
        self.st = store
        self.cfg_dir = cfg_dir

    def roles(self) -> dict[str, dict]:
        return R.roles(self.cfg_dir)

    # ================================================================== espacios
    def create(self, kind: str, title: str, context: dict | None = None, settings: dict | None = None) -> dict:
        if kind not in M.SPACE_KINDS:
            raise CollabError(f"Tipo de espacio desconocido: «{kind}».")
        rec = {"id": M.new_id("sp"), "kind": kind, "title": title.strip() or M.SPACE_KINDS[kind],
               "context": M.clean_ref(context) if context else {}, "settings": dict(settings or {}),
               "created": time.time()}
        with self.st.tx() as db:
            self.st.insert(db, "space", rec)
            self.st.log(db, "space.create", rec["id"], "owner", detail=rec["title"])
        return self.get(rec["id"])

    def get(self, sid: str) -> dict:
        s = self.st.one("select * from space where id = ?", (sid,))
        if not s:
            raise CollabError("Ese espacio no existe.")
        return s

    def list(self, include_archived: bool = False) -> list[dict]:
        sql = "select * from space" + ("" if include_archived else " where status = 'active'") + " order by created"
        return self.st.q(sql)

    def for_context(self, context: dict) -> list[dict]:
        """Los espacios de algo (una entidad, una sesión…)."""
        key = (context.get("entity"), context.get("file_ref"), context.get("asset_id"))
        return [s for s in self.list() if s["context"] and
                (s["context"].get("entity"), s["context"].get("file_ref"), s["context"].get("asset_id")) == key]

    def archive(self, sid: str) -> None:
        self.get(sid)
        with self.st.tx() as db:
            self.st.update(db, "space", {"id": sid}, {"status": "archived"})
            self.st.log(db, "space.archive", sid, "owner")

    # ================================================================== personas
    def principal(self, pid: str) -> dict:
        if pid == "owner":
            return {"id": "owner", "kind": "owner", "display": M.PRINCIPAL_KINDS["owner"], "verified": True,
                    "revoked_at": None}
        p = self.st.one("select * from principal where id = ?", (pid,))
        if not p:
            raise CollabError("Esa persona no existe.")
        return p

    def find_principal(self, email: str) -> dict | None:
        h = M.email_hash(email)
        return self.st.one("select * from principal where email_hash = ? and revoked_at is null", (h,)) if h else None

    def _new_principal(self, db, kind: str, display: str, email: str) -> str:
        if kind not in ("member", "guest", "link"):
            raise CollabError(f"Tipo de persona desconocido: «{kind}».")
        pid = M.new_id("pr")
        self.st.insert(db, "principal", {"id": pid, "kind": kind, "display": display.strip() or email or "Invitado",
                                         "email": email.strip(), "email_hash": M.email_hash(email),
                                         "created": time.time()})
        return pid

    # ================================================================== participantes
    def _check_role(self, role: str) -> None:
        if role == R.OWNER_ROLE or role not in self.roles():
            raise CollabError(f"Rol desconocido: «{role}».")

    def add(self, sid: str, display: str, role: str, email: str = "", kind: str = "guest", scope=None,
            extra=(), denied=(), expires: float | None = None, represents=(), by: str = "owner") -> dict:
        """Añade a una persona con su rol y alcance (`scope` = None: lo que se le comparta; lista = solo esas claves
        de elemento). `represents` = entidades que es esa persona (ella misma, su equipo): ve lo suyo aunque la
        privacidad lo bloquee para los demás. No acepta nada en su nombre: hasta que acepte la invitación no ve nada."""
        self.get(sid)
        self._check_role(role)
        with self.st.tx() as db:
            known = self.find_principal(email) if email else None
            pid = known["id"] if known else self._new_principal(db, kind, display, email)
            if db.execute("select 1 from participant where space_id = ? and principal_id = ? and revoked_at is null",
                          (sid, pid)).fetchone():
                raise CollabError("Esa persona ya está en el espacio.")
            db.execute("delete from participant where space_id = ? and principal_id = ?", (sid, pid))
            self.st.insert(db, "participant", {
                "space_id": sid, "principal_id": pid, "role": role,
                "scope": _scope(scope, represents),
                "extra": [p for p in extra if p in R.PERMISSIONS], "denied": [p for p in denied if p in R.PERMISSIONS],
                "invited_by": by, "invited_at": time.time(), "expires": expires})
            self.st.log(db, "participant.add", sid, by, pid, f"{display} · {role}")
        return self.participant(sid, pid)

    def participant(self, sid: str, pid: str) -> dict:
        p = self.st.one("select * from participant where space_id = ? and principal_id = ?", (sid, pid))
        if not p:
            raise CollabError("Esa persona no participa en el espacio.")
        p["principal"] = self.principal(pid)
        return p

    def participants(self, sid: str, include_revoked: bool = False) -> list[dict]:
        sql = "select * from participant where space_id = ?" + ("" if include_revoked else " and revoked_at is null")
        out = self.st.q(sql + " order by invited_at", (sid,))
        for p in out:
            p["principal"] = self.principal(p["principal_id"])
        return out

    def update(self, sid: str, pid: str, by: str = "owner", **fields) -> dict:
        """role, scope (None = sin límite), represents, extra, denied, expires."""
        cur = self.participant(sid, pid)
        sets = {}
        if "role" in fields:
            self._check_role(fields["role"])
            sets["role"] = fields["role"]
        if "scope" in fields or "represents" in fields:
            sets["scope"] = _scope(fields["scope"] if "scope" in fields else cur["scope"].get("items"),
                                   fields.get("represents", cur["scope"].get("represents", ())))
        for k in ("extra", "denied"):
            if k in fields:
                sets[k] = [p for p in fields[k] or () if p in R.PERMISSIONS]
        if "expires" in fields:
            sets["expires"] = fields["expires"]
        if sets:
            with self.st.tx() as db:
                self.st.update(db, "participant", {"space_id": sid, "principal_id": pid}, sets)
                self.st.log(db, "participant.update", sid, by, pid, ", ".join(sorted(sets)))
        return self.participant(sid, pid)

    def revoke(self, sid: str, pid: str, by: str = "owner") -> None:
        """Quita el acceso ya (sus invitaciones pendientes se anulan). Lo que hizo se conserva."""
        self.participant(sid, pid)
        now = time.time()
        with self.st.tx() as db:
            self.st.update(db, "participant", {"space_id": sid, "principal_id": pid}, {"revoked_at": now})
            db.execute("update invitation set revoked_at = ? where space_id = ? and principal_id = ? and "
                       "accepted_at is null and revoked_at is null", (now, sid, pid))
            self.st.log(db, "participant.revoke", sid, by, pid)

    # ================================================================== invitaciones
    def invite(self, sid: str, pid: str, channel: str = "email", expires: float | None = None,
               by: str = "owner") -> tuple[dict, str]:
        """(invitación, token). El token solo se devuelve aquí: guárdalo en el enlace, no en ningún archivo."""
        if channel not in M.CHANNELS:
            raise CollabError(f"Canal desconocido: «{channel}».")
        part = self.participant(sid, pid)
        if part["revoked_at"]:
            raise CollabError("A esa persona se le quitó el acceso.")
        if channel == "email" and not part["principal"].get("email"):
            raise CollabError("Para invitar por correo hace falta su correo.")
        token = M.new_token()
        rec = {"id": M.new_id("in"), "space_id": sid, "principal_id": pid, "channel": channel,
               "token_hash": M.token_hash(token), "created": time.time(), "expires": expires}
        with self.st.tx() as db:
            self.st.insert(db, "invitation", rec)
            self.st.log(db, "invitation.create", sid, by, pid, channel)
        return self.st.one("select * from invitation where id = ?", (rec["id"],)), token

    def accept(self, token: str, now: float | None = None) -> dict:
        """Acepta con el token. Por correo verifica a la persona (ha demostrado que lee ese buzón)."""
        now = time.time() if now is None else now
        inv = self.st.one("select * from invitation where token_hash = ?", (M.token_hash(token),))
        if not inv or inv["revoked_at"]:
            raise CollabError("Esa invitación no vale.")
        if inv["expires"] and inv["expires"] <= now:
            raise CollabError("Esa invitación ha caducado.")
        part = self.participant(inv["space_id"], inv["principal_id"])
        if part["revoked_at"]:
            raise CollabError("A esa persona se le quitó el acceso.")
        with self.st.tx() as db:
            if not inv["accepted_at"]:
                self.st.update(db, "invitation", {"id": inv["id"]}, {"accepted_at": now})
                self.st.update(db, "participant", {"space_id": inv["space_id"], "principal_id": inv["principal_id"]},
                               {"accepted_at": now})
                if inv["channel"] == "email":
                    self.st.update(db, "principal", {"id": inv["principal_id"]}, {"verified": 1})
                self.st.log(db, "invitation.accept", inv["space_id"], inv["principal_id"])
        return self.participant(inv["space_id"], inv["principal_id"])

    def revoke_invitation(self, iid: str, by: str = "owner") -> None:
        inv = self.st.one("select * from invitation where id = ?", (iid,))
        if not inv:
            raise CollabError("Esa invitación no existe.")
        with self.st.tx() as db:
            self.st.update(db, "invitation", {"id": iid}, {"revoked_at": time.time()})
            self.st.log(db, "invitation.revoke", inv["space_id"], by, inv["principal_id"])

    def invitations(self, sid: str) -> list[dict]:
        return self.st.q("select * from invitation where space_id = ? order by created", (sid,))

"""Comparticiones de COLLABORATION (sin Qt): resolver, fijar la lista, grants y «¿puede?».

Un Share se prepara (`create`), se mira qué entraría (`plan`, sin tocar nada) y se publica (`publish`): entonces
su contenido queda **fijado** como lista de elementos, cada uno con su versión (D-08, D-15). Compartir una carpeta
no da acceso a la carpeta: da acceso a lo que había dentro al publicar. «Seguir» (`follow`) vuelve a resolver al
republicar y dice qué entra y qué sale. Un grant nunca alcanza nada fuera de la lista.

Fuera siempre, con su motivo: lo que la privacidad de LIBRARY no deja publicar, lo marcado como no compartible
(`perms.portal = false` o `perms.share = false`) cuando entra por una carpeta/entidad, y lo que no está en LIBRARY.

Esta fase no sube nada: `transport` sigue en «local» hasta C2 (Drive).
"""
from __future__ import annotations

import os
import time

from collab import model as M
from collab import policy as P
from collab import roles as R
from collab.model import CollabError

SKIP_DIRS = {".phootflow", ".git", "__pycache__"}
# Lo único que se puede dar a «cualquiera con el enlace» (D-16, D-19): nunca nada con efecto.
LINK_PERMISSIONS = {"view", "favorite", "comment", "download.preview"}


class Shares:
    def __init__(self, store, spaces, catalog, refs, resolvers: dict | None = None):
        self.st = store
        self.spaces = spaces
        self.cat = catalog
        self.refs = refs
        self.resolvers = {"asset": self._r_assets, "folder": self._r_folder, "entity": self._r_entity,
                          "project": self._r_entity, "collection": self._r_collection}
        self.resolvers.update(resolvers or {})

    # ================================================================== crear y leer
    def create(self, space_id: str, purpose: str, scope_kind: str, source: dict, title: str = "",
               follow: bool = False, download: dict | None = None, expires: float | None = None,
               protection_profile: str = "") -> dict:
        self.spaces.get(space_id)
        if purpose not in M.PURPOSES:
            raise CollabError(f"Propósito desconocido: «{purpose}».")
        if scope_kind not in M.SCOPE_KINDS:
            raise CollabError(f"Alcance desconocido: «{scope_kind}».")
        if scope_kind not in self.resolvers:
            raise CollabError(f"Compartir «{M.SCOPE_KINDS[scope_kind]}» aún no está disponible.")
        rec = {"id": M.new_id("sh"), "space_id": space_id, "title": title.strip() or M.PURPOSES[purpose],
               "purpose": purpose, "scope_kind": scope_kind, "source": dict(source or {}), "follow": int(follow),
               "download": M.clean_download(download, purpose), "expires": expires,
               "protection_profile": protection_profile, "created": time.time()}
        with self.st.tx() as db:
            self.st.insert(db, "share", rec)
            self.st.log(db, "share.create", space_id, "owner", rec["id"], f"{rec['title']} · {purpose}")
        return self.get(rec["id"])

    def get(self, sid: str) -> dict:
        s = self.st.one("select * from share where id = ?", (sid,))
        if not s:
            raise CollabError("Esa compartición no existe.")
        return s

    def of_space(self, space_id: str) -> list[dict]:
        return self.st.q("select * from share where space_id = ? order by created", (space_id,))

    def items(self, sid: str, include_removed: bool = False) -> list[dict]:
        sql = "select * from share_item where share_id = ?" + ("" if include_removed else " and removed_at is null")
        return self.st.q(sql + " order by ord, added_at", (sid,))

    def update(self, sid: str, **fields) -> dict:
        """title, download, expires, follow, protection_profile."""
        s = self.get(sid)
        sets = {}
        if "title" in fields:
            sets["title"] = str(fields["title"]).strip() or s["title"]
        if "download" in fields:
            sets["download"] = M.clean_download(fields["download"], s["purpose"])
        if "expires" in fields:
            sets["expires"] = fields["expires"]
        if "follow" in fields:
            sets["follow"] = int(bool(fields["follow"]))
        if "protection_profile" in fields:
            sets["protection_profile"] = str(fields["protection_profile"] or "")
        if sets:
            with self.st.tx() as db:
                self.st.update(db, "share", {"id": sid}, sets)
                self.st.log(db, "share.update", s["space_id"], "owner", sid, ", ".join(sorted(sets)))
        return self.get(sid)

    # ================================================================== resolver
    def _r_assets(self, src: dict) -> list[str]:
        return [str(a) for a in src.get("assets", [])]

    def _r_folder(self, src: dict) -> list[str]:
        from library import catalog as C
        root = src.get("path") or ""
        if not os.path.isdir(root):
            raise CollabError("Esa carpeta no existe.")
        out = []
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("."))
            if not src.get("recursive", True):
                dirs[:] = []
            for f in sorted(files):
                if not f.startswith("."):
                    out.append(C.asset_id(os.path.join(d, f)))
        return out

    def _r_entity(self, src: dict) -> list[str]:
        ref = src.get("entity") or ""
        if not self.cat.entity(ref):
            raise CollabError("Esa entidad no está en LIBRARY.")
        return sorted(self.cat.assets_of(ref))

    def _r_collection(self, src: dict) -> list[str]:
        """Colección de la biblioteca de Flow (mismos ids que LIBRARY). Se importa solo si se usa."""
        import flow_assets as FA
        lib = FA.Library(src["library"]) if src.get("library") else None
        if lib is None or lib.collection(src.get("collection", "")) is None:
            raise CollabError("Esa colección no existe.")
        return list(lib.collection_items(src["collection"]))

    def plan(self, sid: str) -> dict:
        """Qué entraría ahora y qué se queda fuera (con el motivo). No toca nada."""
        s = self.get(sid)
        return self._plan(s)

    def _plan(self, s: dict) -> dict:
        explicit = s["scope_kind"] == "asset"
        ids = self.resolvers[s["scope_kind"]](s["source"])
        skip = set(s["source"].get("exclude") or [])
        items, excluded, seen = [], [], set()
        for aid in ids:
            if aid in seen:
                continue
            seen.add(aid)
            a = self.cat.asset(aid)
            if not a:
                excluded.append({"asset_id": aid, "name": "", "reason": "No está en LIBRARY."})
                continue
            if aid in skip:
                excluded.append({"asset_id": aid, "name": a["name"], "reason": "Lo has quitado."})
                continue
            if is_reference(a):          # «Solo referencia» (references/): nunca sale, ni elegida a mano
                excluded.append({"asset_id": aid, "name": a["name"], "reason": "Solo referencia: no se comparte."})
                continue
            if not explicit and (a["perms"].get("portal") is False or a["perms"].get("share") is False):
                excluded.append({"asset_id": aid, "name": a["name"], "reason": "Marcado como no compartible."})
                continue
            pv = self.cat.privacy(aid)
            if pv["blocked"]:
                excluded.append({"asset_id": aid, "name": a["name"], "reason": "Privacidad: " + " ".join(pv["reasons"])})
                continue
            items.append({"asset_id": aid, "name": a["name"], "type": a["type"]})
        notes = []
        refs = sum(1 for e in excluded if e["reason"].startswith("Solo referencia"))
        if refs:
            from references import model as RM
            notes.append(RM.omitted_text(refs) + ".")
        if excluded:
            notes.append(f"{len(excluded)} archivo(s) se quedan fuera.")
        return {"items": items, "excluded": excluded, "notes": notes}

    # ================================================================== publicar (fijar la lista)
    def publish(self, sid: str, by: str = "owner") -> dict:
        """Fija la lista con la versión de cada archivo. La primera vez resuelve el alcance; las siguientes, solo si
        el Share «sigue» su origen; si no, conserva la lista y pone al día las versiones (reenviar tras retocar)."""
        s = self.get(sid)
        if s["revoked_at"]:
            raise CollabError("Esa compartición está cerrada.")
        current = {it["key"]: it for it in self.items(sid)}
        first = s["published_at"] is None
        if first or s["follow"]:
            plan = self._plan(s)
            wanted = [x["asset_id"] for x in plan["items"]]
        else:
            plan = {"excluded": [], "notes": []}
            wanted = [it["asset_id"] for it in current.values()]
        stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "missing": 0,
                 "excluded": len(plan["excluded"])}
        rows, now = [], time.time()
        for aid in wanted:
            try:
                ref = self.refs.for_asset(aid)
            except CollabError:
                stats["missing"] += 1
                continue
            rows.append(ref)
        with self.st.tx() as db:
            keep = set()
            for n, ref in enumerate(rows):
                key = M.ref_key(ref)
                keep.add(key)
                old = current.get(key)
                if old is None:
                    gone = db.execute("select 1 from share_item where share_id = ? and key = ?", (sid, key)).fetchone()
                    if gone:
                        db.execute("delete from share_item where share_id = ? and key = ?", (sid, key))
                    self.st.insert(db, "share_item", {"share_id": sid, "key": key, "ref": ref,
                                                      "asset_id": ref["asset_id"], "version_id": ref["version_id"],
                                                      "label": ref["name"], "ord": n, "added_at": now})
                    stats["added"] += 1
                elif old["version_id"] != ref["version_id"]:
                    self.st.update(db, "share_item", {"share_id": sid, "key": key},
                                   {"ref": ref, "version_id": ref["version_id"], "asset_id": ref["asset_id"]})
                    stats["updated"] += 1
                else:
                    stats["unchanged"] += 1
            if first or s["follow"]:
                for key in set(current) - keep:
                    self.st.update(db, "share_item", {"share_id": sid, "key": key}, {"removed_at": now})
                    stats["removed"] += 1
            self.st.update(db, "share", {"id": sid}, {"published_at": now, "notes": plan["notes"]})
            self.st.log(db, "share.publish", s["space_id"], by, sid,
                        ", ".join(f"{k} {v}" for k, v in stats.items() if v))
        return stats

    def add_items(self, sid: str, asset_ids, by: str = "owner") -> int:
        """Añade a mano (siempre explícito). Lo bloqueado por privacidad no entra."""
        s = self.get(sid)
        have = {it["key"] for it in self.items(sid)}
        n, now = 0, time.time()
        with self.st.tx() as db:
            for aid in asset_ids:
                if self.cat.privacy(aid)["blocked"] or is_reference(self.cat.asset(aid)):
                    continue
                ref = self.refs.for_asset(aid)
                key = M.ref_key(ref)
                if key in have:
                    continue
                db.execute("delete from share_item where share_id = ? and key = ?", (sid, key))
                self.st.insert(db, "share_item", {"share_id": sid, "key": key, "ref": ref, "asset_id": ref["asset_id"],
                                                  "version_id": ref["version_id"], "label": ref["name"],
                                                  "ord": len(have) + n, "added_at": now})
                n += 1
            self.st.log(db, "share.update", s["space_id"], by, sid, f"+{n}")
        return n

    def remove_items(self, sid: str, keys, by: str = "owner") -> int:
        s = self.get(sid)
        n, now = 0, time.time()
        with self.st.tx() as db:
            for key in keys:
                n += db.execute("update share_item set removed_at = ? where share_id = ? and key = ? and "
                                "removed_at is null", (now, sid, key)).rowcount
            self.st.log(db, "share.update", s["space_id"], by, sid, f"-{n}")
        return n

    def revoke(self, sid: str, by: str = "owner") -> None:
        """Cierra la compartición: desde ya, nadie ve nada de ella (el transporte la retirará en C2)."""
        s = self.get(sid)
        with self.st.tx() as db:
            self.st.update(db, "share", {"id": sid}, {"revoked_at": time.time()})
            self.st.log(db, "share.revoke", s["space_id"], by, sid)

    # ================================================================== grants
    def set_grant(self, sid: str, principal_id: str, permissions, include=(), exclude=(), by: str = "owner") -> dict:
        s = self.get(sid)
        perms = sorted(p for p in permissions if p in R.PERMISSIONS)
        if principal_id == "*":
            extra = R.expand(perms) - LINK_PERMISSIONS
            if extra:
                raise CollabError("A «cualquiera con el enlace» solo se le puede dejar ver, comentar y bajar la vista "
                                  f"con marca (no: {', '.join(sorted(extra))}).")
        else:
            self.spaces.participant(s["space_id"], principal_id)
        with self.st.tx() as db:
            db.execute("delete from grant_ where share_id = ? and principal_id = ?", (sid, principal_id))
            self.st.insert(db, "grant_", {"id": M.new_id("gr"), "share_id": sid, "principal_id": principal_id,
                                          "permissions": perms, "include": list(include), "exclude": list(exclude)})
            self.st.log(db, "grant.set", s["space_id"], by, sid, f"{principal_id}: {', '.join(perms)}")
        return self.st.one("select * from grant_ where share_id = ? and principal_id = ?", (sid, principal_id))

    def remove_grant(self, sid: str, principal_id: str, by: str = "owner") -> None:
        s = self.get(sid)
        with self.st.tx() as db:
            db.execute("delete from grant_ where share_id = ? and principal_id = ?", (sid, principal_id))
            self.st.log(db, "grant.remove", s["space_id"], by, sid, principal_id)

    def grants(self, sid: str) -> list[dict]:
        return self.st.q("select * from grant_ where share_id = ?", (sid,))

    # ================================================================== ¿puede?
    def context(self, principal_id: str, sid: str | None = None, key: str | None = None,
                version_id: str | None = None, now: float | None = None, owner_rights=None) -> dict:
        """El ctx de `policy.decide` con lo que hay guardado (lo mismo que mandará Cloud a su función)."""
        p = self.spaces.principal(principal_id)
        share = self.get(sid) if sid else None
        part = None
        if p["kind"] != "owner" and share:
            try:
                part = self.spaces.participant(share["space_id"], principal_id)
            except CollabError:
                part = None
        item = None
        if key is not None:
            row = self.st.one("select * from share_item where share_id = ? and key = ? and removed_at is null",
                              (sid, key)) if sid else None
            aid = (row or {}).get("asset_id") or ""
            priv = self.cat.privacy(aid) if aid else {"blocked": False}
            shows = []
            if aid and priv.get("blocked"):
                from library import catalog as C
                shows = [r["object"] for r in self.cat.relations(C.asset_ref(aid), predicate="depicts",
                                                                   direction="out")]
            item = {"key": key, "version_id": version_id or (row or {}).get("version_id", ""),
                    "privacy": {"blocked": bool(priv.get("blocked")), "shows": shows}}
        return {
            "now": time.time() if now is None else now,
            "roles": {k: {"permissions": v["permissions"]} for k, v in self.spaces.roles().items()},
            "principal": {"id": p["id"], "kind": p["kind"], "verified": bool(p.get("verified")),
                          "revoked_at": p.get("revoked_at")},
            "participant": None if part is None else {
                "role": part["role"], "extra": part["extra"], "denied": part["denied"],
                "accepted": bool(part["accepted_at"]), "expires": part["expires"], "revoked_at": part["revoked_at"],
                "scope": part["scope"].get("items") if "items" in part["scope"] else None},
            "share": None if share is None else {
                "id": share["id"], "revoked_at": share["revoked_at"], "expires": share["expires"],
                "published": share["published_at"] is not None, "transport": share["transport"],
                "download": share["download"], "items": {it["key"]: it["version_id"] for it in self.items(sid)}},
            "grants": [{"principal": g["principal_id"], "permissions": g["permissions"], "include": g["include"],
                        "exclude": g["exclude"]} for g in (self.grants(sid) if sid else [])],
            "item": item,
            "principal_entities": (part or {}).get("scope", {}).get("represents", []) if part else [],
            "owner_rights": None if owner_rights is None else list(owner_rights),
        }

    def can(self, principal_id: str, action: str, sid: str | None = None, key: str | None = None,
            version_id: str | None = None, now: float | None = None, owner_rights=None) -> P.Decision:
        return P.decide(self.context(principal_id, sid, key, version_id, now, owner_rights), action)

    def visible(self, principal_id: str, sid: str, now: float | None = None) -> list[dict]:
        """Los elementos que esa persona puede ver de un Share (lo que le enseñará el transporte)."""
        return [it for it in self.items(sid) if self.can(principal_id, "view", sid, it["key"], now=now)]

    # ================================================================== estado para LIBRARY
    def status_many(self, asset_ids) -> dict[str, list[dict]]:
        """{asset_id: [{share_id, title, purpose, published, expires, transport}]} de las comparticiones abiertas."""
        ids = list(dict.fromkeys(asset_ids))
        out: dict[str, list[dict]] = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            rows = self.st.q(
                "select si.asset_id, s.id, s.title, s.purpose, s.published_at, s.expires, s.transport "
                "from share_item si join share s on s.id = si.share_id where si.removed_at is null and "
                f"s.revoked_at is null and si.asset_id in ({', '.join('?' * len(chunk))})", chunk)
            for r in rows:
                out.setdefault(r["asset_id"], []).append({
                    "share_id": r["id"], "title": r["title"], "purpose": r["purpose"],
                    "published": r["published_at"] is not None, "expires": r["expires"], "transport": r["transport"]})
        return out


def is_reference(a) -> bool:
    """Una referencia de apoyo con la marca «Solo referencia» (tipo «reference» de LIBRARY, R-5)."""
    return bool(a) and a.get("type") == "reference" and (a.get("meta") or {}).get("ref_only", True) is not False

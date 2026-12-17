"""Motor de permisos de COLLABORATION (puro: sin E/S, sin Qt). docs/PHOOTFLOW_PERMISSION_MODEL.md §5.

`decide(ctx, action)` recibe todo lo que necesita en un dict **serializable en JSON** —así los mismos casos de
`tests/data/collab_policy_cases.json` los podrá ejecutar la función de Cloud en TypeScript (paridad, como
`derechos.py`/`derechos.ts`)— y devuelve `Decision(ok, code, reason)` con el motivo en español.

    ctx = {
      "now": 1700000000.0,
      "roles": {id: {"permissions": [...]}},                       # de collab.roles.roles()
      "principal": {"id", "kind": owner|member|guest|link, "verified": bool, "revoked_at": float|None},
      "participant": {"role", "extra": [], "denied": [], "accepted": bool, "expires": float|None,
                      "revoked_at": float|None, "scope": None | [claves de elemento]} | None,
      "share": {"id", "revoked_at", "expires", "published": bool, "transport", "download": {preview, final, original},
                "items": {clave: version_id}} | None,
      "grants": [{"principal": id | "*", "permissions": [...], "include": [], "exclude": []}],
      "item": {"key", "version_id", "privacy": {"blocked": bool, "shows": [refs]}} | None,
      "principal_entities": [refs],                                # a quién representa (él mismo, su equipo)
      "owner_rights": [códigos] | None,                            # None = sin restricción comercial (token v1)
    }

Orden (el primero que dice que no, gana): revocado/caducado → acción desconocida → rol − denegados → alcance del
participante → lista del Share y su versión → grant y exclusiones → privacidad → descargas → identidad para lo que
tiene efecto → derechos comerciales del dueño.
"""
from __future__ import annotations

from dataclasses import dataclass

from collab import roles as R

EFFECTFUL = ("select", "approve", "download.original", "edit", "upload", "invite", "manage")
CLOUD_RIGHT = "collab.cloud"


@dataclass(frozen=True)
class Decision:
    ok: bool
    code: str
    reason: str

    def __bool__(self) -> bool:
        return self.ok


def _no(code: str, reason: str) -> Decision:
    return Decision(False, code, reason)


def _expired(rec: dict | None, now: float) -> bool:
    return bool(rec and rec.get("expires") and float(rec["expires"]) <= now)


def _revoked(rec: dict | None) -> bool:
    return bool(rec and rec.get("revoked_at"))


def permissions(ctx: dict) -> set[str]:
    """Permisos efectivos del participante (rol + extra − denegados), antes de mirar ningún elemento."""
    p = ctx.get("principal") or {}
    if p.get("kind") == "owner":
        return set(R.PERMISSIONS)
    part = ctx.get("participant")
    if not part:
        return set()
    role = (ctx.get("roles") or {}).get(part.get("role"))
    return R.role_permissions(role, part.get("extra"), part.get("denied"))


def decide(ctx: dict, action: str) -> Decision:
    now = float(ctx.get("now") or 0)
    p = ctx.get("principal") or {}
    part = ctx.get("participant")
    share = ctx.get("share")
    item = ctx.get("item")

    if action not in R.PERMISSIONS:
        return _no("unknown_action", f"Acción desconocida: «{action}».")
    if p.get("kind") == "owner":
        return Decision(True, "owner", "Es tuyo.")
    if _revoked(p):
        return _no("revoked", "Ya no tiene acceso: se le quitó.")
    if not part or _revoked(part):
        return _no("not_participant", "No participa en este espacio.")
    if not part.get("accepted"):
        return _no("not_accepted", "Todavía no ha aceptado la invitación.")
    if _expired(part, now):
        return _no("expired", "Su acceso ha caducado.")

    perms = permissions(ctx)
    if action not in perms:
        role = part.get("role") or "?"
        return _no("role", f"Su rol («{role}») no permite «{action}».")

    if item is not None:
        key = item.get("key")
        scope = part.get("scope")
        if scope is not None and key not in scope:
            return _no("scope", "Ese elemento no está en su alcance.")
        if share is None:
            return _no("not_shared", "Ese elemento no se ha compartido.")
        if _revoked(share):
            return _no("share_revoked", "Esa compartición se ha cerrado.")
        if _expired(share, now):
            return _no("share_expired", "Esa compartición ha caducado.")
        if not share.get("published"):
            return _no("not_published", "Esa compartición aún no se ha publicado.")
        items = share.get("items") or {}
        if key not in items:
            return _no("not_in_share", "Ese elemento no está en la compartición.")
        if item.get("version_id") and items[key] and item["version_id"] != items[key]:
            return _no("other_version", "Esa versión no es la que se compartió.")
        grants = [g for g in ctx.get("grants") or [] if g.get("principal") in (p.get("id"), "*")]
        granted = set()
        for g in grants:
            inc = g.get("include") or []
            if key in (g.get("exclude") or []) or (inc and key not in inc):
                continue
            granted |= R.expand(g.get("permissions") or [])
        if action not in granted:
            return _no("no_grant", "La compartición no le da ese permiso sobre este elemento.")
        priv = item.get("privacy") or {}
        if priv.get("blocked") and not (set(priv.get("shows") or ()) & set(ctx.get("principal_entities") or ())):
            return _no("privacy", "Privacidad: muestra a alguien que no ha dado permiso para publicar.")
        if action.startswith("download."):
            kind = action.split(".", 1)[1]
            if not (share.get("download") or {}).get(kind):
                return _no("download_policy", "Esta compartición no deja descargar eso.")

    if action in EFFECTFUL and not p.get("verified"):
        return _no("unverified", "Sin identidad verificada: queda como propuesta hasta que lo confirmes.")

    rights = ctx.get("owner_rights")
    if rights is not None and share is not None and share.get("transport") == "cloud" and CLOUD_RIGHT not in rights:
        return _no("plan", "Tu plan no incluye compartir por PhootFlow Cloud.")
    return Decision(True, "ok", "")


def allowed(ctx: dict) -> list[str]:
    """Las acciones que salen que sí, en el orden del vocabulario."""
    return [a for a in R.PERMISSIONS if decide(ctx, a).ok]

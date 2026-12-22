"""Publicar el portal de ENTITY HUB en Google Drive (COLLABORATION C5, sin Qt; D-14, D-16).

**NO CONECTAR A NINGUNA PANTALLA NI ACCIÓN** hasta que el coordinador revise esta versión (22/12/2026). La prueba con
Drive y correo de verdad es de David; las pruebas usan un Drive simulado y no envían nada.

Quién ve qué (`Hub.portal_plan`, que ya deja fuera lo que la privacidad no permite y, en entidades que pueden tener
menores, las fotos sin confirmar quién sale):

- **Grupos = rol + alcance exacto** (áreas, proyectos, entidades y permisos). Nunca la unión de un rol: dos
  entrenadores de equipos distintos no ven lo del otro. Solo el equipo (`SHARED_ROLES`: dirección, comunicación,
  entrenadores, fotógrafo) comparte carpeta con quien tiene su mismo alcance; familias, deportistas, clientes y
  proveedores van **cada uno en su carpeta**, aunque el alcance coincida (Google no documenta que quien comparte una
  carpeta no vea a los demás ni sus comentarios).
- **Acceso por correo** (permiso `type=user`, «commenter» si el rol puede comentar, «reader» si no). Nunca
  «cualquiera con el enlace»: el enlace no sirve a quien no tiene el permiso, y se quita persona a persona. Sin correo
  no entra, y se dice. Google avisa por correo a cada persona (`SHARE_NOTICE`, para explicarlo antes de publicar).
- La carpeta de un grupo se identifica por su clave (`group_key`), no por su nombre: si a alguien le cambia el alcance,
  cambia de carpeta y se le quita la anterior **antes** de darle la nueva.

Orden y cortes (`publish`):
1. **Retirar primero**: quitar los permisos de quien ya no está o cambió de grupo, sacar los archivos que ya no entran
   y los grupos que sobran. Un archivo retirado se **mueve** fuera de lo compartido (a una carpeta privada), se
   comprueba que ya no le queda ningún permiso ajeno y solo entonces va a la papelera: en Drive la papelera sola no
   quita el acceso a quien lo tenía, y al mover se vuelven a calcular los permisos heredados.
2. **Comprobar los permisos reales** de la carpeta del portal y de cada grupo (`drive.permissions`, también los
   heredados de las de encima): si hay alguno que no es tuyo ni de los miembros del grupo («cualquiera» incluido),
   no se sube nada y se dice cuál (`PortalBlocked`).
3. Subir (cada archivo con `appProperties` del activo: si se cortó entre subir y apuntarlo, se reconoce y no se
   duplica) y, al final, compartir con quien falta.
El estado (`portal["drive"]`) se guarda en el hub tras cada archivo y cada permiso. Al retirar, lo que Drive dice que
ya no existe (404, borrado a mano) cuenta como quitado; otro fallo se apunta y **se sigue con lo demás**, y si hubo
alguno no se sube nada y se dice qué (igual en `unpublish`). Lo permitido se reconoce por el id del permiso que se
apuntó y por el correo sin mayúsculas. La carpeta «retirado» se comprueba antes de mover nada a ella.

Caducidad: `PORTAL_DAYS` = None hasta que David apruebe el valor (la lámina propone 90 días); `portal["expires"]`
(a mano, solo avisa) sigue igual. `preview` = lo mismo que `publish` sin tocar Drive, para la pantalla.
"""
from __future__ import annotations

import hashlib
import json
import os

from collab.transport import drive as LD

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
SHARED_ROLES = ("direction", "communication", "coach", "photographer")     # el equipo: comparten carpeta
COMMENT = "comment"
PORTAL_DAYS: int | None = None      # propuesta de la lámina: 90 días. Lo decide David: hasta entonces, sin caducidad
RETIRED = "PhootFlow · retirado del portal"
SHARE_NOTICE = ("Al publicar, Google enviará un correo a cada persona avisando de que has compartido con ella una "
                "carpeta de Drive. Para abrirla tendrá que entrar con una cuenta de Google de ese correo.")
LIMITS = ("Cada persona entra con su correo: el enlace no sirve a nadie más, y se le quita el acceso a ella sola.",
          "Quien no tenga una cuenta de Google con ese correo tendrá que crearla para entrar.",
          "Drive no dice quién entra ni cuándo, ni deja ocultar a quién más tiene acceso a una carpeta: por eso las "
          "familias, los deportistas y los clientes van cada uno en su carpeta, y solo el equipo la comparte.",
          "Solo se suben vistas reducidas con marca de las imágenes; los originales nunca salen.",
          "En Drive la papelera no quita el acceso a quien ya lo tenía: lo que sale del portal se saca antes de la "
          "carpeta compartida y se comprueba.")


class PortalBlocked(RuntimeError):
    """No se publica: hay un acceso en Drive que no debería estar (`perms` = los permisos ajenos)."""

    def __init__(self, msg: str, perms: list[dict] | None = None):
        super().__init__(msg)
        self.perms = perms or []


def group_key(grant: dict, per_person: bool) -> str:
    """Clave estable del grupo: rol + alcance exacto + permisos (+ la persona, si va sola)."""
    k = {"role": grant["role"], "scope": grant.get("scope") or {}, "perms": sorted(grant.get("permissions") or [])}
    if per_person:
        k["who"] = grant["principal"]
    return hashlib.sha256(json.dumps(k, sort_keys=True).encode()).hexdigest()[:16]


def _label(hub, ref: str, g: dict, per_person: bool) -> str:
    role = hub.roles.get(g["role"], {}).get("label", g["role"])
    if per_person:
        return f"{g['display']} ({role})"
    sc = g.get("scope") or {}
    areas = {a["id"]: a["label"] for a in hub.areas(ref)}
    names = ["todo" if x == "*" else areas.get(x, x) for x in sc.get("areas") or []]
    for r in (sc.get("projects") or []) + (sc.get("entities") or []):
        e = hub.cat.entity(r)
        names.append(e["name"] if e else r)
    return f"{role} · {', '.join(names)}" if names else role


def groups(hub, ref: str, plan: dict | None = None) -> tuple[dict[str, dict], list[dict]]:
    """({clave: {name, role, items, comment, members: {id: {name, email}}}}, quién no entra y por qué)."""
    plan = plan or hub.portal_plan(ref)
    out: dict[str, dict] = {}
    left: list[dict] = []
    for g in plan.get("grants") or []:
        if not g.get("email") or "@" not in g["email"]:
            left.append({"principal": g["principal"], "name": g["display"],
                         "why": "No tiene correo: añádeselo para darle acceso."})
            continue
        per_person = g["role"] not in SHARED_ROLES
        k = group_key(g, per_person)
        grp = out.setdefault(k, {"name": _label(hub, ref, g, per_person), "role": g["role"], "items": g["items"],
                                 "comment": COMMENT in (g.get("permissions") or []), "members": {}})
        grp["members"][g["principal"]] = {"name": g["display"], "email": g["email"]}
    names: dict[str, int] = {}
    for grp in sorted(out.values(), key=lambda x: x["name"]):     # nombres repetidos: con un número
        n = names[grp["name"]] = names.get(grp["name"], 0) + 1
        if n > 1:
            grp["name"] = f"{grp['name']} ({n})"
    return out, left


def preview(hub, ref: str) -> dict:
    """Lo que se publicaría, sin tocar Drive: grupos con personas y elementos, quién no entra, qué queda fuera."""
    plan = hub.portal_plan(ref)
    gs, left = groups(hub, ref, plan)
    return {"groups": [{"key": k, "name": g["name"], "people": [m["name"] for m in g["members"].values()],
                        "items": len(g["items"]), "comment": g["comment"]} for k, g in gs.items()],
            "left_out": left, "unconfirmed_out": plan.get("unconfirmed_out") or [], "notes": plan.get("notes") or [],
            "notice": SHARE_NOTICE, "limits": LIMITS, "expires_days": PORTAL_DAYS}


# ------------------------------------------------------------------ publicar
class _State:
    """`portal["drive"]` del hub, guardado tras cada paso."""

    def __init__(self, hub, ref: str):
        self.hub, self.ref = hub, ref
        cfg = hub.config(ref)
        self.d = dict(cfg["portal"].get("drive") or {})
        self.d.setdefault("groups", {})

    def save(self) -> None:
        cfg = self.hub.config(self.ref)
        cfg["portal"]["drive"] = self.d
        self.hub.save(cfg)


def _foreign(perms: list[dict], allowed: set[str], ids: set[str] = frozenset()) -> list[dict]:
    """Los permisos que no son del dueño ni de los permitidos, por su id (el que se apuntó al dar acceso) o por su
    correo sin mayúsculas ni espacios. «Cualquiera» siempre es ajeno."""
    allowed = {e.strip().lower() for e in allowed}
    return [p for p in perms if p["role"] != "owner" and p.get("id") not in ids
            and (p["type"] != "user" or (p.get("email") or "").strip().lower() not in allowed)]


def _gone(e: Exception) -> bool:
    """Drive dice que ya no existe (lo borró alguien a mano): lo que se quería quitar ya está quitado."""
    return getattr(e, "code", None) == 404


def _retire(drive, st: _State, gk: str, aid: str, retired: str, stats: dict) -> None:
    """Saca un archivo de lo compartido, comprueba que ya no lo ve nadie más y lo manda a la papelera."""
    g = st.d["groups"][gk]
    x = g["files"][aid]
    try:
        drive.move(x["file_id"], retired, g["folder"])
        left = _foreign(drive.permissions(x["file_id"]), set())
        if left:
            raise PortalBlocked(f"«{x.get('name', aid)}» sigue compartido tras sacarlo del portal: revísalo en "
                                "Drive.", left)
        drive.trash(x["file_id"])
    except PortalBlocked:
        raise
    except Exception as e:  # noqa: BLE001 - un 404 es que ya no estaba; lo demás lo decide quien llama
        if not _gone(e):
            raise
    del g["files"][aid]
    stats["removed"] += 1
    st.save()


def _unshare_member(drive, st: _State, links, gk: str, mid: str, stats: dict) -> None:
    g = st.d["groups"][gk]
    m = g["members"][mid]
    if m.get("perm"):
        try:
            drive.unshare_user(g["folder"], m["perm"])
        except Exception as e:  # noqa: BLE001
            if not _gone(e):
                raise
    old = links.find("entity_hub", f"{st.ref}#{gk}#{mid}")
    if old and old["revoked_at"] is None:
        links.mark_revoked(old["id"], "manual")
    del g["members"][mid]
    stats["unshared"] += 1
    st.save()


def publish(drive, hub, ref: str, parent: str = "root", profile: str | None = None, notify: bool = True,
            progress=None) -> dict:
    """Sube o pone al día el portal. Devuelve {uploaded, updated, unchanged, removed, skipped, shared, unshared,
    groups: {clave: nombre}, left_out, notes}. `PortalBlocked` si hay un acceso que no debería estar."""
    from protection import profiles as PP
    from protection import renditions as RN
    plan = hub.portal_plan(ref)
    if not plan["enabled"]:
        raise ValueError("El portal de esta entidad está desactivado.")
    want, left = groups(hub, ref, plan)
    st = _State(hub, ref)
    stats = {"uploaded": 0, "updated": 0, "unchanged": 0, "removed": 0, "skipped": 0, "shared": 0, "unshared": 0,
             "groups": {k: g["name"] for k, g in want.items()}, "left_out": left,
             "notes": list(plan.get("notes") or [])}
    prof = PP.get(profile or st.d.get("profile") or PP.DEFAULT, hub.cfg)
    cache = RN.default_dir(hub.cfg)
    links = LD.Links.for_cfg(hub.cfg)
    try:
        if not st.d.get("root"):
            st.d["root"] = drive.ensure_folder(f"{plan['title']} · Portal", parent)
            st.save()
        if not st.d.get("retired"):
            st.d["retired"] = drive.ensure_folder(RETIRED, parent)
            st.save()
        retired = st.d["retired"]
        bad = _foreign(drive.permissions(retired), set())      # lo retirado no puede ir a un sitio compartido
        if bad:
            raise PortalBlocked(f"La carpeta «{RETIRED}» está compartida (" +
                                ", ".join(p.get("email") or p["type"] for p in bad) +
                                "): lo que se saca del portal seguiría a la vista. Quita ese acceso en Drive.", bad)
        # 1) retirar: grupos que sobran, personas que ya no están o cambiaron de correo, archivos que ya no entran.
        #    Un fallo no para las demás retiradas; si hubo alguno, no se sube nada.
        failed: list[str] = []

        def attempt(what, fn, *args):
            try:
                fn(*args)
            except PortalBlocked as e:
                failed.append(f"{what}: {e}")
            except Exception as e:  # noqa: BLE001 - se sigue con lo demás y se dice al final
                failed.append(f"{what}: {e}")

        for gk in list(st.d["groups"]):
            g = st.d["groups"][gk]
            w = want.get(gk)
            for mid in list(g.get("members", {})):
                if not w or mid not in w["members"] or w["members"][mid]["email"] != g["members"][mid]["email"]:
                    attempt(f"quitar el acceso a {g['members'][mid].get('email', mid)}", _unshare_member, drive, st,
                            links, gk, mid, stats)
            keep = set(w["items"]) if w else set()
            for aid in list(g.get("files", {})):
                if aid not in keep:
                    attempt(f"retirar «{g['files'][aid].get('name', aid)}»", _retire, drive, st, gk, aid, retired,
                            stats)
            if not w and not g.get("members") and not g.get("files"):
                try:
                    if g.get("folder"):
                        drive.trash(g["folder"])
                except Exception as e:  # noqa: BLE001
                    if not _gone(e):
                        failed.append(f"quitar la carpeta «{g.get('name', gk)}»: {e}")
                        continue
                del st.d["groups"][gk]
                st.save()
        if failed:
            raise PortalBlocked("No se ha podido quitar todo lo que ya no debe verse; no se ha subido nada:\n" +
                                "\n".join(failed))
        # 2) comprobar los permisos reales antes de subir nada
        bad = _foreign(drive.permissions(st.d["root"]), set())
        if bad:
            raise PortalBlocked("La carpeta del portal está compartida con alguien más (" +
                                ", ".join(p.get("email") or p["type"] for p in bad) +
                                "): todo lo de dentro lo vería. Quita ese acceso en Drive.", bad)
        for gk, w in want.items():
            g = st.d["groups"].setdefault(gk, {"name": w["name"], "files": {}, "members": {}})
            if not g.get("folder"):
                g["folder"] = drive.ensure_folder(w["name"], st.d["root"])
                st.save()
            ok = {m["email"] for m in g["members"].values()}
            try:
                perms = drive.permissions(g["folder"])
            except Exception as e:  # noqa: BLE001 - la borró alguien a mano: se vuelve a crear
                if not _gone(e):
                    raise
                g.update(folder=drive.ensure_folder(w["name"], st.d["root"]), files={}, members={})
                st.save()
                ok, perms = set(), drive.permissions(g["folder"])
            bad = _foreign(perms, ok, {m.get("perm") for m in g["members"].values() if m.get("perm")})
            if bad:
                raise PortalBlocked(f"La carpeta «{w['name']}» está compartida con alguien que no es de ese grupo (" +
                                    ", ".join(p.get("email") or p["type"] for p in bad) + ").", bad)
        # 3) subir lo que falta o cambió y, al final, compartir
        total = sum(len(w["items"]) for w in want.values())
        n = 0
        for gk, w in want.items():
            g = st.d["groups"][gk]
            for aid in w["items"]:
                n += 1
                a = hub.cat.asset(aid)
                if progress:
                    progress(n, total, a["name"] if a else aid)
                if not a or not a.get("path") or os.path.splitext(a["path"])[1].lower() not in IMAGE_EXT \
                        or not os.path.isfile(a["path"]):
                    stats["skipped"] += 1
                    continue
                v = RN.render(a["path"], prof, cache, fields={"studio": plan["title"], "project": w["name"]})
                old = g["files"].get(aid)
                if old and old.get("key") == v["key"]:
                    stats["unchanged"] += 1
                    continue
                fid = None
                if old:
                    try:
                        drive.update_content(old["file_id"], v["path"])
                        stats["updated"] += 1
                        fid = old["file_id"]
                    except Exception as e:  # noqa: BLE001 - ya no está en Drive: se vuelve a crear
                        if not _gone(e):
                            raise
                if fid is None:
                    found = drive.find_tagged(g["folder"], "pf_asset", aid)      # subido y no apuntado (corte)
                    if found:
                        fid = found[0]
                        drive.update_content(fid, v["path"])
                    else:
                        fid = drive.upload_tagged(v["path"], g["folder"], {"pf_asset": aid},
                                                  name=os.path.splitext(a["name"])[0] + ".jpg")
                    stats["uploaded"] += 1
                g["files"][aid] = {"file_id": fid, "key": v["key"], "name": a["name"]}
                st.save()
            role = "commenter" if w["comment"] else "reader"
            for mid, m in w["members"].items():
                if mid in g["members"]:
                    continue
                pid = drive.share_with(g["folder"], m["email"], role, notify=notify)
                g["members"][mid] = {"email": m["email"], "perm": pid, "role": role}
                st.save()
                links.record("entity_hub", f"{ref}#{gk}#{mid}", "portal",
                             f"{plan['title']} · {w['name']} · {m['name']}", g["folder"], "", role=role,
                             protection=prof["id"], days={"portal": PORTAL_DAYS})
                stats["shared"] += 1
    finally:
        links.close()
    if stats["skipped"]:
        stats["notes"].append(f"{stats['skipped']} archivo(s) no son imágenes: no se suben al portal de Drive.")
    for x in left:
        stats["notes"].append(f"{x['name']}: {x['why']}")
    st.d["profile"] = prof["id"]
    st.save()
    cfg = hub.config(ref)
    hub._log(cfg, "portal.publish", ", ".join(f"{k} {v}" for k, v in stats.items() if isinstance(v, int) and v))
    hub.save(cfg)
    return stats


def unpublish(drive, hub, ref: str) -> int:
    """Quita el acceso a todas las personas del portal (lo subido se queda en tu Drive, sin compartir)."""
    st = _State(hub, ref)
    links = LD.Links.for_cfg(hub.cfg)
    stats = {"unshared": 0}
    failed = []
    try:
        for gk in list(st.d["groups"]):
            for mid in list(st.d["groups"][gk].get("members", {})):
                try:
                    _unshare_member(drive, st, links, gk, mid, stats)
                except Exception as e:  # noqa: BLE001 - se sigue con los demás
                    failed.append(f"{st.d['groups'][gk]['members'][mid].get('email', mid)}: {e}")
    finally:
        links.close()
    cfg = hub.config(ref)
    hub._log(cfg, "portal.unpublish", f"{stats['unshared']} accesos quitados" + (f", {len(failed)} fallos"
                                                                                  if failed else ""))
    hub.save(cfg)
    if failed:
        raise PortalBlocked("No se ha podido quitar el acceso a:\n" + "\n".join(failed))
    return stats["unshared"]

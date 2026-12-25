"""Enlaces de Google Drive de COLLABORATION (C2, sin Qt): registro, caducidad y prórroga.

Todo enlace «cualquiera con el enlace» que PhootFlow crea en Drive (la entrega de Events, las galerías y
revisiones de Flow) queda anotado en `colab.db` (tabla `drive_link`) con su origen, tipo, perfil de protección y
**caducidad**. `enforce_expiry` quita el enlace público de los caducados (no borra nada en Drive: volver a publicar
lo comparte de nuevo) y lo apunta en la actividad.

Caducidad (David, 17/12/2026): entrega 90 días, galería y revisión de Flow 30 (`EXPIRY_DAYS`); los valores por
defecto se cambian en ⚙ (`Links.defaults`/`set_defaults`, guardados en `colab.db`); cada enlace se prorroga o
queda sin caducidad con `Links.extend`; aviso `WARN_DAYS` = 7 días antes (`expiring`, `status`). Al caducar solo se
quita el acceso público; republicar un enlace vivo no alarga su caducidad.

Entrega ≠ revisión: la entrega final («Editadas» de Events) nunca lleva marca de agua ni se reduce (perfil
`delivery`); solo las galerías de revisión pasan por un perfil de protección (`protection/`).
"""
from __future__ import annotations

import json
import os
import threading
import time

from collab import model as M
from collab.store import Store
from textos import claro

KINDS = {"delivery": "Entrega", "gallery": "Galería de revisión", "review": "Revisión", "portal": "Portal",
         "proposal": "Propuesta", "private": "Galería por correo"}
ORIGINS = ("events", "flow", "entity_hub", "history",
           # «Compartir…» de cada módulo (C6, `module_share`)
           "studio", "edits", "graphics", "vector", "fashion", "render", "forms", "sculpt",
           "portrait", "celebration", "nightlife", "realestate",   # la entrega de cada espacio (`<espacio>.delivery`)
           "live")   # las fotos del directo para los invitados, en el Drive del fotógrafo (`live.cloud`, D-395)
# Días hasta que caduca un enlace nuevo de cada tipo (None = no caduca). Aprobado por David el 17/12/2026.
EXPIRY_DAYS: dict[str, int | None] = {"delivery": 90, "gallery": 30, "review": 30,
                                      "proposal": 30,       # propuestas al cliente (H4), como las revisiones
                                      "private": 30}        # galerías por correo (person_share), igual
# (un tipo que no está aquí no caduca solo: el portal de ENTITY HUB tiene su caducidad a mano, que solo avisa)
WARN_DAYS = 7
DAY = 86400.0
STATES = {"none": "Sin caducidad", "ok": "Activo", "expiring": "Caduca pronto", "expired": "Caducado",
          "revoked": "Sin acceso público", "pending": "Pendiente de quitar"}
PENDING = "pendiente"       # `revoked_why` de un acceso que se quiso quitar y aún no se pudo (se reintenta)
NOT_VISIBLE = ("PhootFlow ya no ve esta carpeta con el permiso nuevo de Drive (solo lo que crea él). El enlace sigue "
               "abierto: quítalo en drive.google.com (Compartir › Acceso general › Restringido) o vuelve a conectar "
               "Drive y se reintentará solo")
# Tipos que no se quitan quitando el enlace de la carpeta: cada persona tiene su permiso (H4: `proposal_drive`;
# galerías por correo: `person_share`).
# Quitar el acceso = quitar el permiso a cada una y comprobarlo; si no se puede, queda «pendiente de quitar».
PER_PERSON = ("proposal", "private")
_META_KEY = "link_expiry_days"

_DDL = """
create table if not exists drive_link (
    id text primary key, origin text not null, origin_ref text not null, kind text not null,
    title text not null default '', folder_id text not null default '', url text not null default '',
    role text not null default 'reader', protection text not null default '', created real not null,
    updated real not null, expires real, revoked_at real, revoked_why text not null default '',
    unique (origin, origin_ref));
create index if not exists drive_link_expires on drive_link (expires);
"""


def default_cfg() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhootFlow")


def expiry_for(kind: str, now: float | None = None, days: dict | None = None) -> float | None:
    d = (days if days is not None else EXPIRY_DAYS).get(kind)
    return None if d is None else (now if now is not None else time.time()) + float(d) * DAY


class Links:
    def __init__(self, store: Store):
        self.st = store
        with self.st._lock:
            self.st._db.executescript(_DDL)

    @classmethod
    def for_cfg(cls, cfg_dir: str | None = None) -> "Links":
        return cls(Store.for_cfg(cfg_dir or default_cfg()))

    def close(self) -> None:
        self.st.close()

    @property
    def cfg(self) -> str:
        """La carpeta de datos de PhootFlow (`<cfg>/colaboracion/colab.db`)."""
        return os.path.dirname(os.path.dirname(os.path.abspath(self.st.path)))

    # ------------------------------------------------------------------ valores por defecto (⚙)
    def defaults(self) -> dict[str, int | None]:
        """Días por tipo: los de ⚙ si se cambiaron, si no `EXPIRY_DAYS`."""
        out = dict(EXPIRY_DAYS)
        row = self.st.one("select v from meta where k = ?", (_META_KEY,))
        if row:
            try:
                for k, v in json.loads(row["v"]).items():
                    if k in KINDS:
                        out[k] = None if v is None else max(1, int(v))
            except (ValueError, TypeError, AttributeError):
                pass
        return out

    def set_defaults(self, days: dict) -> dict[str, int | None]:
        """Cambia los días por defecto (solo para enlaces nuevos). None = no caduca."""
        cur = self.defaults()
        for k, v in (days or {}).items():
            if k not in KINDS:
                raise ValueError(f"Tipo de enlace desconocido: {k}")
            cur[k] = None if v is None else max(1, int(v))
        with self.st.tx() as db:
            db.execute("insert or replace into meta values (?, ?)", (_META_KEY, json.dumps(cur)))
            self.st.log(db, "link.defaults", "", "owner", "", json.dumps(cur))
        return cur

    # ------------------------------------------------------------------ leer
    def get(self, lid: str) -> dict | None:
        return self.st.one("select * from drive_link where id = ?", (lid,))

    def find(self, origin: str, origin_ref: str) -> dict | None:
        return self.st.one("select * from drive_link where origin = ? and origin_ref = ?", (origin, origin_ref))

    def all(self, active_only: bool = False) -> list[dict]:
        sql = "select * from drive_link" + (" where revoked_at is null" if active_only else "")
        return self.st.q(sql + " order by created")

    def expiring(self, within_days: float = WARN_DAYS, now: float | None = None) -> list[dict]:
        """Vivos que caducan en los próximos `within_days` días (el aviso de 7 días), los más urgentes primero."""
        now = time.time() if now is None else now
        return self.st.q("select * from drive_link where revoked_at is null and expires is not null "
                         "and expires > ? and expires <= ? order by expires", (now, now + within_days * DAY))

    def expired(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return self.st.q("select * from drive_link where revoked_at is null and expires is not null "
                         "and expires <= ? order by expires", (now,))

    def pending(self) -> list[dict]:
        """Los que se quisieron quitar (a mano o al caducar) y aún no se pudo: se reintentan."""
        return self.st.q("select * from drive_link where revoked_at is null and revoked_why like ? order by updated",
                         (PENDING + "%",))

    # ------------------------------------------------------------------ escribir
    def revoke(self, lid: str, drive) -> int:
        """«Quitar el acceso público» a mano: quita el enlace en Drive (nada se borra) y lo apunta. Una propuesta
        (`PER_PERSON`) quita el permiso de cada persona; si falla, queda «pendiente de quitar» y se lanza el error."""
        rec = self.get(lid)
        if not rec:
            raise ValueError("Ese enlace no existe.")
        return self.take_down(rec, drive, "manual")

    def take_down(self, rec: dict, drive, why: str, now: float | None = None) -> int:
        """Quita el acceso de `rec` y lo apunta como quitado con `why`. Si no se puede, queda pendiente (`PENDING`)
        con el motivo y se lanza: nunca se da por cerrado lo que sigue abierto."""
        if rec["kind"] in PER_PERSON:
            from collab.transport import person_share, proposal_drive
            mod = person_share if rec["kind"] == "private" else proposal_drive
            try:
                n = mod.revoke_link(self.cfg, drive, rec["origin_ref"])
            except Exception as e:
                self.mark_pending(rec["id"], f"{why}: {claro(e)}")
                raise
        else:
            try:
                n = drive.unshare(rec["folder_id"]) if rec["folder_id"] else 0
            except Exception as e:
                import drive as gdrive
                self.mark_pending(rec["id"], f"{why}: " + (NOT_VISIBLE if gdrive.not_visible(e) else str(e)))
                raise
        if rec["revoked_at"] is None:
            self.mark_revoked(rec["id"], why, now)
        return n

    def mark_pending(self, lid: str, why: str) -> None:
        """El acceso sigue abierto y se reintenta al arrancar (`enforce_expiry`)."""
        with self.st.tx() as db:
            self.st.update(db, "drive_link", {"id": lid}, {"revoked_why": f"{PENDING} · {why}"[:500],
                                                          "updated": time.time()})
            self.st.log(db, "link.pending", "", "owner", lid, why[:300])

    def record(self, origin: str, origin_ref: str, kind: str, title: str, folder_id: str, url: str,
               role: str = "reader", protection: str = "", now: float | None = None,
               days: dict | None = None) -> dict:
        """Anota (o renueva) el enlace de un origen. Un enlace que vuelve a compartirse tras caducar o quitarse
        empieza otra caducidad; uno vivo conserva la suya (republicar no la alarga)."""
        if origin not in ORIGINS or kind not in KINDS:
            raise ValueError(f"Enlace desconocido: {origin}/{kind}")
        now = time.time() if now is None else now
        old = self.find(origin, origin_ref)
        with self.st.tx() as db:
            if old is None:
                rec = {"id": M.new_id("ln"), "origin": origin, "origin_ref": origin_ref, "kind": kind,
                       "title": title, "folder_id": folder_id, "url": url, "role": role, "protection": protection,
                       "created": now, "updated": now,
                       "expires": expiry_for(kind, now, days if days is not None else self.defaults())}
                self.st.insert(db, "drive_link", rec)
                self.st.log(db, "link.create", "", "owner", rec["id"], f"{origin} · {kind} · {title}")
                lid = rec["id"]
            else:
                lid = old["id"]
                sets = {"title": title, "folder_id": folder_id, "url": url, "role": role, "protection": protection,
                        "updated": now, "kind": kind}
                if old["revoked_at"] is not None or (old["revoked_why"] or "").startswith(PENDING):
                    sets.update(revoked_at=None, revoked_why="",
                                expires=expiry_for(kind, now, days if days is not None else self.defaults()))
                    self.st.log(db, "link.reshare", "", "owner", lid, f"{origin} · {kind} · {title}")
                self.st.update(db, "drive_link", {"id": lid}, sets)
        return self.get(lid)

    def extend(self, lid: str, until: float | None) -> dict:
        """Cambia o prorroga la caducidad (None = no caduca). No vuelve a compartir uno ya quitado."""
        if not self.get(lid):
            raise ValueError("Ese enlace no existe.")
        with self.st.tx() as db:
            self.st.update(db, "drive_link", {"id": lid}, {"expires": until, "updated": time.time()})
            self.st.log(db, "link.expires", "", "owner", lid, "sin caducidad" if until is None
                        else time.strftime("%Y-%m-%d %H:%M", time.localtime(until)))
        return self.get(lid)

    def mark_revoked(self, lid: str, why: str = "manual", now: float | None = None) -> None:
        with self.st.tx() as db:
            self.st.update(db, "drive_link", {"id": lid},
                           {"revoked_at": time.time() if now is None else now, "revoked_why": why})
            self.st.log(db, "link.revoke", "", "owner", lid, why)


def status(rec: dict, now: float | None = None) -> dict:
    """Estado para la interfaz: {state (clave de STATES), label, days_left (None sin caducidad), expires}."""
    now = time.time() if now is None else now
    if rec.get("revoked_at") is not None:
        st, left = "revoked", None
    elif (rec.get("revoked_why") or "").startswith(PENDING):
        st, left = "pending", None
    elif rec.get("expires") is None:
        st, left = "none", None
    else:
        left = (rec["expires"] - now) / DAY
        st = "expired" if left <= 0 else "expiring" if left <= WARN_DAYS else "ok"
    return {"state": st, "label": STATES[st], "days_left": None if left is None else max(0, int(-(-left // 1))),
            "expires": rec.get("expires")}


def enforce_expiry(cfg_dir: str | None = None, drive=None, now: float | None = None, links: Links | None = None) -> int:
    """Quita el enlace público de los caducados (las propuestas, el permiso de cada persona) y reintenta lo
    pendiente de quitar. Devuelve cuántos. Nunca lanza: lo que falla se reintenta la próxima vez (sigue anotado como
    vivo, o como pendiente)."""
    own = links is None
    if own and not os.path.isfile(os.path.join(cfg_dir or default_cfg(), "colaboracion", "colab.db")):
        return 0                         # nada compartido en este equipo: no se crea nada
    try:
        links = links or Links.for_cfg(cfg_dir)
    except Exception:  # noqa: BLE001 - sin almacén no hay nada que hacer
        return 0
    n = 0
    try:
        due = links.expired(now)
        seen = {ln["id"] for ln in due}
        due += [ln for ln in links.pending() if ln["id"] not in seen]
        if not due:
            return 0
        if drive is None:
            import drive as gdrive
            drive = gdrive.Drive(cfg_dir or default_cfg())
            if not drive.connected():
                return 0
        for ln in due:
            try:
                expired = ln["expires"] is not None and ln["expires"] <= (time.time() if now is None else now)
                links.take_down(ln, drive, "caducado" if expired else "manual", now)
                n += 1
            except Exception:  # noqa: BLE001 - sin red o sin permiso: se reintenta en el próximo arranque
                continue
        return n
    except Exception:  # noqa: BLE001
        return n
    finally:
        if own:
            links.close()


def enforce_in_background(cfg_dir: str | None = None) -> threading.Thread:
    """Para el arranque: en un hilo de fondo, sin bloquear ni lanzar."""
    t = threading.Thread(target=enforce_expiry, args=(cfg_dir,), name="collab-expiry", daemon=True)
    t.start()
    return t

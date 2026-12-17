"""Enlaces de Google Drive de COLLABORATION (C2, sin Qt): registro, caducidad y prórroga.

Todo enlace «cualquiera con el enlace» que PhootFlow crea en Drive (la entrega de Events, las galerías y
revisiones de Flow) queda anotado en `colab.db` (tabla `drive_link`) con su origen, tipo, perfil de protección y
**caducidad**. `enforce_expiry` quita el enlace público de los caducados (no borra nada en Drive: volver a publicar
lo comparte de nuevo) y lo apunta en la actividad.

La caducidad por defecto está **pendiente de David**: `EXPIRY_DAYS` = None (no caduca, como hasta ahora) para los
tres tipos hasta que la decida. Cada enlace se puede cambiar o prorrogar con `Links.extend`.

Entrega ≠ revisión: la entrega final («Editadas» de Events) nunca lleva marca de agua ni se reduce (perfil
`delivery`); solo las galerías de revisión pasan por un perfil de protección (`protection/`).
"""
from __future__ import annotations

import os
import threading
import time

from collab import model as M
from collab.store import Store

KINDS = {"delivery": "Entrega", "gallery": "Galería de revisión", "review": "Revisión"}
ORIGINS = ("events", "flow")
# Días hasta que caduca un enlace nuevo de cada tipo; None = no caduca. PENDIENTE DE DAVID (no fijar sin él).
EXPIRY_DAYS: dict[str, int | None] = {"delivery": None, "gallery": None, "review": None}
DAY = 86400.0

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

    # ------------------------------------------------------------------ leer
    def get(self, lid: str) -> dict | None:
        return self.st.one("select * from drive_link where id = ?", (lid,))

    def find(self, origin: str, origin_ref: str) -> dict | None:
        return self.st.one("select * from drive_link where origin = ? and origin_ref = ?", (origin, origin_ref))

    def all(self, active_only: bool = False) -> list[dict]:
        sql = "select * from drive_link" + (" where revoked_at is null" if active_only else "")
        return self.st.q(sql + " order by created")

    def expired(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return self.st.q("select * from drive_link where revoked_at is null and expires is not null "
                         "and expires <= ? order by expires", (now,))

    # ------------------------------------------------------------------ escribir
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
                       "created": now, "updated": now, "expires": expiry_for(kind, now, days)}
                self.st.insert(db, "drive_link", rec)
                self.st.log(db, "link.create", "", "owner", rec["id"], f"{origin} · {kind} · {title}")
                lid = rec["id"]
            else:
                lid = old["id"]
                sets = {"title": title, "folder_id": folder_id, "url": url, "role": role, "protection": protection,
                        "updated": now, "kind": kind}
                if old["revoked_at"] is not None:
                    sets.update(revoked_at=None, revoked_why="", expires=expiry_for(kind, now, days))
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


def enforce_expiry(cfg_dir: str | None = None, drive=None, now: float | None = None, links: Links | None = None) -> int:
    """Quita el enlace público de los caducados. Devuelve cuántos. Nunca lanza: lo que falla se reintenta la
    próxima vez (el enlace sigue anotado como vivo)."""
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
        if not due:
            return 0
        if drive is None:
            import drive as gdrive
            drive = gdrive.Drive(cfg_dir or default_cfg())
            if not drive.connected():
                return 0
        for ln in due:
            try:
                if ln["folder_id"]:
                    drive.unshare(ln["folder_id"])
                links.mark_revoked(ln["id"], "caducado", now)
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

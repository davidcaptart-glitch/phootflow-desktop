"""Las personas de este equipo (D-447/D-448; sin Qt). Lo que usa la ventana del usuario (dtf: usuario.py) y la
guarda de la nube. Las carpetas las da `storage.home`; esto decide quién es quién y qué se puede subir.

Para la ventana:
- `available(cfg)` → ¿sale la opción? (solo con el servidor de la cuenta PhootFlow configurado).
- `people(cfg)` → [{id, name, last}]; `current(cfg)` → id | None.
- `unowned(cfg)` → ¿hay trabajo de antes sin dueño? (se pregunta una vez: `adopt`).
- `adopt(cfg, id, name, mine)` → «Es mío» (se queda con la carpeta de siempre y lo firmado «Tú» en colaboración) o
  «No es mío» (empieza en una carpeta suya; lo de antes no se toca ni se vuelve a preguntar).
- `switch(cfg, id, name)` → para la cola, cierra lo de la anterior y deja puesta la carpeta de la nueva para el
  **siguiente** arranque (la ventana guarda, llama y reinicia). La persona se confirma antes en el navegador.
- `pending(cfg)` → {files, bytes, text}: lo que aún no ha subido (para avisar antes de cambiar o de salir).

La guarda (`may_upload`, el único sitio que lo decide): con cuenta configurada y una carpeta que tiene dueño, solo
sube y solo se abre la nube **de su dueño** con él dentro. Salir de la cuenta para la nube en el acto
(`signed_out`); otra persona dentro, nada. La usan la cola, el espejo, el modo Nube y `drive.Drive` antes de cada
llamada. Sin cuenta configurada, o sin nadie que haya entrado nunca, todo como hoy (la licencia basta).
"""
from __future__ import annotations

import os
import time

from storage import home as H

SIGNED_OUT = "Has salido de tu cuenta: tu nube espera a que vuelvas a entrar. Lo tuyo sigue aquí."
OTHER = "Ha entrado otra persona: la nube de este trabajo es de quien lo hizo. Cambia de persona para usar la tuya."
_cache: dict = {}
TTL = 2.0


def _account(cfg_dir: str):
    import cuenta_phootflow as CP
    return CP.current(cfg_dir)


def available(cfg_dir: str) -> bool:
    try:
        return _account(cfg_dir).enabled()
    except Exception:  # noqa: BLE001
        return False


def _users() -> dict:
    return H.users(H.base())


def people(cfg_dir: str | None = None) -> list[dict]:
    us = _users().get("users") or {}
    return sorted(({"id": k, "name": v.get("name") or k, "last": v.get("last") or v.get("since") or 0}
                   for k, v in us.items()), key=lambda x: -x["last"])


def current(cfg_dir: str | None = None) -> str | None:
    return _users().get("active") or None


def owner_of(cfg_dir: str) -> str | None:
    """De quién es esta carpeta de datos (None: de nadie todavía)."""
    b = H.base()
    key = os.path.normcase(os.path.abspath(cfg_dir))
    for uid in _users().get("users") or {}:
        if os.path.normcase(os.path.abspath(H.user_root(b, uid))) == key:
            return uid
    return None


# Lo que PhootFlow crea solo (no es trabajo de nadie) y las huellas de que alguien ya trabajó aquí. Lo mismo que mira la
# ventana del usuario (usuario.has_work): un equipo recién estrenado no pregunta «¿es tuyo?» por sus propios archivos.
AUTO = ("modelos", "errores", "historial", "ia", "online", "insights", "herramientas", "motores", "perfiles",
        "perfiles_lente", "perfiles_icc", "biblioteca", "usuarios")
TRACES = ("drive_token.bin", "drive_token.json", "almacenamiento.json", os.path.join("biblioteca", "sesiones_events.json"))


def has_work(b: str) -> bool:
    """¿Alguien ha trabajado ya aquí? Un archivo en las carpetas de trabajo, una nube conectada o sesiones de Events."""
    if any(os.path.isfile(os.path.join(b, t)) for t in TRACES):
        return True
    try:
        dirs = [e.path for e in os.scandir(b) if e.is_dir() and e.name not in AUTO and not e.name.startswith(".")]
    except OSError:
        return False
    return any(files for d in dirs for _r, _d, files in os.walk(d))


_has_work = has_work


def unowned(cfg_dir: str | None = None) -> bool:
    """¿Hay trabajo de antes sin dueño, y aún no se ha preguntado?"""
    d = _users()
    return not d.get("first") and not d.get("asked") and _has_work(H.base())


def adopt(cfg_dir: str | None, uid: str, name: str = "", mine: bool = True) -> str:
    """La respuesta a «¿Es tuyo lo que hay?». Devuelve la carpeta de datos de esa persona."""
    b = H.base()
    d = H.users(b)
    uid = H._safe(uid)
    us = d.setdefault("users", {})
    us.setdefault(uid, {"name": name, "since": time.time()})
    if name:
        us[uid]["name"] = name
    if mine and not d.get("first"):
        d["first"] = uid
        _claim_collab(b, uid)
    d["asked"] = True
    d["active"] = uid
    H._write_users(b, d)
    _cache.clear()
    return H.user_root(b, uid)


def _claim_collab(root: str, uid: str) -> None:
    """Lo firmado «Tú» en colaboración pasa a contar como suyo (sin reescribir la actividad, `collab.identity`)."""
    p = os.path.join(root, "colaboracion", "colab.db")
    if not os.path.isfile(p):
        return
    try:
        from collab import identity as ID
        from collab.store import Store
        st = Store(p)
        try:
            ID._set_meta(st, ID.KEY_OWNER, uid)
        finally:
            st.close()
    except Exception:  # noqa: BLE001
        pass


def switch(cfg_dir: str | None, uid: str, name: str = "") -> str:
    """Cambiar a `uid` (ya confirmada en el navegador). Para la cola, el espejo y el historial de la actual y deja
    la carpeta de la nueva para el siguiente arranque. Devuelve esa carpeta."""
    b = H.base()
    d = H.users(b)
    uid = H._safe(uid)
    us = d.setdefault("users", {})
    if uid not in us:
        us[uid] = {"name": name, "since": time.time()}
        if not d.get("first") and not _has_work(b):
            d["first"] = uid                         # la primera, sin nada de antes: la carpeta de siempre
        d["asked"] = d.get("asked") or bool(d.get("first"))
        H._write_users(b, d)
    root = H.switch_user(uid, b=b)
    d = H.users(b)
    d["users"][uid]["last"] = time.time()
    if name:
        d["users"][uid]["name"] = name
    H._write_users(b, d)
    _cache.clear()
    return root


# ------------------------------------------------------------------ la guarda de la nube
def may_upload(cfg_dir: str) -> str | None:
    """None = se puede usar la nube de esta carpeta; si no, el motivo (para decirlo). Nunca lanza ni va a la red."""
    k = os.path.normcase(os.path.abspath(cfg_dir))
    hit = _cache.get(k)
    now = time.monotonic()
    if hit and now - hit[0] < TTL:
        return hit[1]
    why = _decide(cfg_dir)
    _cache[k] = (now, why)
    return why


def _decide(cfg_dir: str) -> str | None:
    try:
        acc = _account(cfg_dir)
        if not acc.enabled():
            return None                              # sin cuenta configurada: como hoy
        owner = owner_of(cfg_dir)
        if not owner:
            return None                              # nadie ha entrado nunca con estos datos
        import cuenta_phootflow as CP
        p = CP.active_person(acc)
        if p is None:
            return SIGNED_OUT
        return None if H._safe(p.account_id) == owner else OTHER
    except Exception:  # noqa: BLE001 - sin poder saberlo, como hoy (la cuenta apagada es lo normal)
        return None


def signed_out(cfg_dir: str) -> None:
    """Lo llama la cuenta al salir: la nube de esta carpeta para en el acto (no espera a la siguiente vuelta)."""
    _cache.clear()
    if owner_of(cfg_dir):
        H.stop_running(cfg_dir)


def signed_in(cfg_dir: str) -> None:
    """Lo llama la cuenta al entrar: si es la dueña de estos datos, la nube sigue donde estaba."""
    _cache.clear()
    try:
        if may_upload(cfg_dir) is None:
            from storage import hooks as SHK
            SHK.start_in_background(cfg_dir)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ lo que falta por subir
def pending(cfg_dir: str) -> dict:
    """{files, bytes, text}: lo que aún no está en la nube (cola de subida + cambios del modo Nube). Solo lee."""
    files, size = 0, 0
    try:
        from storage import sync as SY
        p = os.path.join(cfg_dir, "almacenamiento", "cola.db")
        if os.path.isfile(p):
            q = SY.SyncQueue(cfg_dir)
            try:
                for k, v in q.stats().items():
                    if k.startswith("upload.") and k.split(".", 1)[1] in ("queued", "running"):
                        files += v["files"]
                        size += v["bytes"]
            finally:
                q.close()
    except Exception:  # noqa: BLE001
        pass
    try:
        from storage import config as SC
        from storage import mirror_status as MS
        cfg = SC.load(cfg_dir)
        if MS.on(cfg):
            f, s = _mirror_changes(cfg_dir, cfg)
            files += f
            size += s
    except Exception:  # noqa: BLE001
        pass
    from library import cloud as LC
    text = "Todo está en la nube." if not files else \
        f"Falta por subir: {files} archivo{'s' if files != 1 else ''} ({LC.size_text(size)})."
    return {"files": files, "bytes": size, "text": text}


def _mirror_changes(cfg_dir: str, cfg: dict) -> tuple[int, int]:
    """Lo del espejo que cambió aquí desde la última vez que coincidió (solo stat)."""
    import sqlite3
    from storage import mirror as MR
    db = os.path.join(cfg_dir, "almacenamiento", "espejo.db")
    acc = (cfg.get("cloud_mode") or {}).get("account") or ""
    base = {}
    if os.path.isfile(db):
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            base = {r[0]: (r[1], r[2]) for r in c.execute(
                "select remote, lsize, lmtime from base where account = ?", (acc,))}
        finally:
            c.close()
    n = s = 0
    from storage import mirror_status as MS
    all_areas = MR.areas(cfg_dir, cfg)
    seen = set()
    for a in all_areas:
        if a.kind == "file":
            cand = [a.local] if os.path.isfile(a.local) else []
        else:
            cand = []
            for d, ds, fs in os.walk(a.local):
                ds[:] = [x for x in ds if x.lower() not in MR.SKIP_DIRS]
                cand += [os.path.join(d, f) for f in fs]
        for p in cand:
            k = os.path.normcase(os.path.abspath(p))
            if k in seen:
                continue
            w = MS._where(cfg_dir, cfg, p, all_areas)          # la zona que lo lleva (dos pueden compartir carpeta)
            if w is None:
                continue
            seen.add(k)
            try:
                st = os.stat(p)
            except OSError:
                continue
            b = base.get(w[2])
            if not b or b[0] != st.st_size or abs((b[1] or 0) - st.st_mtime) >= 0.01:
                n += 1
                s += st.st_size
    return n, s

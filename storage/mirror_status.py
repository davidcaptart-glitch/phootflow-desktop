"""El modo Nube visto desde LIBRARY (D-437; sin Qt). Las pantallas de la nube (lámina LibraryNube, D-342) hablan con
`storage.status` y `storage.conflicts`; en modo Nube el trabajo lo hace el espejo (`storage.mirror`) y no la cola.
Esto traduce entre los dos para que las mismas pantallas valgan sin cambiar:

- `states(cfg_dir, cfg, rutas)` → {ruta: FileStatus} de lo que está en una zona del espejo: «both» (igual que en la
  nube), «upload» (cambiado aquí, sube en la próxima vuelta), «cloud» (liberado), «conflict». Id `mirror:<ruta>`.
- `free`/`bring` = «Liberar espacio» y «Traer a este equipo»: comprueba otra vez que la nube tiene lo mismo, a la
  Papelera, nunca un original sin su texto aceptado ni una base de datos.
- `info`/`resolve`/`cloud_copy` = la página «Conflicto» (con los mismos `Conflict` y opciones BOTH/LOCAL/CLOUD).

Sin modo Nube, `on()` es False y nada de esto se usa."""
from __future__ import annotations

import os
import time

PREFIX = "mirror:"
_JOBS: dict[str, dict] = {}
make_provider = None          # pruebas: función(cuenta) → proveedor


def on(cfg: dict) -> bool:
    from storage import cloud_mode as CM
    return CM.is_on(cfg)


def is_mirror_id(fid) -> bool:
    return isinstance(fid, str) and fid.startswith(PREFIX)


def open_mirror(cfg_dir: str, cfg: dict | None = None, provider=None):
    """El espejo con la cuenta del modo Nube (o None)."""
    from storage import config as SC
    from storage import mirror as MR
    from storage import providers as PR
    cfg = cfg or SC.load(cfg_dir)
    aid = (cfg.get("cloud_mode") or {}).get("account")
    acc = next((a for a in cfg.get("accounts") or [] if a["id"] == aid), None)
    if not acc:
        return None
    if provider is None and make_provider is not None:       # pruebas: el Drive falso
        provider = make_provider(acc)
    if provider is None:
        provider = PR.make(dict(acc, extra=dict(acc.get("extra") or {}, cfg_dir=cfg_dir)))
    return MR.Mirror(cfg_dir, provider, account=aid, cfg=cfg)


def _where(cfg_dir: str, cfg: dict, path: str, all_areas=None):
    """(área, ruta relativa, ruta en la nube) de `path`, o None si no es del espejo."""
    from storage import mirror as MR
    from storage.providers import base as PB
    ap = os.path.normcase(os.path.abspath(path))
    found = []
    for a in all_areas if all_areas is not None else MR.areas(cfg_dir, cfg):
        k = os.path.normcase(os.path.abspath(a.local))
        if ap == k or ap.startswith(k + os.sep):
            found.append((len(k), a))
    for _n, a in sorted(found, key=lambda x: -x[0]):           # la más concreta que lo acepta (dos pueden compartir)
        rel = os.path.relpath(os.path.abspath(path), a.local).replace("\\", "/")
        rel = "" if rel == "." else rel
        if a.kind == "file" or (rel and a.allowed(rel)):
            return a, rel, PB.join(a.remote, rel) if rel else a.remote
    return None


def states(cfg_dir: str, cfg: dict, paths, mirror=None) -> dict:
    """{ruta: FileStatus} de las rutas del espejo; lo demás no sale (lo cuenta la cola, como siempre)."""
    from storage import mirror as MR
    from storage import originals as ORIG
    from storage import status as ST
    from storage import sync as SY
    own = mirror is None
    m = mirror or open_mirror(cfg_dir, cfg)
    if m is None:
        return {}
    out = {}
    try:
        acc = m.account
        freed = {os.path.normcase(r[0]): r[1] for r in m.db.execute(
            "select local, remote from freed where account = ?", (acc,))}
        conf = {r[0] for r in m.db.execute("select remote from conflict where account = ?", (acc,))}
        orig_ok = ORIG.enabled(cfg)
        all_areas = MR.areas(cfg_dir, cfg)
        for p in paths:
            w = _where(cfg_dir, cfg, p, all_areas)
            if w is None:
                continue
            a, rel, rp = w
            base = m.db.execute("select md5, lsize, lmtime from base where account = ? and remote = ?",
                                (acc, rp)).fetchone()
            try:
                st = os.stat(p)
            except OSError:
                st = None
            original = a.kind in ("session", "folder") and SY.is_original(rel)
            if rp in conf:
                state = "conflict"
            elif st is None and os.path.normcase(os.path.abspath(p)) in freed:
                state = "cloud"
            elif st is None:
                state = "missing"
            elif base and base[1] == st.st_size and abs((base[2] or 0) - st.st_mtime) < 0.01:
                state = "both"
            else:
                state = "upload"
            place = ST.Place(acc, m.prov.account.provider if hasattr(m.prov, "account") else "", "Tu nube", rp,
                             same=state == "both", state="conflict" if state == "conflict" else "synced")
            fs = ST.FileStatus(state, ST.LABELS[state], PREFIX + rp, os.path.abspath(p),
                               int(st.st_size) if st else -1, [place] if state != "missing" else [], None, "cloud",
                               "En la nube", role="original" if original else "", category=SY.guess_category(p))
            fs.actions["upload"] = "Sube solo en la próxima vuelta" if state == "upload" else \
                "Ya está en la nube" if state in ("both", "cloud") else "Decide antes el conflicto"
            fs.actions["bring_local"] = None if state == "cloud" else "Ya está en este equipo"
            if state == "conflict":
                why = "Hay un conflicto: decide antes qué versión vale"
            elif state != "both":
                why = "No ocupa espacio en este equipo" if state in ("cloud", "missing") else \
                    "La nube no tiene esta versión todavía: sube en la próxima vuelta"
            elif p.lower().endswith(MR.DB_EXT):
                why = "Es una base de datos que se usa al trabajar: se queda en este equipo"
            elif original and not orig_ok:
                why = "Es un original y no aceptaste tenerlos solo en la nube"
            else:
                why = None
            fs.actions["free_local"] = why
            out[p] = fs
    finally:
        if own:
            m.close()
    return out


def _job(kind: str, files: list, done: list, size: int) -> str:
    jid = f"{PREFIX}{kind}-{int(time.time() * 1000)}-{len(_JOBS)}"
    counts = {"queued": 0, "running": 0, "done": len(done), "failed": len(files) - len(done), "conflict": 0,
              "blocked": 0, "cancelled": 0}
    _JOBS[jid] = {"id": jid, "kind": kind, "state": "done" if len(done) == len(files) else "done_with_problems",
                  "counts": counts, "files": len(files), "bytes": size, "bytes_done": size,
                  "errors": [{"file_id": None, "path": p, "state": "failed",
                              "error": "La nube ya no tiene lo mismo o no se pudo"} for p in files if p not in done]}
    return jid


def path_of(cfg_dir: str, cfg: dict, fid: str) -> str | None:
    """La ruta de este equipo de un id `mirror:<ruta en la nube>`."""
    from storage import mirror as MR
    rp = fid[len(PREFIX):] if is_mirror_id(fid) else ""
    for a in sorted(MR.areas(cfg_dir, cfg), key=lambda x: -len(x.remote)):
        if rp == a.remote or rp.startswith(a.remote + "/"):
            rest = rp[len(a.remote):].lstrip("/")
            return os.path.join(a.local, *rest.split("/")) if rest else a.local
    return None


def job(jid: str) -> dict | None:
    return _JOBS.get(jid)


def free(cfg_dir: str, cfg: dict, paths, trash=None, mirror=None) -> str | None:
    """«Liberar espacio»: lo que se puede de `paths`, comprobado otra vez, a la Papelera. Devuelve el id del trabajo."""
    from storage import originals as ORIG
    own = mirror is None
    m = mirror or open_mirror(cfg_dir, cfg)
    if m is None:
        return None
    try:
        ok = [p for p, fs in states(cfg_dir, cfg, paths, m).items() if fs.can("free_local")]
        if not ok:
            return None
        plan = m.free_plan(ok)
        if trash is None:
            from storage.providers.local import _default_trash as trash
        done = m.free(plan, trash, allow_originals=ORIG.enabled(cfg))
        return _job("free_local", ok, done, sum(x["size"] for x in plan if x["path"] in done))
    finally:
        if own:
            m.close()


def bring(cfg_dir: str, cfg: dict, paths, mirror=None) -> str | None:
    own = mirror is None
    m = mirror or open_mirror(cfg_dir, cfg)
    if m is None:
        return None
    try:
        ok = [p for p in paths if m.db.execute("select 1 from freed where account = ? and local = ?",
                                               (m.account, os.path.abspath(p))).fetchone()]
        if not ok:
            return None
        done = [p for p in ok if m.bring(os.path.abspath(p))]
        return _job("download", ok, done, sum(os.path.getsize(p) for p in done))
    finally:
        if own:
            m.close()


# ------------------------------------------------------------------ conflictos (la página de siempre)
def info(cfg_dir: str, fid: str, mirror=None):
    from storage import conflicts as CF
    from storage import sync as SY
    own = mirror is None
    m = mirror or open_mirror(cfg_dir)
    if m is None:
        return None
    try:
        rp = fid[len(PREFIX):]
        r = m.db.execute("select area, rel, side, at from conflict where account = ? and remote = ?",
                         (m.account, rp)).fetchone()
        if not r:
            return None
        from storage import mirror as MR
        a = next((x for x in MR.areas(cfg_dir, m.cfg) if x.key == r[0]), None)
        if a is None:
            return None
        lp = os.path.join(a.local, *r[1].split("/")) if r[1] else a.local

        def ver(where, path):
            try:
                st = os.stat(path)
                return CF.Version(where, path, int(st.st_size), st.st_mtime, SY.md5_of(path))
            except OSError:
                return CF.Version(where, path)
        side = r[2] or ""
        cloud = ver("cloud", side) if side and os.path.isfile(side) else CF.Version("cloud", rp)
        cloud.path = rp
        return CF.Conflict(fid, 0, "download", m.account, rp, lp, ver("local", lp), cloud, side)
    finally:
        if own:
            m.close()


def cloud_copy(cfg_dir: str, fid: str) -> str | None:
    """La versión de la nube ya está bajada al lado («(de la nube, …)»): esa."""
    c = info(cfg_dir, fid)
    return c.side if c and c.side and os.path.isfile(c.side) else None


def resolve(cfg_dir: str, fid: str, choice: str, mirror=None, trash=None) -> dict:
    """BOTH = se quedan las dos (la de la nube, al lado, con su nombre); LOCAL = gana la de aquí; CLOUD = la de la
    nube. La que pierde nunca se borra: queda en «Versiones anteriores» o en `anteriores`."""
    from storage import conflicts as CF
    from storage.providers import base as PB
    if choice not in CF.CHOICES:
        raise ValueError(f"Opción desconocida: {choice}")
    own = mirror is None
    m = mirror or open_mirror(cfg_dir)
    if m is None:
        raise PB.NotFound("El modo Nube no está encendido")
    try:
        c = info(cfg_dir, fid, m)
        if c is None:
            raise PB.NotFound("Ese archivo ya no tiene ningún conflicto")
        # la de aquí sube (la de la nube queda en «Versiones anteriores»); con las dos, la copia de al lado se queda
        m.resolve(c.remote_path, "theirs" if choice == CF.CLOUD else "mine")
        out = {"choice": choice, "kept": c.local_path, "previous": [],
               "both": [c.local_path, c.side] if choice == CF.BOTH else []}
        if choice != CF.BOTH and c.side and os.path.isfile(c.side):
            if trash is None:
                from storage.providers.local import _default_trash as trash
            trash([c.side])                      # ya no hace falta al lado: a la Papelera, no se borra
            out["previous"].append(c.side)
        return out
    finally:
        if own:
            m.close()

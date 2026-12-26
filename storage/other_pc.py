"""«Ya uso PhootFlow en otro equipo» (D-438/D-440; sin Qt).

Al conectar una nube en un equipo nuevo, `detect(proveedor)` mira si ya hay trabajo de PhootFlow: un cartel pequeño
`PhootFlow/phootflow.json` (versión, equipos que la usan y qué contiene, sin nombres de archivo: `publish`) o, en
nubes de versiones anteriores, la carpeta «PhootFlow» con algo dentro. Entonces se pregunta:

- «Seguir con este trabajo» (`join`): modo Nube con esa carpeta; el espejo trae lo que hay y, si este equipo también
  tenía algo distinto con el mismo nombre, se quedan los dos (conflicto). Nunca se pisa nada.
- «Empezar aparte» (`apart`): este equipo usa otra carpeta («PhootFlow · <equipo>») y no toca la que había.

Nada se mezcla ni se sobrescribe sin preguntar: sin respuesta, no se enciende nada.

Cuenta PhootFlow (apagada mientras no haya servidor): `hint_from_account(cuenta)` lee de la cuenta qué nube usa la
persona (proveedor y una pista de la cuenta), para proponerla al entrar en otro equipo. Nunca la clave de la nube ni
nombres de archivo. El campo que haría falta en el servidor está descrito en `SERVER_FIELD`.
"""
from __future__ import annotations

import json
import os
import platform
import tempfile
import time
from dataclasses import dataclass, field

from storage import mirror as MR

MANIFEST = "phootflow.json"
SERVER_FIELD = ("En el perfil de la cuenta (función `cuenta`, respuesta de /me): `cloud` = {provider: «gdrive» | "
                "«onedrive» | «dropbox», hint: correo de la cuenta de la nube con la parte de antes de la @ tapada "
                "(«d•••@gmail.com»), folder: nombre de la carpeta de PhootFlow}. Sin tokens ni ids de archivos. Lo "
                "escribe el escritorio al conectar la nube (con permiso de la persona) y lo lee el equipo nuevo.")


def machine_name() -> str:
    return platform.node() or "este equipo"


@dataclass
class Found:
    root: str
    machines: list = field(default_factory=list)
    content: dict = field(default_factory=dict)       # {carpeta de arriba: nº de cosas dentro}
    updated: float | None = None
    legacy: bool = False                              # sin cartel (versión anterior o copias de seguridad)

    def text(self) -> str:
        who = ", ".join(self.machines) if self.machines else "otro equipo"
        when = time.strftime(" del %d/%m/%Y", time.localtime(self.updated)) if self.updated else ""
        what = ", ".join(sorted(self.content)[:6]) + (" y más" if len(self.content) > 6 else "")
        return (f"En tu nube ya hay trabajo de PhootFlow{when}, de {who}" + (f": {what}" if what else "") + ".")


def put_manifest(provider, root: str = MR.ROOT, machine: str = "") -> dict:
    """Pone al día el cartel de la carpeta de PhootFlow en la nube (lo llama el espejo al acabar)."""
    m = read(provider, root) or {}
    machines = [x for x in m.get("machines") or [] if isinstance(x, dict)]
    me = machine or machine_name()
    machines = [x for x in machines if x.get("name") != me] + [{"name": me, "seen": time.time()}]
    content = {}
    try:
        for e in provider.list(root):
            if e.is_dir and not e.name.startswith("."):
                content[e.name] = len(provider.list(f"{root}/{e.name}"))
    except Exception:  # noqa: BLE001
        pass
    try:
        from version import __version__ as app
    except Exception:  # noqa: BLE001
        app = ""
    m = {"kind": "phootflow-cloud", "v": 1, "app": app, "machines": machines, "content": content,
         "updated": time.time()}
    fd, tmp = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False)
    try:
        provider.write_from(tmp, f"{root}/{MANIFEST}", overwrite=True)
    finally:
        os.remove(tmp)
    return m


def read(provider, root: str = MR.ROOT) -> dict | None:
    try:
        if provider.stat(f"{root}/{MANIFEST}") is None:
            return None
        import temporales
        d = temporales.carpeta("phootflow-cartel")
        try:
            p = os.path.join(d, MANIFEST)
            provider.read_to(f"{root}/{MANIFEST}", p)
            with open(p, encoding="utf-8") as f:
                m = json.load(f)
        finally:
            temporales.quitar(d)
        return m if isinstance(m, dict) and m.get("kind") == "phootflow-cloud" else None
    except Exception:  # noqa: BLE001
        return None


def detect(provider, root: str = MR.ROOT) -> Found | None:
    """¿Hay ya trabajo de PhootFlow en esta nube? None si no (o si solo está la carpeta vacía)."""
    m = read(provider, root)
    if m:
        return Found(root, [x.get("name") for x in m.get("machines") or [] if isinstance(x, dict)],
                     dict(m.get("content") or {}), m.get("updated"))
    try:
        if provider.stat(root) is None:
            return None
        items = [e for e in provider.list(root) if e.name != MANIFEST]
    except Exception:  # noqa: BLE001
        return None
    if not items:
        return None
    return Found(root, [], {e.name: 1 for e in items if e.is_dir}, None, legacy=True)


def join(cfg_dir: str, account: str, found: Found, cfg: dict | None = None) -> dict:
    """«Seguir con este trabajo»: modo Nube con la carpeta que ya había. El espejo hará el resto sin pisar nada."""
    from storage import cloud_mode as CM
    from storage import config as SC
    own = cfg is None
    cfg = SC.load(cfg_dir) if own else cfg
    _set_root(cfg, account, found.root)
    CM.enable(cfg_dir, account, cfg=cfg)
    cfg["cloud_mode"]["joined"] = {"root": found.root, "at": time.time(), "machines": list(found.machines)}
    if own:
        SC.save(cfg_dir, cfg)
    return cfg


def apart(cfg_dir: str, account: str, provider, cfg: dict | None = None, machine: str = "") -> str:
    """«Empezar aparte»: este equipo usa una carpeta propia en la misma nube. Devuelve su nombre."""
    from storage import cloud_mode as CM
    from storage import config as SC
    own = cfg is None
    cfg = SC.load(cfg_dir) if own else cfg
    base = f"{MR.ROOT} · {machine or machine_name()}"
    name, n = base, 2
    while provider.stat(name) is not None:
        name, n = f"{base} ({n})", n + 1
    _set_root(cfg, account, name)
    CM.enable(cfg_dir, account, cfg=cfg)
    cfg["cloud_mode"]["apart"] = {"root": name, "at": time.time()}
    if own:
        SC.save(cfg_dir, cfg)
    return name


def _set_root(cfg: dict, account: str, root: str) -> None:
    from storage import setup as SU
    SU.set_mode(cfg, "cloud", account)
    r = next(x for x in cfg["rules"] if x.get("id") == SU.GLOBAL_ID)
    r.setdefault("target", {})["root"] = "" if root == MR.ROOT else root


def asked(cfg: dict) -> bool:
    cm = cfg.get("cloud_mode") or {}
    return bool(cm.get("joined") or cm.get("apart"))


# ------------------------------------------------------------------ la cuenta PhootFlow (D-440)
def hint_from_account(account) -> dict | None:
    """Qué nube usa la persona según su cuenta PhootFlow (apagada mientras no haya servidor): {provider, hint,
    folder} o None. Solo lo que describe `SERVER_FIELD`; nunca tokens ni nombres de archivo."""
    try:
        prof = getattr(account, "profile", None)
        prof = prof() if callable(prof) else prof
        c = (prof or {}).get("cloud") if isinstance(prof, dict) else None
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(c, dict) or c.get("provider") not in ("gdrive", "onedrive", "dropbox"):
        return None
    return {"provider": c["provider"], "hint": str(c.get("hint") or "")[:80],
            "folder": str(c.get("folder") or MR.ROOT)[:80]}


def mask_email(email: str) -> str:
    """«david@gmail.com» → «d•••@gmail.com» (lo que podría guardar la cuenta como pista)."""
    if "@" not in (email or ""):
        return ""
    user, dom = email.split("@", 1)
    return (user[:1] + "•••@" + dom) if user else ""

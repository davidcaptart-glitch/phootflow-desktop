"""Modo Nube de verdad (D-437; sin Qt): elegirlo sube todo y trabaja con la copia de aquí, subiendo en segundo plano.

    est = estimate(cfg_dir, provider)      # qué se subiría (proyectos, sesiones, entregas, originales), GB, sitio
                                           # libre en la cuenta y tiempo aproximado, antes de encender nada
    enable(cfg_dir, account, originals=…)  # modo Nube; los originales solo con su texto aceptado (ORIGINALS_TEXT)
    start(cfg_dir) / stop()                # el espejo (`storage.mirror`) cada `EVERY` s, cediendo el paso a Events
    publish_machine / missing              # lo que este equipo tiene y el otro no (fuentes, perfiles, modelos)
    localize(ruta, cfg)                    # una ruta absoluta escrita en otro equipo → la de este

Nunca se mandan caras, claves ni permisos: el inventario de cada equipo solo lleva nombres de fuentes, perfiles de
cámara y de lente, modelos y carpetas de trabajo.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from dataclasses import dataclass, field

from storage import home as H
from storage import mirror as MR
from storage import sync as SY

EVERY = 600                        # cada cuánto mira el espejo (s); también tras volver la red
SPEED = 2_000_000                  # bytes/s para estimar el tiempo (una subida doméstica de unos 16 Mb/s)
ORIGINALS_TEXT = ("Tus originales (RAW y fotos de partida) también subirán a tu nube. Ocupan mucho y tardan. Aquí no "
                  "se mueven ni se tocan. Solo se podrá liberar el sitio de un original en este equipo cuando la "
                  "nube tenga una copia idéntica comprobada y tú aceptes la lista.")
ORIGINALS_VERSION = 1
MACHINES = "Equipos"               # PhootFlow/Equipos/<equipo>.json


# ------------------------------------------------------------------ antes de encenderlo
@dataclass
class Estimate:
    groups: dict = field(default_factory=dict)      # {proyectos|sesiones|entregas|originales: (archivos, bytes)}
    bytes: int = 0
    free: int | None = None
    seconds: int = 0

    @property
    def fits(self) -> bool | None:
        return None if self.free is None else self.bytes <= self.free

    def text(self) -> str:
        gb = self.bytes / 1e9
        t = self.seconds
        when = f"{t // 3600} h {t % 3600 // 60} min" if t >= 3600 else f"{max(1, t // 60)} min"
        free = "" if self.free is None else f" · tu nube tiene {self.free / 1e9:.1f} GB libres"
        warn = "" if self.fits is not False else " · no cabe: libera sitio en la nube o amplíala antes"
        return f"{gb:.1f} GB por subir, unas {when}{free}{warn}"


def _group(a: MR.Area, rel: str) -> str:
    if a.kind != "session":
        return "proyectos"
    low = rel.lower()
    if low.startswith("entrega/") or "/entrega/" in low or low.startswith("editadas/"):
        return "entregas"
    if SY.is_original(rel):
        return "originales"
    return "sesiones"


def estimate(cfg_dir: str, provider=None, originals: bool = True, cfg: dict | None = None) -> Estimate:
    """Lo que subiría el modo Nube (con originales si `originals`), sin tocar nada."""
    from storage import config as SC
    cfg = dict(cfg if cfg is not None else SC.load(cfg_dir))
    e = Estimate()
    for a in MR.areas(cfg_dir, cfg):
        if a.kind == "session":
            a.originals = originals
        m = MR.Mirror.__new__(MR.Mirror)                  # solo para leer el árbol de aquí, sin base de datos
        for rel, p in MR.Mirror._local_tree(m, a).items():
            g = _group(a, rel)
            n, b = e.groups.get(g, (0, 0))
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            e.groups[g] = (n + 1, b + size)
            e.bytes += size
    if provider is not None:
        try:
            q = provider.quota()
            e.free = q.free if q else None
        except Exception:  # noqa: BLE001
            e.free = None
    e.seconds = int(e.bytes / SPEED)
    return e


def originals_accepted(cfg: dict) -> bool:
    return (cfg.get("cloud_mode") or {}).get("originals_text") == ORIGINALS_VERSION


def enable(cfg_dir: str, account: str, originals: bool = False, cfg: dict | None = None) -> dict:
    """Modo Nube con `account`. `originals=True` solo tras enseñar ORIGINALS_TEXT y que la persona lo acepte."""
    from storage import config as SC
    from storage import originals as ORIG
    from storage import setup as SU
    own = cfg is None
    cfg = SC.load(cfg_dir) if own else cfg
    SU.set_mode(cfg, "cloud", account)
    cm = cfg.setdefault("cloud_mode", {})
    cm.update({"on": True, "account": account, "since": time.time()})
    if originals:
        cm["originals_text"] = ORIGINALS_VERSION
        SU.set_backup(cfg, "originals", True)
        try:
            ORIG.set_cloud(cfg, True, account)
        except Exception:  # noqa: BLE001 - con la regla de setup basta
            pass
    if own:
        SC.save(cfg_dir, cfg)
    return cfg


def is_on(cfg: dict) -> bool:
    from storage import setup as SU
    return SU.mode(cfg) == "cloud" and bool((cfg.get("cloud_mode") or {}).get("on"))


# ------------------------------------------------------------------ en segundo plano
class Loop:
    def __init__(self, cfg_dir: str, provider, account: str, every: float = EVERY):
        self.cfg_dir, self.provider, self.account, self.every = cfg_dir, provider, account, every
        self.stop_ev = threading.Event()
        self.last: MR.Result | None = None
        self.thread = threading.Thread(target=self._run, name="phootflow-cloud-mirror", daemon=True)

    def _run(self) -> None:
        while not self.stop_ev.is_set():
            if H.left(self.cfg_dir):                        # D-447: otra persona: nunca a la nube de otra
                break
            if not SY.held():                               # Events analiza o exporta: espera
                m = MR.Mirror(self.cfg_dir, self.provider, account=self.account)
                try:
                    self.last = m.sync()
                    if self.last.ok:
                        from storage import other_pc as OP
                        top = MR.root_of(m.cfg if m.cfg is not None else _load(self.cfg_dir))
                        publish_machine(self.cfg_dir, self.provider)
                        OP.put_manifest(self.provider, top)   # el cartel: versión, equipos, cuántas cosas
                        learn(self.cfg_dir, self.provider)
                except Exception:  # noqa: BLE001 - nunca tumba la ventana
                    pass
                finally:
                    m.close()
            self.stop_ev.wait(self.every)


_loop: Loop | None = None


def start(cfg_dir: str) -> Loop | None:
    """Si el modo Nube está encendido: aplica las bases de datos que bajaron y arranca el espejo. Nunca lanza."""
    global _loop
    try:
        from storage import config as SC
        from storage import providers as PR
        cfg = SC.load(cfg_dir)
        if not is_on(cfg) or _loop is not None:
            return None
        acc = next((a for a in cfg.get("accounts") or [] if a["id"] == cfg["cloud_mode"].get("account")), None)
        if not acc:
            return None
        extra = dict(acc.get("extra") or {}, cfg_dir=cfg_dir)
        prov = PR.make(dict(acc, extra=extra))
        _loop = Loop(cfg_dir, prov, acc["id"])
        _loop.thread.start()
        return _loop
    except Exception:  # noqa: BLE001
        return None


def stop() -> None:
    global _loop
    if _loop is not None:
        _loop.stop_ev.set()
        _loop = None


# ------------------------------------------------------------------ cada equipo: qué tiene (sin nada privado)
def inventory(cfg_dir: str, machine: str | None = None) -> dict:
    """Lo que este equipo tiene que otro podría no tener: nombres de fuentes, perfiles DCP y de lente, modelos de IA,
    y sus carpetas (relativas al usuario) para traducir rutas. Nunca caras, claves, permisos ni nombres de archivo de
    fotos."""
    import platform

    def names(d, exts):
        try:
            return sorted({n for n in os.listdir(d) if n.lower().endswith(exts)})
        except OSError:
            return []
    win = os.environ.get("WINDIR") or r"C:\Windows"
    fonts = names(os.path.join(win, "Fonts"), (".ttf", ".otf", ".ttc"))
    fonts += names(os.path.join(os.environ.get("LOCALAPPDATA") or "", "Microsoft", "Windows", "Fonts"),
                   (".ttf", ".otf", ".ttc"))
    from storage import config as SC
    from storage import setup as SU
    cfg = SC.load(cfg_dir)
    profiles = []
    try:
        import dcp
        for d in dcp.profile_dirs():
            profiles += [n for _r, _ds, fs in os.walk(d) for n in fs if n.lower().endswith(".dcp")]
    except Exception:  # noqa: BLE001
        pass
    return {"machine": machine or platform.node() or "este equipo", "updated": time.time(),
            "fonts": sorted(set(fonts)), "camera_profiles": sorted(set(profiles)),
            "models": names(H.models(), (".onnx", ".npz", ".bin", ".pth")),
            "work_folder": os.path.abspath(SU.work_folder(cfg)), "cfg_dir": os.path.abspath(cfg_dir),
            "sessions": {k: os.path.abspath(v) for k, v in MR.sessions(cfg).items()},
            "folders": {k: os.path.abspath(v) for k, v in MR.folders(cfg).items()}}


def _load(cfg_dir: str) -> dict:
    from storage import config as SC
    return SC.load(cfg_dir)


def learn(cfg_dir: str, provider, machine: str | None = None) -> int:
    """Guarda aquí los inventarios de los otros equipos (para encontrar sus rutas al abrir, `storage.paths`)."""
    from storage import paths as SP
    me = machine or platform_name()
    others = [x for x in machines(provider, root=MR.root_of(_load(cfg_dir))) if x.get("machine") != me]
    SP.remember(cfg_dir, others)
    return len(others)


def platform_name() -> str:
    import platform
    return platform.node() or "este equipo"


def publish_machine(cfg_dir: str, provider, machine: str | None = None) -> None:
    inv = inventory(cfg_dir, machine)
    top = MR.root_of(_load(cfg_dir))
    fd, tmp = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False)
    try:
        rp = f"{top}/{MACHINES}/{inv['machine']}.json"
        provider.write_from(tmp, rp, overwrite=True)
    finally:
        os.remove(tmp)


def machines(provider, tmp_dir: str | None = None, root: str = MR.ROOT) -> list[dict]:
    import temporales
    out = []
    d = tmp_dir or temporales.carpeta("phootflow-equipos")
    try:
        for e in provider.list(f"{root}/{MACHINES}") if provider.stat(f"{root}/{MACHINES}") else []:
            if e.is_dir or not e.name.endswith(".json"):
                continue
            p = os.path.join(d, e.name)
            provider.read_to(f"{root}/{MACHINES}/{e.name}", p)
            with open(p, encoding="utf-8") as f:
                out.append(json.load(f))
    except Exception:  # noqa: BLE001
        pass
    finally:
        if not tmp_dir:
            temporales.quitar(d)
    return out


def missing(here: dict, others: list[dict]) -> dict:
    """{fonts, camera_profiles, models: [(nombre, equipo que lo tiene)]} de lo que otro equipo tiene y este no."""
    out = {"fonts": [], "camera_profiles": [], "models": []}
    for o in others:
        if o.get("machine") == here.get("machine"):
            continue
        for k in out:
            have = set(here.get(k) or ())
            out[k] += [(n, o.get("machine")) for n in o.get(k) or () if n not in have]
    return out


def missing_text(m: dict) -> list[str]:
    words = {"fonts": "Fuentes que usa el otro equipo y aquí no están",
             "camera_profiles": "Perfiles de cámara que aquí no están (los instala el Adobe DNG Converter)",
             "models": "Modelos de IA que aquí no están (se descargan en Ajustes › IA y modelos)"}
    return [f"{words[k]}: " + ", ".join(sorted({n for n, _m in v})[:12]) + (" y más" if len(v) > 12 else "")
            for k, v in m.items() if v]


# ------------------------------------------------------------------ rutas absolutas de otro equipo
def localize(path: str, cfg: dict, others: list[dict], cfg_dir: str | None = None) -> str:
    """Una ruta escrita en otro equipo (sesión, carpeta de trabajo o de datos) → la de este. Si no se reconoce, tal
    cual. Para lo que los documentos guardan con ruta absoluta (inventario en docs/hoja_de_ruta/plan_almacenamiento_S4.md)."""
    from storage import setup as SU
    if not path:
        return path
    norm = os.path.normcase(os.path.normpath(path))
    here_s, here_f = MR.sessions(cfg), MR.folders(cfg)
    pairs = []
    for o in others:
        for name, theirs in (o.get("sessions") or {}).items():
            if name in here_s:
                pairs.append((theirs, here_s[name]))
        for name, theirs in (o.get("folders") or {}).items():
            if name in here_f:
                pairs.append((theirs, here_f[name]))
        if o.get("work_folder"):
            pairs.append((o["work_folder"], SU.work_folder(cfg)))
        if o.get("cfg_dir") and cfg_dir:
            pairs.append((o["cfg_dir"], cfg_dir))
    pairs.sort(key=lambda x: -len(x[0]))
    for theirs, mine in pairs:
        t = os.path.normcase(os.path.normpath(theirs))
        if norm == t or norm.startswith(t + os.sep):
            rest = os.path.normpath(path)[len(t):].lstrip("\\/")
            return os.path.join(mine, rest) if rest else os.path.normpath(mine)
    return path

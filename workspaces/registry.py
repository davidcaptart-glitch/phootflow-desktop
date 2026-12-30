"""Registro de Specialized Workspaces (sin Qt).

Un workspace (TATTOO STUDIO y los que vengan) no es un entorno con motor propio: es una capa de flujo de trabajo
sobre los entornos que ya hay. Aquí solo se describe: nombre, icono, derecho que lo abre, entornos que necesita,
su producto del catálogo y dónde está su vista. La vista se importa al abrirlo por primera vez, así que registrar
un workspace no carga Qt ni sus módulos.

La autorización sale siempre de `entitlements` (el token firmado de la licencia), nunca del producto contratado:
`access()` pide el derecho del workspace **y** los de sus entornos. El `Shell` la consulta en su única puerta de
entrada (`Shell.switch`), por donde pasan el menú «Espacios», Ctrl+K y los archivos abiertos con doble clic.
Los motores compartidos (Graphics, Vector…) no se condicionan nunca desde aquí.

Estados (docs/hoja_de_ruta/workspaces_registro.md §2):
- **registrado**: está aquí (`catalog()`), con su `status`: planned, development, beta o active;
- **funcional**: se puede abrir (no `planned` y con vista). `all_workspaces()` devuelve solo estos: el menú
  «Espacios» y Ctrl+K no enseñan lo que no existe;
- **disponible**: funcional y su derecho está en el catálogo comercial (`derechos.GRANTS`).
Un workspace `planned` lleva su derecho reservado (`workspace.<id>.access`) sin que exista en el catálogo: darlo de
alta comercialmente es una decisión aparte (docs/modelo_comercial.md). `proposed_products` es solo una propuesta y
`access()` no la usa nunca. `describe()`/`snapshot()` dan todo en JSON para el WORKSPACE CONTEXT ENGINE.
"""
from __future__ import annotations

import importlib
import importlib.util
import re
from dataclasses import dataclass, field

import derechos as D
from workspaces import engines as EN

STATUSES = ("planned", "development", "beta", "active")
PLANNED, DEVELOPMENT, BETA, ACTIVE = STATUSES
STATUS_LABEL = {PLANNED: "planificado", DEVELOPMENT: "en desarrollo", BETA: "en beta", ACTIVE: "activo"}

CATEGORIES = {
    "body_art": "Tatuaje",
    "design_production": "Diseño y producción",
    "brand": "Marca e identidad",
    "illustration": "Ilustración",
    "photography": "Fotografía",
    "fashion_product": "Moda y diseño de producto",
    "automotive": "Automoción: diseño y fotografía",
    "spatial": "Interiorismo y espacios",
    "jewelry": "Joyería y diseño de producto",
}

# tipos de un ajuste del esquema de configuración de un workspace
CONFIG_TYPES = {"str": str, "int": int, "float": (int, float), "bool": bool, "choice": str}

_ID = re.compile(r"^[a-z][a-z0-9]*([_-][a-z0-9]+)*$")


@dataclass(frozen=True)
class Workspace:
    id: str                     # «tattoo»: también es el sufijo del entorno en el Shell («ws:tattoo»)
    name: str                   # «TATTOO STUDIO»
    icon: str                   # nombre de icons.icon
    tip: str                    # una frase para el menú y la ayuda
    grant: str                  # derecho que lo abre (derechos.WS_TATTOO_ACCESS)
    product: str                # su fila del catálogo («WS-TATTOO»): solo para decir dónde se contrata
    requires: tuple = ()        # entornos que usa («graphics», «vector»): hacen falta para entrar
    view: str = ""              # «módulo:Clase» de la vista Qt; se crea con (cfg_dir, host)
    keywords: str = ""          # para Ctrl+K
    file_ext: str = ""          # extensión de sus documentos (abrir con doble clic)
    extra: dict = field(default_factory=dict, compare=False, hash=False)
    # ---- catálogo de workspaces (todo opcional: los registros anteriores siguen valiendo)
    description: str = ""       # qué es, en una o dos frases
    category: str = ""          # clave de CATEGORIES
    status: str = DEVELOPMENT   # planned | development | beta | active
    optional_envs: tuple = ()   # entornos que aprovecha si la licencia los tiene (no se exigen)
    engines: tuple = ()         # ids de workspaces.engines.ENGINES de los que depende
    uses_workspaces: tuple = () # otros workspaces con los que se integra (no se exigen)
    features: tuple = ()        # derechos de sus funciones, «workspace.<id>.<función>» (reservados hasta existir)
    proposed_products: tuple = ()  # PROPUESTA de productos compatibles, sin auditar: no autoriza nada
    workflows: tuple = ()       # ((id, nombre, estado), …)
    integrations: tuple = ()    # ((con qué, qué hace, estado), …)
    spec: str = ""              # documento de diseño (docs/…)
    config_schema: dict = field(default_factory=dict, compare=False, hash=False)
    # {clave: {"type": str|int|float|bool|choice, "label", "default", "choices"}}
    default_profile: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def env(self) -> str:
        return "ws:" + self.id

    @property
    def code(self) -> str:
        """Código interno estable: el de su fila del catálogo comercial («WS-REAL-ESTATE»)."""
        return self.product

    @property
    def functional(self) -> bool:
        """Se puede abrir: no está planificado y el módulo de su vista existe."""
        if self.status == PLANNED or not self.view:
            return False
        try:
            return importlib.util.find_spec(self.view.partition(":")[0]) is not None
        except (ImportError, ValueError):
            return False

    def view_class(self):
        mod, _, cls = self.view.partition(":")
        return getattr(importlib.import_module(mod), cls)


_REGISTRY: dict[str, Workspace] = {}
# módulos que registran workspaces al importarse. `workspaces.catalog` (los planificados) va primero: el paquete
# de un workspace con código sustituye después su entrada planificada (mismo id y código)
_BUILTIN = ("workspaces.catalog", "tattoo.workspace", "dtf.workspace", "celebration.workspace", "nightlife.workspace", "product.workspace",
            "sports.workspace", "signage.workspace", "brand_studio.workspace", "print3d.workspace",
            "engraving.workspace", "jewelry.workspace", "realestate.workspace", "portrait.workspace", "live.workspace",
            "illustration.workspace", "food.workspace")
_loaded = False


def _cat() -> dict:
    """El catálogo comercial vigente (`derechos.catalog` si existe; si no, el v1)."""
    return getattr(D, "catalog", D.catalog_v1)()


def _grants() -> set:
    return {g for g, _, _ in D.GRANTS}


def reserved(ws: Workspace) -> bool:
    """En desarrollo y aún sin alta comercial: su derecho es solo un nombre reservado, no está en el catálogo. Se ve en
    «Espacios» y entra solo quien tiene los siete entornos (COMPLETE, donde se ha dicho que irá incluido)."""
    return ws.status == DEVELOPMENT and ws.grant == f"workspace.{ws.id}.access" and ws.grant not in _grants()


def _check(ws: Workspace) -> None:
    w = ws.id
    if not w or not _ID.match(w):
        raise ValueError(f"id de workspace no válido: {w!r}")
    if ws.status not in STATUSES:
        raise ValueError(f"{w}: estado desconocido {ws.status!r}")
    if ws.status == PLANNED:
        if ws.view:
            raise ValueError(f"{w}: un workspace planificado no tiene vista")
        if ws.grant != f"workspace.{w}.access":
            raise ValueError(f"{w}: el derecho reservado debe ser 'workspace.{w}.access'")
    elif ws.grant not in _grants() and not reserved(ws):
        raise ValueError(f"{w}: el derecho {ws.grant!r} no está en el catálogo (derechos.GRANTS)")
    if not ws.product:
        raise ValueError(f"{w}: falta el código interno (product)")
    bad = [e for e in (*ws.requires, *ws.optional_envs) if e not in D.ENVIRONMENTS]
    if bad:
        raise ValueError(f"{w}: entornos desconocidos {bad}")
    if ws.category and ws.category not in CATEGORIES:
        raise ValueError(f"{w}: categoría desconocida {ws.category!r}")
    bad = [e for e in ws.engines if e not in EN.ENGINES]
    if bad:
        raise ValueError(f"{w}: motores desconocidos {bad}")
    bad = [f for f in ws.features if not f.startswith(f"workspace.{w}.")]
    if bad:
        raise ValueError(f"{w}: derechos de función fuera de su espacio {bad}")
    for kind, rows in (("flujo", ws.workflows), ("integración", ws.integrations)):
        for r in rows:
            if len(r) != 3 or r[2] not in STATUSES:
                raise ValueError(f"{w}: {kind} mal declarado {r!r}")
            if ws.status == PLANNED and r[2] != PLANNED:
                raise ValueError(f"{w}: un workspace planificado no puede tener {kind}s hechos ({r[0]})")
    errs = profile_errors(ws, ws.default_profile)
    if errs:
        raise ValueError(f"{w}: perfil por defecto no válido: {'; '.join(errs)}")


def register(ws: Workspace) -> Workspace:
    """Da de alta `ws`. Un id, código o derecho repetido es un error, salvo dos casos: volver a registrar lo mismo
    (no hace nada) y que el código real de un workspace sustituya su entrada planificada (mismo id y código; los
    datos del catálogo que el paquete no declare se conservan)."""
    _check(ws)
    old = _REGISTRY.get(ws.id)
    if old is not None and old != ws:
        if not (old.status == PLANNED and ws.status != PLANNED and old.product == ws.product):
            raise ValueError(f"{ws.id}: ya hay un workspace registrado con ese id")
        ws = _inherit(ws, old)
    for o in _REGISTRY.values():
        if o.id != ws.id and (o.product == ws.product or o.grant == ws.grant):
            raise ValueError(f"{ws.id}: el código {ws.product!r} o el derecho {ws.grant!r} ya son de {o.id}")
    _REGISTRY[ws.id] = ws
    return ws


def unregister(wid: str) -> None:
    """Quita un espacio con interruptor al apagarlo (`cinematics_shell`)."""
    _REGISTRY.pop(wid, None)


_CATALOG_FIELDS = ("description", "category", "optional_envs", "engines", "uses_workspaces", "features",
                   "proposed_products", "workflows", "integrations", "spec", "config_schema", "default_profile")


def _inherit(new: Workspace, planned: Workspace) -> Workspace:
    """El paquete que trae el código manda; lo que deja vacío lo toma de su entrada planificada."""
    import dataclasses
    kw = {f: getattr(planned, f) for f in _CATALOG_FIELDS if not getattr(new, f) and getattr(planned, f)}
    return dataclasses.replace(new, **kw) if kw else new


_LOAD_ERRORS: dict[str, str] = {}


def load_builtin() -> None:
    """Importa los módulos que registran workspaces. Uno roto no tumba a los demás (ni al Shell): queda en
    `load_errors()`, que las pruebas exigen vacío."""
    global _loaded
    if not _loaded:
        _loaded = True
        for m in _BUILTIN:
            try:
                importlib.import_module(m)
            except Exception as e:  # noqa: BLE001
                _LOAD_ERRORS[m] = f"{type(e).__name__}: {e}"


def load_errors() -> dict[str, str]:
    load_builtin()
    return dict(_LOAD_ERRORS)


def get(wid: str) -> Workspace | None:
    load_builtin()
    if wid.startswith("ws:"):
        wid = wid[3:]
    return _REGISTRY.get(wid)


def all_workspaces() -> list[Workspace]:
    """Los que se pueden abrir (funcionales). Los planificados están en `catalog()`."""
    load_builtin()
    return sorted((w for w in _REGISTRY.values() if w.functional), key=lambda w: w.name)


def catalog(status: str | None = None) -> list[Workspace]:
    """Todos los registrados, también los planificados (o solo los de `status`)."""
    load_builtin()
    return sorted((w for w in _REGISTRY.values() if status is None or w.status == status), key=lambda w: w.name)


# ------------------------------------------------------------------ configuración
def profile_errors(ws: Workspace, profile: dict) -> list[str]:
    """Qué no cumple `profile` del esquema de `ws` (claves desconocidas, tipos, opciones)."""
    errs = []
    for k, v in (profile or {}).items():
        spec = ws.config_schema.get(k)
        if spec is None:
            errs.append(f"clave desconocida {k!r}")
            continue
        t = spec.get("type")
        if t not in CONFIG_TYPES:
            errs.append(f"{k}: tipo desconocido {t!r}")
        elif not isinstance(v, CONFIG_TYPES[t]) or (t in ("int", "float") and isinstance(v, bool)):
            errs.append(f"{k}: se esperaba {t}")
        elif t == "choice" and v not in spec.get("choices", ()):
            errs.append(f"{k}: {v!r} no es una de las opciones")
    for k, spec in ws.config_schema.items():
        if "default" not in spec:
            errs.append(f"{k}: el esquema no tiene valor por defecto")
    return errs


def profile(ws: Workspace, overrides: dict | None = None) -> dict:
    """Perfil de trabajo: valores por defecto del esquema, el perfil por defecto del workspace y `overrides`."""
    out = {k: s["default"] for k, s in ws.config_schema.items()}
    out.update(ws.default_profile)
    out.update(overrides or {})
    return out


# ------------------------------------------------------------------ descubrimiento (WORKSPACE CONTEXT ENGINE)
def state(ws: Workspace, ent=None, catalogo: dict | None = None) -> dict:
    """registrado / funcional / disponible / vendible y, si se da `ent`, si esta licencia puede entrar."""
    cat = catalogo or _cat()
    info = cat["productos"].get(ws.product)
    available = ws.functional and ws.grant in _grants() and info is not None
    out = {"registered": True, "status": ws.status, "status_label": STATUS_LABEL[ws.status],
           "functional": ws.functional, "available": available,
           "sellable": bool(available and info.get("vendible"))}
    if ent is not None:
        out["entitled"] = access(ws, ent, cat).ok
    return out


def describe(ws: Workspace, ent=None, catalogo: dict | None = None) -> dict:
    """Todo lo que se sabe de `ws`, en datos JSON (sin Qt, sin importar su vista)."""
    cat = catalogo or _cat()
    try:
        offer = D.workspace_offer(cat, ws.product)
    except KeyError:
        offer = {}
    engines = []
    for e in ws.engines:
        eng = EN.ENGINES[e]
        engines.append({"id": e, "name": eng.name, "state": eng.state, "modules": list(eng.modules)})
    grants = _grants()
    return {
        "id": ws.id, "code": ws.code, "env": ws.env, "name": ws.name, "description": ws.description or ws.tip,
        "tip": ws.tip, "icon": ws.icon, "category": ws.category, "category_label": CATEGORIES.get(ws.category, ""),
        "requires": list(ws.requires), "optional_envs": list(ws.optional_envs), "engines": engines,
        "uses_workspaces": list(ws.uses_workspaces),
        "grant": {"code": ws.grant, "in_catalog": ws.grant in grants},
        "features": [{"code": f, "in_catalog": f in grants} for f in ws.features],
        "offer": offer, "proposed_products": list(ws.proposed_products),
        "workflows": [{"id": i, "name": n, "status": s} for i, n, s in ws.workflows],
        "integrations": [{"with": i, "what": n, "status": s} for i, n, s in ws.integrations],
        "config_schema": ws.config_schema, "default_profile": profile(ws),
        "file_ext": ws.file_ext, "keywords": ws.keywords, "spec": ws.spec,
        "state": state(ws, ent, cat),
    }


def snapshot(ent=None, catalogo: dict | None = None) -> list[dict]:
    """El catálogo entero con sus estados: lo que consulta el WORKSPACE CONTEXT ENGINE."""
    cat = catalogo or _cat()
    return [describe(w, ent, cat) for w in catalog()]


@dataclass
class Access:
    ok: bool
    missing: list            # derechos que faltan
    message: str             # por qué no (vacío si se puede)
    offer: dict              # {código de producto: "opcional" | "incluido"}


def _names(cat: dict, codes) -> str:
    names = [cat["productos"][c]["nombre"] for c in codes if c in cat["productos"]]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " o " + names[-1]


def access(ws: Workspace, ent, catalogo: dict | None = None, ahora: float | None = None) -> Access:
    """¿Se puede entrar en `ws` con los derechos `ent` (entitlements.Entitlements)? Y si no, por qué."""
    cat = catalogo or _cat()
    if not ws.functional:
        return Access(False, [], f"{ws.name} todavía no existe: está {STATUS_LABEL[ws.status]}.", {})
    if reserved(ws):
        missing = [g for g in D.ENV_GRANTS if not ent.allowed(g, ahora)]
        if missing:
            return Access(False, missing, f"{ws.name} está en desarrollo y todavía no se puede contratar.", {})
        return Access(True, [], "", {})
    need = [ws.grant] + [D.env_grant(e) for e in ws.requires]
    missing = [g for g in need if not ent.allowed(g, ahora)]
    try:
        offer = D.workspace_offer(cat, ws.product)
    except KeyError:
        offer = {}
    if not missing:
        return Access(True, [], "", offer)
    opcional = [p for p, m in offer.items() if m == "opcional"]
    incluido = [p for p, m in offer.items() if m == "incluido"]
    if ws.grant in missing:
        parts = []
        if opcional:
            parts.append(f"se contrata como complemento de {_names(cat, opcional)}")
        if incluido:
            parts.append(f"viene incluido en {_names(cat, incluido)}")
        msg = f"{ws.name} no está en tu licencia" + (": " + " y ".join(parts) if parts else "") + "."
        info = cat["productos"].get(ws.product)
        if info is not None and not info.get("vendible", True):
            msg += " Todavía no está a la venta."
    else:
        envs = [e.upper() for e in ws.requires if D.env_grant(e) in missing]
        msg = f"{ws.name} trabaja con {' y '.join(e.upper() for e in ws.requires)}, y tu licencia no incluye " \
              f"{' ni '.join(envs)}."
    return Access(False, missing, msg, offer)

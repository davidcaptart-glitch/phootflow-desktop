"""Registro de Specialized Workspaces (sin Qt).

Un workspace (TATTOO STUDIO y los que vengan) no es un entorno con motor propio: es una capa de flujo de trabajo
sobre los entornos que ya hay. Aquí solo se describe: nombre, icono, derecho que lo abre, entornos que necesita,
su producto del catálogo y dónde está su vista. La vista se importa al abrirlo por primera vez, así que registrar
un workspace no carga Qt ni sus módulos.

La autorización sale siempre de `entitlements` (el token firmado de la licencia), nunca del producto contratado:
`access()` pide el derecho del workspace **y** los de sus entornos. El `Shell` la consulta en su única puerta de
entrada (`Shell.switch`), por donde pasan el menú «Espacios», Ctrl+K y los archivos abiertos con doble clic.
Los motores compartidos (Graphics, Vector…) no se condicionan nunca desde aquí.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import derechos as D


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

    @property
    def env(self) -> str:
        return "ws:" + self.id

    def view_class(self):
        mod, _, cls = self.view.partition(":")
        return getattr(importlib.import_module(mod), cls)


_REGISTRY: dict[str, Workspace] = {}
_BUILTIN = ("tattoo.workspace",)   # módulos que registran un workspace al importarse
_loaded = False


def register(ws: Workspace) -> Workspace:
    if not ws.id or not ws.id.replace("_", "").isalnum() or ws.id != ws.id.lower():
        raise ValueError(f"id de workspace no válido: {ws.id!r}")
    if ws.grant not in {g for g, _, _ in D.GRANTS}:
        raise ValueError(f"{ws.id}: el derecho {ws.grant!r} no está en el catálogo (derechos.GRANTS)")
    bad = [e for e in ws.requires if e not in D.ENVIRONMENTS]
    if bad:
        raise ValueError(f"{ws.id}: entornos desconocidos {bad}")
    _REGISTRY[ws.id] = ws
    return ws


def load_builtin() -> None:
    global _loaded
    if not _loaded:
        for m in _BUILTIN:
            importlib.import_module(m)
        _loaded = True


def get(wid: str) -> Workspace | None:
    load_builtin()
    if wid.startswith("ws:"):
        wid = wid[3:]
    return _REGISTRY.get(wid)


def all_workspaces() -> list[Workspace]:
    load_builtin()
    return sorted(_REGISTRY.values(), key=lambda w: w.name)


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
    cat = catalogo or D.catalog_v1()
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

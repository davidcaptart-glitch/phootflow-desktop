"""Derechos de este equipo: lo único que consultan las pantallas para decidir qué se puede usar (sin Qt).

Salen del token firmado de la licencia (license.py). Cada derecho trae su vencimiento, así que caduca solo aunque
no haya conexión. Nunca se decide por el producto contratado («si es COMPLETE…»): se pregunta por el entorno, el
workspace o la función (`environment.graphics.access`, `workspace.tattoo.access`, `ai.vectorization`).

Qué no se condiciona nunca (docs/modelo_comercial.md §3.4): abrir o importar archivos externos, los motores
compartidos (Graphics revela RAW con el motor de Events), leer lo que otro entorno dejó en disco, ni lo exportado.

Un token v1 (anterior al catálogo, o servidor sin migrar) da acceso completo, como siempre: lo sustituye el v2 en
la siguiente comprobación con conexión, que es al arrancar.
"""
from __future__ import annotations

import time

import derechos as D

# Todo lo que se puede conceder hoy: lo que vale un token v1.
_LEGACY = {code: None for code, _, _ in D.GRANTS}


class Entitlements:
    def __init__(self, grants: dict | None, productos: dict | None = None):
        self.legacy = grants is None
        self.grants = dict(_LEGACY if grants is None else grants)
        self.productos = dict(productos or {})

    def allowed(self, code: str, ahora: float | None = None) -> bool:
        if code not in self.grants:
            return False
        vence = self.grants[code]
        return vence is None or (time.time() if ahora is None else ahora) <= float(vence)

    def environments(self, ahora: float | None = None) -> list[str]:
        """Entornos que se pueden abrir, en el orden de siempre (events, studio, …)."""
        return [e for e in D.ENVIRONMENTS if self.allowed(D.env_grant(e), ahora)]

    def can_enter(self, env: str, ahora: float | None = None) -> bool:
        return env in D.FREE_ENVIRONMENTS or self.allowed(D.env_grant(env), ahora)


def from_estado(st) -> Entitlements:
    """De un `license.Estado` válido. Sin licencia válida no hay nada."""
    if not getattr(st, "ok", False):
        return Entitlements({})
    return Entitlements(st.derechos, st.productos)


def current() -> Entitlements:
    import license
    return from_estado(license.evaluate())


def offered_by(code: str, catalogo: dict | None = None) -> list[str]:
    """Nombres de los productos que se venden y dan `code` (para «Incluido en …» al no tenerlo)."""
    cat = catalogo or D.catalog_v1()
    out = []
    for info in sorted(cat["productos"].values(), key=lambda p: p["orden"]):
        if not info["vendible"]:
            continue
        if code in D.current_composition(cat, info["codigo"])["derechos"]:
            out.append(info["nombre"])
    return out

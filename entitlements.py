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
    def __init__(self, grants: dict | None, productos: dict | None = None, uso: dict | None = None):
        self.legacy = grants is None
        self.grants = dict(_LEGACY if grants is None else grants)
        self.productos = dict(productos or {})
        # Versión gratuita (D-274, `derechos.uso`): solo un `uso` de versión conocida cuenta; sin él, como siempre.
        self.uso = uso if isinstance(uso, dict) and uso.get("v") == D.USO_VERSION else None
        # Un solo entorno gratuito o solo lo pagado (D-484): solo si el servidor lo manda (`uso["estado"]`). Sin eso,
        # todo como siempre.
        self.rule = self.uso is not None and isinstance(self.uso.get("estado"), dict)

    def allowed(self, code: str, ahora: float | None = None) -> bool:
        if code not in self.grants:
            return False
        vence = self.grants[code]
        return vence is None or (time.time() if ahora is None else ahora) <= float(vence)

    def environments(self, ahora: float | None = None) -> list[str]:
        """Entornos que se pueden abrir, en el orden de siempre (events, studio, …)."""
        return [e for e in D.ENVIRONMENTS if self.allowed(D.env_grant(e), ahora)]

    def can_enter(self, env: str, ahora: float | None = None) -> bool:
        if self.rule:
            return self.state(env, ahora) != "cerrado"
        return (env in D.FREE_ENVIRONMENTS or self.allowed(D.env_grant(env), ahora)
                or self.mode(env, ahora) == "gratuita")

    # ---- versión gratuita: el único sitio que decide (los módulos preguntan a `free_export`)
    def mode(self, env: str, ahora: float | None = None) -> str:
        """«completo» (como hoy) o «gratuita» (se abre y exporta con límites). Sin `uso` en el token, siempre
        «completo».

        FORMS, SCULPT y RENDER (D-281): se abren siempre y, con un token con `uso`, van en gratuita salvo que la
        licencia traiga su derecho `environment.<forms|sculpt|render>.access` (propuesto para la composición de
        founder y de 3D Design; aún no está en el catálogo ni en el servidor). Por eso hoy no cambia nada en las
        licencias sin `uso` (las de David y los founders), y una con `uso` los tiene en gratuita."""
        if self.uso is None or self.allowed(D.env_grant(env), ahora):
            return "completo"
        if self.rule:
            return self.state(env, ahora)
        if env in D.FREE_ENVIRONMENTS:
            return "gratuita"
        if env not in D.ENVIRONMENTS:
            return "completo"
        return "gratuita" if (self.uso.get("entornos") or {}).get(env) == "gratuita" else "completo"

    def state(self, env: str, ahora: float | None = None) -> str:
        """«completo», «gratuita» o «cerrado» (D-484). Sin la regla nueva en el token nunca es «cerrado»: es `mode`."""
        if self.uso is None or self.allowed(D.env_grant(env), ahora):
            return "completo"
        if not self.rule:
            return self.mode(env, ahora)
        st = self.uso["estado"].get(env, "cerrado")
        return st if st in D.ESTADOS_MODULO else "cerrado"

    def free_info(self) -> dict | None:
        """Solo para enseñarlo: el entorno gratuito, lo que se tiene y los turnos (turnos.status del servidor).
        None sin la regla nueva."""
        if not self.rule:
            return None
        return {"gratuito": self.uso.get("gratuito"), "tiene": list(self.uso.get("tiene") or []),
                "turnos": self.uso.get("turnos")}

    def limits(self, env: str, ahora: float | None = None) -> dict | None:
        """Los límites de la versión gratuita para `env`, o None si va completo. Un módulo cerrado, siempre con
        límites (si algo lo usa por dentro, D-478, nunca sale completo)."""
        if self.mode(env, ahora) not in ("gratuita", "cerrado"):
            return None
        out = dict(D.LIMITES_GRATUITA)
        out.update({k: v for k, v in (self.uso.get("limites") or {}).items() if k in out})
        return out


def from_estado(st) -> Entitlements:
    """De un `license.Estado` válido. Sin licencia válida no hay nada."""
    if not getattr(st, "ok", False):
        return Entitlements({})
    return Entitlements(st.derechos, st.productos, getattr(st, "uso", None))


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

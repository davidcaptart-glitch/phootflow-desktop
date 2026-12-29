"""Catálogo comercial y resolución de derechos efectivos de PhootFlow (sin Qt, sin red).

Es la referencia del modelo comercial (docs/modelo_comercial.md):
- Productos principales (PF-PHO, PF-DES, PF-FSH, PF-CRV, PF-ALL) y Specialized Workspaces (WS-TATTOO,
  WS-CELEBRATION, WS-DTF, WS-NIGHTLIFE, WS-ENGRAVING…) son filas
  del mismo catálogo. Cada uno concede una **composición versionada** de derechos (FeatureGrants).
- Una licencia (tabla `licencias`) acumula varias **contrataciones**; cada una fija la composición con la que se
  vendió, así que cambiar un producto no cambia lo que tienen los clientes hasta que se les pase a la versión nueva.
- `resolve()` calcula los derechos efectivos. La Edge Function lleva la misma lógica en TypeScript
  (servidor_licencias/functions/licencias/derechos.ts); las pruebas comprueban que las dos dan lo mismo.
- La migración 003_catalogo.sql siembra `CATALOGO_V1`; las pruebas comprueban que coinciden.

Las pantallas no deciden con el producto contratado: preguntan por `environment.*`, `workspace.*` o funciones
(ver entitlements.py). Los productos (`product.*`) van en el token solo como información.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ derechos (FeatureGrants)
ENVIRONMENTS = ("events", "studio", "edits", "graphics", "vector", "fashion", "flow")
# Módulos que tiene todo el mundo con cualquier licencia (los 3D: D-193). Sin derecho propio: no están en el catálogo ni en
# el servidor, así que ninguna licencia los quita.
FREE_ENVIRONMENTS = ("render", "forms", "sculpt")
APP_ENVIRONMENTS = ENVIRONMENTS + FREE_ENVIRONMENTS


def env_grant(env: str) -> str:
    return f"environment.{env}.access"


ENV_GRANTS = tuple(env_grant(e) for e in ENVIRONMENTS)
EVENTS, STUDIO, EDITS, GRAPHICS, VECTOR, FASHION, FLOW = ENV_GRANTS

# Solo funciones que existen y que comparten varios productos (las demás van con su entorno).
AI_ENHANCE = "ai.enhance"                  # «Mejorar con IA» (Events, Studio, Edits)
AI_VECTORIZATION = "ai.vectorization"      # ai_core/vectorize (Graphics, Vector)
PRODUCTION_PREFLIGHT = "production.preflight"  # production.py (Flow; Fashion cuando exista)
FEATURES = (AI_ENHANCE, AI_VECTORIZATION, PRODUCTION_PREFLIGHT)

WS_TATTOO_ACCESS = "workspace.tattoo.access"
WS_CELEBRATION_ACCESS = "workspace.celebration.access"
WS_DTF_ACCESS = "workspace.dtf.access"
WS_NIGHTLIFE_ACCESS = "workspace.nightlife.access"
WS_SIGNAGE_ACCESS = "workspace.signage.access"
WS_PRODUCT_ACCESS = "workspace.product.access"
WS_SPORTS_ACCESS = "workspace.sports.access"
WS_ENGRAVING_ACCESS = "workspace.engraving.access"
WS_BRAND_ACCESS = "workspace.brand.access"
WS_REAL_ESTATE_ACCESS = "workspace.real-estate.access"
WS_PORTRAIT_ACCESS = "workspace.portrait.access"
WORKSPACE_GRANTS = (WS_TATTOO_ACCESS, WS_CELEBRATION_ACCESS, WS_DTF_ACCESS, WS_NIGHTLIFE_ACCESS, WS_SIGNAGE_ACCESS,
                    WS_PRODUCT_ACCESS, WS_SPORTS_ACCESS, WS_ENGRAVING_ACCESS, WS_BRAND_ACCESS,
                    WS_PORTRAIT_ACCESS, WS_REAL_ESTATE_ACCESS)

# (código, tipo, descripción): lo mismo que siembra la migración en la tabla `derechos`
GRANTS = (
    *((g, "entorno", f"Entrar en {e.upper()}") for g, e in zip(ENV_GRANTS, ENVIRONMENTS)),
    (AI_ENHANCE, "funcion", "Mejorar con IA (aclarar, enfocar, restaurar caras)"),
    (AI_VECTORIZATION, "funcion", "Vectorizar con el AI Core"),
    (PRODUCTION_PREFLIGHT, "funcion", "Preflight y salidas de imprenta del motor de producción"),
    (WS_TATTOO_ACCESS, "workspace", "Entrar en TATTOO STUDIO"),
    (WS_CELEBRATION_ACCESS, "workspace", "Entrar en CELEBRATION STUDIO"),
    (WS_DTF_ACCESS, "workspace", "Entrar en DTF PRODUCTION"),
    (WS_NIGHTLIFE_ACCESS, "workspace", "Entrar en NIGHTLIFE STUDIO"),
    (WS_SIGNAGE_ACCESS, "workspace", "Entrar en SIGNAGE STUDIO"),
    (WS_PRODUCT_ACCESS, "workspace", "Entrar en PRODUCT STUDIO"),
    (WS_SPORTS_ACCESS, "workspace", "Entrar en SPORTS STUDIO"),
    (WS_ENGRAVING_ACCESS, "workspace", "Entrar en ENGRAVING STUDIO"),
    (WS_BRAND_ACCESS, "workspace", "Entrar en BRAND STUDIO"),
    (WS_PORTRAIT_ACCESS, "workspace", "Entrar en PORTRAIT STUDIO"),
    (WS_REAL_ESTATE_ACCESS, "workspace", "Entrar en REAL ESTATE STUDIO"),
)

# Información para «Tu licencia» y para ofrecer ampliaciones. Nunca para autorizar.
PRODUCT_INFO = {"PF-PHO": "product.photography", "PF-DES": "product.design", "PF-FSH": "product.fashion",
                "PF-CRV": "product.creative", "PF-ALL": "product.complete", "WS-TATTOO": "workspace.tattoo",
                "WS-CELEBRATION": "workspace.celebration", "WS-DTF": "workspace.dtf",
                "WS-NIGHTLIFE": "workspace.nightlife",
                "WS-SIGNAGE": "workspace.signage", "WS-PRODUCT": "workspace.product",
                "WS-SPORTS": "workspace.sports",
                "WS-ENGRAVING": "workspace.engraving", "WS-BRAND": "workspace.brand",
                "WS-PORTRAIT": "workspace.portrait",
                "WS-REAL-ESTATE": "workspace.real-estate"}

PRINCIPAL, WORKSPACE, SERVICIO = "principal", "workspace", "servicio"

# ------------------------------------------------------------------ catálogo v1 (matriz oficial)
_PHO = [EVENTS, STUDIO, EDITS, AI_ENHANCE]
_DES = [GRAPHICS, VECTOR, AI_VECTORIZATION]
CATALOGO_V1 = {
    "productos": [
        # codigo, nombre, categoria, vendible, orden, requiere, descripción
        ("PF-PHO", "PHOOTFLOW PHOTOGRAPHY", PRINCIPAL, True, 10, [],
         "Fotografía profesional: sesiones de eventos, revelado RAW, edición y retoque."),
        ("PF-DES", "PHOOTFLOW DESIGN", PRINCIPAL, True, 20, [],
         "Diseño gráfico y vectorial: publicaciones, carteles, ilustración, logotipos e iconos."),
        # FASHION ya existe como entorno (fases 1–6), pero no se vende hasta que David decida precios (D-84)
        ("PF-FSH", "PHOOTFLOW FASHION SUITE", PRINCIPAL, False, 30, [],
         "Diseño y personalización de prendas en 3D, estampados, materiales y preparación para producción."),
        ("PF-CRV", "PHOOTFLOW CREATIVE", PRINCIPAL, True, 40, [],
         "Organización, composición, presentación y entrega de proyectos creativos."),
        ("PF-ALL", "PHOOTFLOW COMPLETE", PRINCIPAL, True, 50, [],
         "Todo el ecosistema PhootFlow."),
        # la especialización aún no existe en el código: no se vende
        ("WS-TATTOO", "TATTOO STUDIO", WORKSPACE, False, 110, [GRAPHICS, VECTOR],
         "Especialización para tatuadores sobre Graphics y Vector."),
        # fase 1 de 8 (docs/celebration_studio_arquitectura.md): aún no se vende
        ("WS-CELEBRATION", "CELEBRATION STUDIO", WORKSPACE, False, 120, [EVENTS],
         "Especialización para bodas, bautizos, comuniones y celebraciones sobre Events."),
        # fase 1 de 8 (docs/dtf_production_auditoria.md): aún no se vende
        ("WS-DTF", "DTF PRODUCTION", WORKSPACE, False, 130, [GRAPHICS, VECTOR],
         "Preparación de diseños y planchas para impresión DTF sobre Graphics y Vector."),
        # N1 de 9 (docs/nightlife_studio_arquitectura.md): aún sin looks nocturnos, no se vende
        ("WS-NIGHTLIFE", "NIGHTLIFE STUDIO", WORKSPACE, False, 140, [EVENTS, STUDIO, EDITS],
         "Especialización para fotografía nocturna, discotecas, conciertos y festivales sobre Events, Studio y Edits."),
        # fase 1 de 8 (docs/signage_studio_arquitectura.md): aún no se vende
        ("WS-SIGNAGE", "SIGNAGE STUDIO", WORKSPACE, False, 150, [GRAPHICS, VECTOR],
         "Rotulación de vehículos y señalética sobre Graphics y Vector."),
        # fase 1 de 9 (docs/product_studio_arquitectura.md): aún no se vende
        ("WS-PRODUCT", "PRODUCT STUDIO", WORKSPACE, False, 170, [STUDIO, EDITS],
         "Fotografía y producción visual de producto (fondos, escenas, ecommerce) sobre Studio y Edits."),
        # fase 2 de 8 (docs/sports_studio_auditoria.md): aún no se vende. Solo exige Events: las galerías usan el
        # motor de Flow sin abrir el entorno, y los carteles de Graphics se ofrecen a quien tenga Graphics
        ("WS-SPORTS", "SPORTS STUDIO", WORKSPACE, False, 160, [EVENTS],
         "Fotografía deportiva sobre Events: eventos, equipos, deportistas, galerías y entrega."),
        # fase 1 de 8 (docs/engraving_studio_arquitectura.md): aún no se vende. Sin compatibilidades ni inclusión
        # en COMPLETE hasta que David apruebe la configuración comercial (propuesta: PF-DES y PF-FSH opcional,
        # PF-ALL incluido)
        ("WS-ENGRAVING", "ENGRAVING STUDIO", WORKSPACE, False, 180, [VECTOR],
         "Grabado y marcaje láser sobre Vector: piezas a tamaño real, preparación y producción."),
        # fase 1 de 7 (docs/brand_studio_arquitectura.md): aún no se vende. Regla aprobada por David (15/12/2026):
        # añadido opcional de PF-CRV y PF-DES, incluido en PF-ALL
        ("WS-BRAND", "BRAND STUDIO", WORKSPACE, False, 190, [GRAPHICS, VECTOR],
         "Identidad corporativa y gestión de marca sobre Graphics y Vector (manual de marca con Flow)."),
        # fase 1 de 7 (docs/portrait_studio_arquitectura.md): aún no se vende. Regla aprobada por David
        # (15/12/2026): **incluido** en PF-PHO y en PF-ALL (en su composición; sin compatibilidades: no es un
        # añadido). Exige Studio y Edits; Events es opcional. Las galerías usan el motor de Flow sin el entorno
        ("WS-PORTRAIT", "PORTRAIT STUDIO", WORKSPACE, False, 200, [STUDIO, EDITS],
         "Fotografía de retrato sobre Studio y Edits: sesiones y clientes, selección, retoque, luz y entrega."),
        # fase 1 de 9 (docs/real_estate_studio_arquitectura.md): propiedades, HDR y perspectiva; aún no se vende
        ("WS-REAL-ESTATE", "REAL ESTATE STUDIO", WORKSPACE, False, 200, [STUDIO, EDITS],
         "Fotografía inmobiliaria sobre Studio y Edits: propiedades, HDR, perspectiva, staging y entrega."),
    ],
    "composiciones": {
        "PF-PHO": [*_PHO, WS_PORTRAIT_ACCESS],
        "PF-DES": _DES,
        "PF-FSH": [FASHION, *_DES, PRODUCTION_PREFLIGHT],
        "PF-CRV": [*_DES, FLOW, PRODUCTION_PREFLIGHT],
        "PF-ALL": [*ENV_GRANTS, *FEATURES, WS_TATTOO_ACCESS, WS_CELEBRATION_ACCESS,
                   WS_DTF_ACCESS, WS_NIGHTLIFE_ACCESS, WS_SIGNAGE_ACCESS, WS_PRODUCT_ACCESS,
                   WS_SPORTS_ACCESS, WS_PORTRAIT_ACCESS, WS_REAL_ESTATE_ACCESS, WS_BRAND_ACCESS],
        "WS-TATTOO": [WS_TATTOO_ACCESS],
        "WS-SIGNAGE": [WS_SIGNAGE_ACCESS],
        "WS-PRODUCT": [WS_PRODUCT_ACCESS],
        "WS-SPORTS": [WS_SPORTS_ACCESS],
        "WS-CELEBRATION": [WS_CELEBRATION_ACCESS],
        "WS-DTF": [WS_DTF_ACCESS],
        "WS-NIGHTLIFE": [WS_NIGHTLIFE_ACCESS],
        "WS-ENGRAVING": [WS_ENGRAVING_ACCESS],
        "WS-BRAND": [WS_BRAND_ACCESS],
        "WS-REAL-ESTATE": [WS_REAL_ESTATE_ACCESS],
        "WS-PORTRAIT": [WS_PORTRAIT_ACCESS],
    },
    # dónde se puede comprar un workspace como añadido (lo incluido va en la composición del producto)
    "compatibles": {"WS-TATTOO": ["PF-DES"], "WS-CELEBRATION": ["PF-PHO"],
                    "WS-DTF": ["PF-DES", "PF-FSH"], "WS-NIGHTLIFE": ["PF-PHO"], "WS-SIGNAGE": ["PF-DES"],
                    "WS-PRODUCT": ["PF-PHO"], "WS-SPORTS": ["PF-PHO"], "WS-REAL-ESTATE": ["PF-PHO"],
                    "WS-BRAND": ["PF-CRV", "PF-DES"]},
}


def catalog_v1() -> dict:
    """El catálogo v1 con la forma que usa `resolve` (como si se hubiera leído de la base de datos)."""
    productos = {c: {"codigo": c, "nombre": n, "categoria": cat, "vendible": v, "orden": o, "requiere": list(r),
                     "descripcion": d} for c, n, cat, v, o, r, d in CATALOGO_V1["productos"]}
    composiciones = {f"{p}@1": {"id": f"{p}@1", "producto": p, "version": 1, "derechos": list(g)}
                     for p, g in CATALOGO_V1["composiciones"].items()}
    compatibles = {w: list(ps) for w, ps in CATALOGO_V1["compatibles"].items()}
    return {"productos": productos, "composiciones": composiciones, "compatibles": compatibles}


def current_composition(catalogo: dict, producto: str) -> dict:
    """La versión más alta: la que se vende ahora."""
    comps = [c for c in catalogo["composiciones"].values() if c["producto"] == producto]
    if not comps:
        raise KeyError(producto)
    return max(comps, key=lambda c: c["version"])


def includes(catalogo: dict, producto: str, workspace: str) -> bool:
    """¿La composición actual de `producto` incluye el workspace? (inclusión = composición, p. ej. PF-ALL)"""
    need = set(current_composition(catalogo, workspace)["derechos"])
    return bool(need) and need <= set(current_composition(catalogo, producto)["derechos"])


def workspace_offer(catalogo: dict, workspace: str) -> dict:
    """Para la ficha del catálogo: {producto: "opcional" | "incluido"} (los demás: no disponible)."""
    out = {}
    for p, info in catalogo["productos"].items():
        if info["categoria"] != PRINCIPAL:
            continue
        if includes(catalogo, p, workspace):
            out[p] = "incluido"
        elif p in catalogo["compatibles"].get(workspace, []):
            out[p] = "opcional"
    return out


# ------------------------------------------------------------------ resolución
ESTADOS = ("activa", "impagada", "suspendida", "terminada")
INF = float("inf")


def _vence(c: dict, ahora: float) -> float | None:
    """Hasta cuándo da derechos una contratación (INF: sin fin); None si ahora no da ninguno."""
    if c.get("inicio") is not None and c["inicio"] > ahora:
        return None
    estado = c.get("estado")
    if estado == "activa":
        fin = c.get("fin_periodo")
    elif estado == "impagada":  # pago fallido: se mantiene el acceso durante la gracia
        fin = c.get("gracia_hasta")
        if fin is None:
            return None
    else:  # suspendida, terminada o desconocido
        return None
    fin = INF if fin is None else float(fin)
    return fin if ahora <= fin else None


def _out(v: float) -> float | None:
    return None if v == INF else v


# Primera versión de PC que respeta los derechos del token v2: las anteriores (ya publicadas) los ignoran y lo abren
# todo. El servidor no da token a esas versiones si la licencia no incluye todos los entornos.
VERSION_DERECHOS = "0.12.3"


def _ver(v: str) -> tuple[int, ...]:
    out = []
    for x in str(v or "").split("."):
        m = re.match(r"\d+", x)
        out.append(int(m.group()) if m else 0)
    return tuple(out) or (0,)


def needs_update(derechos: dict, version: str) -> bool:
    """¿Hay que pedir actualizar antes de dar el token? Solo si la licencia no da todos los entornos y la versión
    es anterior a VERSION_DERECHOS (sin versión = antigua). Con todo incluido, cualquier versión vale."""
    if all(g in derechos for g in ENV_GRANTS):
        return False
    a, b = _ver(version), _ver(VERSION_DERECHOS)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) < b + (0,) * (n - len(b))


def resolve(licencia: dict, contrataciones: list[dict], concesiones: list[dict], catalogo: dict,
            ahora: float) -> dict:
    """Derechos efectivos de una licencia en el instante `ahora` (segundos epoch). Determinista.

    licencia: {"estado": "activa" | "revocada"}.
    contrataciones: [{id, producto, composicion_id, estado, inicio, fin_periodo, gracia_hasta}] (fechas en
      segundos epoch o None). Una cancelada «al final del periodo» sigue `activa` hasta `fin_periodo`.
    concesiones: [{id, derecho, desde, hasta, motivo}] (derechos sueltos: heredados, cortesía…).
    Devuelve:
      derechos {código: vence | None}  — None = sin fin; el vencimiento más lejano de sus fuentes.
      fuentes {código: [ids]}          — de dónde sale cada derecho (auditoría).
      productos {código: vence | None} — productos y workspaces vigentes (información).
      latentes [código]                — derechos de un workspace sin producto compatible vigente.
      redundantes [id]                 — contrataciones cuyo contenido ya dan las demás (no cobrar dos veces).
      sugerir_complete bool            — lo contratado ya cubre todos los entornos de PF-ALL sin tenerlo.
    """
    vacio = {"derechos": {}, "fuentes": {}, "productos": {}, "latentes": [], "redundantes": [],
             "sugerir_complete": False}
    if licencia.get("estado") == "revocada":
        return vacio
    prods = catalogo["productos"]
    comps = catalogo["composiciones"]
    vivas = []  # (contratación, vence, derechos, categoría)
    for c in sorted(contrataciones, key=lambda c: str(c.get("id"))):
        v = _vence(c, ahora)
        comp = comps.get(c.get("composicion_id"))
        if v is None or comp is None or comp["producto"] != c.get("producto") or c["producto"] not in prods:
            continue
        vivas.append((c, v, list(comp["derechos"]), prods[c["producto"]]["categoria"]))

    best: dict[str, float] = {}
    fuentes: dict[str, list] = {}
    productos: dict[str, float] = {}

    def give(code, vence, fuente):
        best[code] = max(best.get(code, 0.0), vence)
        fuentes.setdefault(code, []).append(fuente)

    principales = [(c, v, g) for c, v, g, cat in vivas if cat != WORKSPACE]
    for c, v, g in principales:
        productos[c["producto"]] = max(productos.get(c["producto"], 0.0), v)
        for code in g:
            give(code, v, c["id"])

    latentes = set()
    for c, v, g, cat in vivas:
        if cat != WORKSPACE:
            continue
        compat = set(catalogo["compatibles"].get(c["producto"], []))
        apoyo = [pv for pc, pv, _ in principales if pc["producto"] in compat]
        if not apoyo:  # sin producto compatible vigente: no abre nada
            latentes.update(g)
            continue
        v = min(v, max(apoyo))  # no dura más que el producto que lo permite
        productos[c["producto"]] = max(productos.get(c["producto"], 0.0), v)
        for code in g:
            give(code, v, c["id"])

    for k in sorted(concesiones, key=lambda k: str(k.get("id"))):
        if k.get("desde") is not None and k["desde"] > ahora:
            continue
        fin = INF if k.get("hasta") is None else float(k["hasta"])
        if ahora <= fin:
            give(k["derecho"], fin, k.get("id") or "concesion")

    # contrataciones que no aportan nada que no den ya las demás (de la más pequeña a la más grande)
    redundantes = []
    orden = sorted(vivas, key=lambda x: (len(set(x[2])), str(x[0]["id"])))
    for c, v, g, _ in orden:
        otras = set()
        for c2, v2, g2, cat2 in vivas:
            if c2 is c or c2["id"] in redundantes:
                continue
            if cat2 == WORKSPACE and any(code in latentes for code in g2):
                continue
            if v2 >= v:  # solo cubre si dura al menos lo mismo
                otras.update(g2)
        if set(g) <= otras:
            redundantes.append(c["id"])

    tiene_all = "PF-ALL" in productos
    all_envs = {g for g in current_composition(catalogo, "PF-ALL")["derechos"] if g in ENV_GRANTS}
    envs = {g for g in best if g in ENV_GRANTS}
    sugerir = not tiene_all and bool(all_envs) and all_envs <= envs

    return {
        "derechos": {k: _out(best[k]) for k in sorted(best)},
        "fuentes": {k: fuentes[k] for k in sorted(fuentes)},
        "productos": {k: _out(productos[k]) for k in sorted(productos)},
        "latentes": sorted(latentes - set(best)),
        "redundantes": sorted(str(r) for r in redundantes),
        "sugerir_complete": sugerir,
    }


# ------------------------------------------------------------------ versión gratuita (D-274)
# Contrato con la app: lo que dice el token en `uso` (además de `derechos`). Los módulos aún no lo aplican: eso será
# otra sesión sobre este contrato (docs/licencias_web.md §1.4). Un módulo cuyo derecho de entorno está en
# `derechos` va «completo»; los demás van en «gratuita»: se abren, pero exportan con los límites de abajo.
USO_VERSION = 1
# Las cuatro familias de D-274 y los módulos que da cada una (la de 3D aún no se vende: sus módulos no tienen
# derecho de entorno y hoy se abren sin licencia, FREE_ENVIRONMENTS)
FAMILIAS = {"PF-PHO": ("events", "studio", "edits"), "PF-CRV": ("graphics", "vector", "flow"),
            "PF-FSH": ("fashion", "graphics", "vector"), "PF-3D": ("vector", "forms", "sculpt", "render")}
# Límites de la versión gratuita (D-274, D-289): hasta 2048 px por el lado largo y sin marca de agua (la clave «marca»
# se queda en false para los tokens; nada la pinta); sin salidas de imprenta ni de taller (PDF de imprenta, paños,
# DXF, ficha técnica, DTF, láser);
# sin espacios.
LIMITES_GRATUITA = {"export_max_px": 2048, "marca": False, "imprenta": False, "espacios": False}


# ------------------------------------------------------------------ los entornos de D-473 (un solo sitio)
# Entorno = tu profesión; módulo = herramienta; espacio = trabajo preparado. Códigos PF-* de siempre (D-473: el
# catálogo real no cambia hasta que David lo apruebe aparte). Un módulo o un espacio puede estar en dos entornos y es
# el mismo (D-476, D-535). Los espacios **no vienen** con el entorno: aquí se dice en cuáles se pueden añadir, uno a
# uno y con su pago aparte (Completo los trae todos). Lo que abre un espacio sigue siendo su derecho, no esta tabla.
# Copia exacta en derechos.ts (ENTORNOS_APP), con prueba de paridad. Video y Music: aún no existen (D-479).
ENTORNOS_APP = {
    "PF-PHO": {"nombre": "Photography", "modulos": ("events", "studio", "edits", "flow"),
               "espacios": ("celebration", "portrait", "sports", "nightlife", "real-estate", "product", "live", "food")},
    "PF-CRV": {"nombre": "Graphic Design", "modulos": ("graphics", "vector", "edits", "flow"),
               "espacios": ("brand", "tattoo", "signage", "dtf", "engraving", "illustration")},
    "PF-FSH": {"nombre": "Style", "modulos": ("fashion", "graphics", "vector"), "espacios": ("dtf", "jewelry")},
    "PF-3D": {"nombre": "3D Design", "modulos": ("forms", "sculpt", "render"), "espacios": ("jewelry", "print3d", "engraving")},
}
ESTADOS_MODULO = ("completo", "gratuita", "cerrado")


def entornos_de(modulo: str) -> list[str]:
    """Códigos de los entornos que traen el módulo, en el orden de ENTORNOS_APP («edits» → PF-PHO y PF-CRV)."""
    return [c for c, e in ENTORNOS_APP.items() if modulo in e["modulos"]]


def _reconocidos(resuelto: dict, pagados: set) -> list[str]:
    """Entornos que tiene una licencia: por el producto contratado, o porque tiene todos los módulos del reparto
    nuevo o del de antes (FAMILIAS): una licencia antigua de Photography sin Flow sigue siendo Photography."""
    prods = resuelto.get("productos") or {}
    todo = "PF-ALL" in prods
    out = []
    for c, e in ENTORNOS_APP.items():
        antes = FAMILIAS.get(c, ())
        if todo or c in prods or all(m in pagados for m in e["modulos"]) or (antes and all(m in pagados for m in antes)):
            out.append(c)
    return out


def uso(resuelto: dict, regla: dict | None = None) -> dict:
    """Lo que va en el token como `uso`, a partir de lo que devuelve `resolve`. Determinista, sin fechas: el token ya
    caduca con `hasta`.

    gratuita  True si no da ningún entorno (solo la versión gratuita).
    familias  las familias de FAMILIAS cuyos entornos están todos pagados, en el orden de FAMILIAS.
    entornos  {entorno: "completo" | "gratuita"} de los 7 entornos con derecho (ENVIRONMENTS).
    limites   los de la versión gratuita: valen para cada entorno «gratuita».
    """
    pagados = {e for e in ENVIRONMENTS if env_grant(e) in resuelto.get("derechos", {})}
    out = {
        "v": USO_VERSION,
        "gratuita": not pagados,
        "familias": [f for f, es in FAMILIAS.items() if all(e in pagados for e in es)],   # PF-3D: aún nunca
        "entornos": {e: "completo" if e in pagados else "gratuita" for e in ENVIRONMENTS},
        "limites": dict(LIMITES_GRATUITA),
    }
    if regla is None:            # APAGADO: exactamente lo de siempre (D-484 aún sin encender en el servidor)
        return out
    return _con_regla(out, resuelto, regla)


def _con_regla(out: dict, resuelto: dict, regla: dict) -> dict:
    """D-484/D-485: un solo entorno gratuito o solo lo pagado. Añade claves nuevas sin subir USO_VERSION: un
    programa antiguo las ignora y sigue con `entornos` (que nunca dice «cerrado», porque allí se leería completo).

    regla = {"gratuito": "PF-PHO" | None, "turnos": {…} | None} (lo decide el servidor, turnos.status).
    estado    {módulo: completo | gratuita | cerrado} de los 10 módulos (también Forms, Sculpt y Render).
    gratuito  el entorno gratuito elegido, o None (pagando nunca hay uno: D-484).
    tiene     los entornos que se tienen (pagados, o el gratuito)."""
    derechos = resuelto.get("derechos", {})
    pagados = {m for m in APP_ENVIRONMENTS if env_grant(m) in derechos}
    gratuito = None if pagados else regla.get("gratuito")
    if gratuito is not None and gratuito not in ENTORNOS_APP:
        gratuito = None
    abiertos = set(ENTORNOS_APP[gratuito]["modulos"]) if gratuito else set()
    estado = {m: "completo" if m in pagados else ("gratuita" if m in abiertos else "cerrado") for m in APP_ENVIRONMENTS}
    out = dict(out)
    out["regla"] = "un_entorno"
    out["estado"] = estado
    out["gratuito"] = gratuito
    out["tiene"] = _reconocidos(resuelto, pagados) if pagados else ([gratuito] if gratuito else [])
    out["turnos"] = regla.get("turnos") if not pagados else None
    return out

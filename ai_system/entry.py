"""Entrada única del encargo (D-250/D-251): `begin(texto, archivos)`. La llamarán igual la bienvenida C («Describe
o suelta»), Ctrl+K y mañana la voz.

1. Decide el módulo `module_cards.route`, como hoy. Lo escrito llega al bucle tal cual, sin reescribirlo.
2. La IA solo se ofrece si se cumple todo lo siguiente:
   - toca un módulo que ha pasado su batería (`battery.passed`);
   - la prueba está encendida (`trial_on`: interruptor escondido, solo con `PHOOTFLOW_IA_PRUEBA=1`);
   - el modo no es Manual;
   - hay clave del proveedor;
   - hay topes de gasto.
   Si falta algo, todo sigue exactamente como ahora, sin IA, y `Start.reason` dice por qué.
3. Escribir no envía nada. `begin` deja el encargo en «confirmar envío» con el aviso de qué sale y a quién (D-165),
   y la primera llamada solo ocurre tras `confirm` (el sí de la persona).
4. Los archivos soltados nunca salen. Del archivo solo va lo genérico: «foto 1, 3000 × 2000, horizontal». No va
   el nombre, que puede llevar el de una persona.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from ai_system import budget as BU
from ai_system import errand as ER
from ai_system import keys as KY

TRIAL_ENV = "PHOOTFLOW_IA_PRUEBA"
TRIAL_KEY = "ai/trial"                      # QSettings: «prueba de la IA en Graphics» (solo visible con TRIAL_ENV)
PROVIDER_KEY = "ai/provider"                # «anthropic» | «openai»
MODEL_KEY = "ai/model"
TRIAL_MODULES = ("graphics", "flow", "vector", "ws:print3d")   # D-250: Graphics; los demás (D-381), cada uno
                                               # con sus herramientas y su batería
VIA = {"fashion": "vector"}                    # lo de un módulo que la IA aún no maneja, empezado en otro: el dibujo para
                                               # la camiseta en VECTOR; ponerlo en la prenda queda dicho como lo que falta
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp", ".heic", ".hif", ".avif")
RAW_EXT = (".arw", ".nef", ".cr2", ".cr3", ".dng", ".raf", ".orf", ".rw2")


# un encargo vago que pide una pieza para anunciar algo («algo para anunciar la fiesta») es de diseño aunque el
# enrutado general lo mande al módulo del evento (D-252: a la persona le dan igual los módulos)
PIECE_WORDS = ("anunciar", "anuncio", "promocionar", "difundir", "cartel", "poster", "flyer", "folleto",
               "invitacion", "tarjeta", "publicacion", "post", "historia", "story", "banner", "portada", "menu",
               "felicitacion", "diploma", "certificado", "etiqueta", "pegatina")
OTHER = {"flow": "maquetar el álbum o la revista", "events": "elegir y editar las fotos de la sesión",
         "studio": "revelar las fotos", "edits": "retocar fotos", "vector": "ilustrar a mano",
         "fashion": "ponerlo en una prenda", "forms": "modelar la pieza en 3D", "sculpt": "esculpirlo en 3D",
         "render": "verlo en 3D", "library": "ordenarlo en LIBRARY"}


def other_task(m: str) -> str:
    """Lo que la IA aún no hace, en llano: «verlo en 3D», o el nombre del espacio («SIGNAGE STUDIO»), nunca «render»."""
    if m in OTHER:
        return OTHER[m]
    try:
        if str(m).startswith("ws:"):
            import shell_spaces as SS
            from workspaces import registry as WR
            WR.load_builtin()
            w = WR.get(m[3:])
            return "lo de " + (SS.nice_name(w) if w is not None else m[3:].upper())
        import module_cards as MC
        c = MC.card(m) or {}
        if c.get("name"):
            return "lo de " + c["name"]
    except Exception:  # noqa: BLE001
        pass
    return "el resto"


def _plain(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def wants_piece(text: str) -> bool:
    t = " " + "".join(c if c.isalnum() else " " for c in _plain(text)) + " "
    return any(f" {w}" in t for w in PIECE_WORDS)


def scope(route, text: str) -> tuple[str, str]:
    """(módulo de la prueba que lo hace o '', lo que no llega a hacer, en llano)."""
    kind = getattr(route, "kind", "")
    mod = getattr(route, "module", "") or ""
    steps = [getattr(x, "module", x) for x in (getattr(route, "steps", None) or [])]
    if kind == "out" and wants_piece(text):       # «el cartel y un vídeo»: el cartel sí; lo otro se avisa aparte
        return "graphics", ""
    if kind in ("out", "soon", "locked"):
        return "", ""
    if kind == "workspace" and mod in TRIAL_MODULES:                # el espacio que ya sabe hacerlo
        return mod, ""
    if kind == "workspace":                    # la IA aún no trabaja en los espacios: el módulo de al lado, si vale
        import module_cards as MC
        w = MC.workspace_entry(mod)
        if not w.get("ai"):                    # un tatuaje, una plancha DTF, un grabado: no los hace a medias
            return "", ""
        alts = getattr(route, "alternatives", None) or []
        alt = getattr(alts[0], "module", "") if alts else ""
        return (alt, w.get("ai_limits", "")) if alt in TRIAL_MODULES else ("", "")
    if kind == "plan" and any(m in TRIAL_MODULES for m in steps):
        rest = [other_task(m) for m in steps if m not in TRIAL_MODULES]
        return next(m for m in steps if m in TRIAL_MODULES), ("; ".join(rest) if rest else "")
    if mod in TRIAL_MODULES:
        return mod, ""
    if kind == "module" and VIA.get(mod) in TRIAL_MODULES:
        return VIA[mod], other_task(mod)
    if wants_piece(text) and kind in ("module", "ask", "none"):
        return "graphics", ""
    return "", ""


def trial_visible() -> bool:
    return os.environ.get(TRIAL_ENV) == "1"


def trial_on(settings) -> bool:
    if not trial_visible() or settings is None:
        return False
    v = settings.value(TRIAL_KEY, False)
    return v in (True, "true", "1", 1)


NOTICE_KEY = "ai/notice_ok/"                # + id del proveedor: ya leyó el aviso (DeepSeek, D-258)


def provider_for(settings, cfg_dir: str, transport=None):
    """El conector elegido en Ajustes, con su clave. None si no hay clave."""
    pid = str(settings.value(PROVIDER_KEY, "anthropic") if settings is not None else "anthropic")
    return provider_by_id(pid, cfg_dir, transport)


_SERVERS: dict = {}


def _local_server(cfg_dir: str):
    """Un solo `llama-server` por PhootFlow (se reutiliza entre encargos y se cierra al salir)."""
    from ai_system import local_api as LA
    if cfg_dir not in _SERVERS:
        _SERVERS[cfg_dir] = LA.LlamaServer(cfg_dir)
    return _SERVERS[cfg_dir]


def provider_by_id(pid: str, cfg_dir: str, transport=None):
    """El conector `pid` con su clave guardada; None si no la hay (para el comparador entre proveedores)."""
    keys = KY.Keys(cfg_dir)
    if pid != "local" and not keys.has(pid):
        return None
    if pid == "openai":
        from ai_system.openai_api import OpenAI
        return OpenAI(lambda: keys.get("openai"), transport=transport)
    if pid == "local":
        from ai_system import local_api as LA
        if not LA.installed(cfg_dir):
            return None
        return LA.Local(_local_server(cfg_dir), cfg_dir, transport=transport)
    if pid == "deepseek":
        from ai_system.deepseek_api import DeepSeek
        return DeepSeek(lambda: keys.get("deepseek"), transport=transport)
    from ai_system.anthropic_api import Anthropic
    return Anthropic(lambda: keys.get("anthropic"), transport=transport)


def notice_ok(settings, prov) -> bool:
    """¿Ya leyó el aviso de este proveedor? (Solo los que traen uno.)"""
    if not getattr(prov, "notice", ""):
        return True
    try:
        v = settings.value(NOTICE_KEY + prov.id, False) if settings is not None else False
    except Exception:  # noqa: BLE001
        return False
    return v in (True, "true", 1, "1")


def restricted_refusal(prov, atts, paths, photos: bool) -> str:
    """Por qué este encargo no puede ir a un proveedor restringido ("" si puede): se dice y se ofrece otro; nunca
    se manda recortado en silencio."""
    if not getattr(prov, "restricted", False):
        return ""
    what = []
    if atts or paths:
        what.append("archivos adjuntos")
    if what:
        return (f"{prov.name} es solo para pruebas y no recibe {', '.join(what)}, fotos, logotipos ni nada de tu "
                "biblioteca. Elige otro proveedor en Ajustes › IA y modelos para este encargo, o quita los adjuntos.")
    return ""


def describe_files(paths) -> list[dict]:
    """Lo que se dice de los archivos soltados: tipo, tamaño y orientación. Nunca el nombre, la ruta ni los
    píxeles."""
    out = []
    for i, p in enumerate(paths or [], 1):
        ext = os.path.splitext(str(p))[1].lower()
        info = {"n": i, "kind": "foto" if ext in IMAGE_EXT + RAW_EXT else "archivo", "ext": ext.lstrip(".")}
        if ext in IMAGE_EXT:
            try:
                from PIL import Image
                with Image.open(p) as im:
                    w, h = im.size
                info.update(w=w, h=h, orientation="horizontal" if w > h else "vertical" if h > w else "cuadrada")
            except Exception:  # noqa: BLE001
                pass
        out.append(info)
    return out


def _do(module: str) -> str:
    t = ER.words(module)["do"]
    return t[:1].lower() + t[1:]


def notice(provider_name: str, errand: ER.Errand, limits: dict) -> dict:
    """El aviso de qué sale y a quién, antes de la primera llamada (D-165)."""
    goes = ["Lo que has escrito, tal cual.",
            "La conversación con la IA mientras trabaja.",
            "Los datos del diseño que va haciendo: textos, medidas, colores y fuentes; sin rutas de archivos.",
            "Miniaturas del diseño con las fotos tapadas en gris, para que vea cómo queda."]
    if ER.words(errand.module)["goes"]:
        goes = goes[:2] + ["Los nombres y las medidas de las piezas y los datos de tus fichas de impresora y material; sin rutas ni nombres de archivo.",
                           "Imágenes de las piezas en la bandeja, para que vea cómo queda."]
    never = ["Las fotos, los RAW y los archivos que has soltado (solo se dice «foto 1, horizontal»).",
             "Caras, personas, menores ni lo privado de LIBRARY.",
             "Tu clave, tus carpetas ni nada de otros documentos."]
    return {"to": provider_name, "goes": goes, "never": never,
            "cost": (f"Como mucho {BU.money(limits['per_task'])} en este encargo y "
                     f"{BU.money(limits['per_month'])} al mes (lo pones en Ajustes)."),
            "text": f"Para hacerlo, esto sale de tu equipo hacia {provider_name}."}


def closed_refusal(module: str, ent) -> str:
    """Por qué la IA no puede trabajar en `module` con esta licencia ('' si puede). La IA no sirve para entrar en un
    módulo o espacio cerrado (D-484): la misma puerta que el Shell (`workspaces.gate`). Sin derechos que mirar
    (`ent` None: pruebas, selftest), no se frena aquí."""
    if ent is None or not module:
        return ""
    try:
        from workspaces import gate as WG
        from workspaces import registry as WR
        WR.load_builtin()
        acc = WG.target_access(module, ent)
    except Exception:  # noqa: BLE001 — ante la duda, cerrado: nunca abre por un fallo
        return "Ahora no se puede comprobar tu licencia, así que la IA no empieza este encargo."
    if acc.ok:
        return ""
    name = ER.words(module)["name"] or module.capitalize()
    return f"{name} no está en lo que tienes abierto, así que la IA tampoco trabaja en él. " + \
        (acc.message or WG.short_offer(acc))


@dataclass
class Start:
    ok: bool                                   # True = hay encargo esperando el sí de la persona
    reason: str = ""                           # si no: por qué sigue sin IA
    module: str = ""
    route: object = None
    errand: ER.Errand | None = None
    notice: dict = field(default_factory=dict)


def begin(cfg_dir: str, text: str, files=(), settings=None, ent=None, mode: str = "hybrid",
          provider=None, battery_ok=None, ctx: dict | None = None, photos: bool = True, tier: str = "") -> Start:
    """Decide si este encargo lo puede hacer la IA y, si sí, lo deja preparado (sin enviar nada)."""
    import module_cards as MC
    r = MC.route(text or "", ctx or {}, ent)
    module, rest = scope(r, text or "")
    if not module:
        return Start(False, "", getattr(r, "module", "") or "", r)   # lo de siempre: el enrutado de hoy, sin IA
    if not trial_on(settings):
        return Start(False, "La IA aún no está disponible para encargos.", module, r)
    why = closed_refusal(module, ent)
    if why:
        return Start(False, why, module, r)
    if mode == "manual":
        return Start(False, "Estás en el modo Manual: la IA solo explica. Cambia a Híbrido para encargarle algo.",
                     module, r)
    from ai_system import battery as BT
    passed = battery_ok(module) if battery_ok is not None else BT.passed(cfg_dir, module)
    if not passed:
        return Start(False, f'La IA aún no trabaja en {ER.words(module)["name"] or module.capitalize()}: no ha pasado su batería de pruebas.',
                     module, r)
    prov = provider or provider_for(settings, cfg_dir)
    if prov is None:
        return Start(False, "Falta la clave del proveedor de IA: ponla en Ajustes › IA y modelos.", module, r)
    b = BU.Budget(cfg_dir)
    if not b.configured():
        return Start(False, "Antes, pon los topes de gasto de la IA en Ajustes › IA y modelos.", module, r)
    if not getattr(prov, "tools", True):
        return Start(False, "Este modelo no sabe usar herramientas, así que no puede diseñar.", module, r)
    if not notice_ok(settings, prov):
        return Start(False, "Antes, lee el aviso de " + prov.name + " en Ajustes › IA y modelos.", module, r)
    from ai_system import tiers as TI
    tier = TI.clean(tier or TI.get(settings))
    model = TI.model_for(prov.id, tier, prov) or prov.default_model
    atts = [f for f in files or () if hasattr(f, "payload")]          # adjuntos ya leídos (D-254)
    paths = [f for f in files or () if not hasattr(f, "payload")]
    why = restricted_refusal(prov, atts, paths, photos)
    if why:
        return Start(False, why, module, r)
    e = ER.new_errand(text, describe_files(paths), module, prov.id, model)
    e.tier = tier
    if atts:
        from ai_system import attach as AX
        e.attachments = [AX.to_store(a) for a in atts]
    e.photos = bool(photos)
    if rest:
        e.limits = f"De este encargo aún no sé {rest}: {_do(module)} y te digo hasta dónde llego."
    out = MC.out_of_scope(text or "", short=True)
    if out:                                    # «…y mándalo por correo»: lo hace la persona, y se le dice
        e.limits = (e.limits + " " if e.limits else "") + ER.words(module)["do"] + ". " + out
    e.save(cfg_dir)
    return Start(True, "", module, r, e, notice(prov.destination(), e, b.limits()))


def make_runner(cfg_dir: str, errand: ER.Errand, provider, design: dict | None = None, mode: str = "hybrid",
                on_event=None, ent=None):
    """El `Runner` de un encargo: su documento sin ventana, su motor de herramientas y su tope."""
    from ai_system import graphics_host as GH
    from ai_system import knowledge as KN
    from ai_system import small as SM
    from ai_system import tools as TL
    from ai_system import store as ST
    restricted = getattr(provider, "restricted", False)
    why = closed_refusal(errand.module, ent)           # también al seguir un encargo de antes con otra licencia
    if why:
        raise PermissionError(why)
    if errand.module == "flow":
        from ai_system import flow_host as FH
        cls = FH.Host
    elif errand.module == "vector":
        from ai_system import vector_host as VXH
        cls = VXH.Host
    elif errand.module == "ws:print3d":
        from ai_system import print3d_host as P3H
        cls = P3H.Host
    else:
        cls = GH.Host
    host = cls(cfg_dir, design, brand={} if restricted else None,              # sin marca ni logotipos (D-258)
               journal=os.path.join(ER.Errand.folder(cfg_dir, errand.id), "pasos.jsonl"))
    try:
        sink = ST.AiStore(cfg_dir).sink
    except Exception:  # noqa: BLE001
        sink = None
    engine = TL.ToolEngine(ent=ent, execute=host.call, history=lambda env: host.history(), audit=sink)
    keys = KY.Keys(cfg_dir)
    system = SM.prompt(errand.module) if ER.small_mode(provider, errand) else KN.system_prompt(errand.module, mode)
    return ER.Runner(cfg_dir, errand, provider, host, engine, BU.Budget(cfg_dir), mode=mode, on_event=on_event,
                     guide=lambda topic: KN.guide(topic, errand.module),
                     system=system + open_note(ent), scrub=keys.scrub)


def open_note(ent) -> str:
    """Lo que la persona tiene abierto, para que la IA lo sepa (D-550): módulos y espacios por su nombre, sin precios ni
    nada de la persona. Solo informa: lo que se puede hacer lo sigue decidiendo el programa (`closed_refusal` y las
    herramientas con licencia). Sin derechos que mirar (pruebas, el examen), nada."""
    if ent is None:
        return ""
    try:
        from workspaces import gate as WG
        names = WG.open_names(ent)
    except Exception:  # noqa: BLE001 — sin la lista, la IA no supone que tiene algo abierto
        return ""
    return ("\n\nLo que la persona tiene abierto en PhootFlow: " + (", ".join(names) or "nada") + ". Lo demás no está en "
            "su licencia: si el encargo pide algo de ahí, di qué parte de PhootFlow hace falta, sin precios ni insistir, "
            "y haz solo lo que sí puedes.")


def confirm(runner) -> None:
    """El sí de la persona tras ver el aviso: ahora sí empieza (en segundo plano)."""
    if runner.e.state != ER.CONFIRM_SEND:
        raise ValueError("Este encargo ya había empezado.")
    runner.start()


def resume(cfg_dir: str, eid: str, provider, mode: str = "hybrid", on_event=None, ent=None):
    """Recupera un encargo guardado (al volver a abrir PhootFlow): queda como estaba, sin llamar a nadie."""
    e, design = ER.Errand.load(cfg_dir, eid)
    return make_runner(cfg_dir, e, provider, design, mode, on_event, ent)

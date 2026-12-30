"""Ajustes de PhootFlow (propuesta B aprobada: pantalla en el Shell), la parte sin Qt.

Aquí va cómo funciona el programa. Cómo se edita cada trabajo (LUT, revelado, B/N, formatos, qué exportar) sigue en el
⚙ de su sesión. Este módulo reúne lo que la pantalla necesita sin ventanas: las secciones, la búsqueda, los modelos de
IA (qué hay, cuánto ocupa, descargar o mandar a la Papelera), las preferencias que aún no tenían casa
(`ajustes.json`: historial de versiones), la copia de trabajo y la cuenta de los proyectos (reglas globales de
`storage.config`), la tableta (`draw.input.DeviceStore`) y la lista de atajos del registro común.

Lo que ya tenía su sitio se guarda donde siempre: QSettings del Shell (pantalla al abrir, bienvenida, autoguardado,
modo de entrada), los controles de Events (caras, hilos, calidad, nube), `collab.transport.drive.Links` (caducidad),
`collab.transport.protection_prefs` (marca de agua) y `license`."""
from __future__ import annotations

import json
import os
import unicodedata
from dataclasses import dataclass

FILE = "ajustes.json"

# (clave, título, lo que tiene). El orden es el de la columna de la izquierda.
SECTIONS = (
    ("general", "General", "Al abrir, bienvenida, autoguardado, actualizaciones"),
    ("input", "Entrada y tableta", "Ratón, lápiz, táctil y presión"),
    ("screens", "Pantallas", "Ventanas sueltas y varios monitores"),
    ("storage", "Almacenamiento y nube", "Dónde trabajas, tu nube, copias de seguridad y recuperar"),
    ("share", "Compartir y protección", "Caducidad de enlaces y marca de agua"),
    ("privacy", "Privacidad", "Caras, INSIGHTS y borrar datos"),
    ("ai", "IA y modelos", "Modelos descargados y espacio"),
    ("assistant", "Asistente", "Mascota, sugerencias, tono y animación"),
    ("perf", "Rendimiento", "Fotos a la vez y calidad"),
    ("color", "Color", "Espacio de trabajo, de salida y prueba de color"),
    ("forms", "Forms", "Cómo se ven las roscas en 3D"),
    ("account", "Cuenta y licencia", "Tu licencia y este equipo"),
    ("modules", "Módulos y espacios", "Espacios añadidos, perfiles y reglas"),
    ("keys", "Atajos de teclado", "Ver y buscar teclas"),
)
TITLES = {k: t for k, t, _ in SECTIONS}

# Subtítulo de cada sección (debajo del título grande).
SUBTITLES = {
    "general": "Cómo se abre PhootFlow y cómo guarda tu trabajo",
    "input": "Ratón, lápiz o dedo: PhootFlow se adapta a lo que usas",
    "screens": "Cada módulo en su propia ventana, en esta pantalla o en otra",
    "storage": "Lo mismo que en la entrada, para cambiarlo cuando quieras",
    "share": "Lo que mandas a clientes y colaboradores",
    "privacy": "Datos de las personas que salen en tus fotos",
    "ai": "Todo se ejecuta en este equipo; los modelos se descargan solo cuando hacen falta",
    "assistant": "Tu compañero del modo Híbrido: cuándo aparece y cómo te habla",
    "perf": "Más rápido o más ligero",
    "color": "Cómo trata STUDIO el color, de la cámara al archivo",
    "forms": "Cómo se ven las piezas en FORMS mientras trabajas",
    "account": "Tu licencia en este equipo",
    "modules": "Espacios añadidos, perfiles de trabajo y reglas de carpetas",
    "keys": "Las teclas de cada módulo, del registro común de acciones",
}

# Columna de la derecha: (título, texto, [(módulo, lo que sigue en su sesión)]).
HELP = {
    "general": ("General", "Los cambios se aplican al momento: no hay botón de guardar.",
                [("events", "Tipo de sesión, LUT y revelado"), ("events", "Perfiles de ajustes guardados")]),
    "input": ("Entrada y tableta", "En automático, PhootFlow mira con qué tocas cada vez y agranda lo que se pulsa con "
              "el lápiz o el dedo; nunca cambia a mitad de un trazo.",
              [("vector", "Pinceles y su presión"), ("graphics", "Imán y guías del lienzo")]),
    "screens": ("Pantallas", "PhootFlow recuerda dónde estaba cada ventana para cada combinación de monitores. Al "
                "desconectar uno, nada se cierra: sus ventanas vuelven a esta pantalla y, al conectarlo otra vez, a su "
                "sitio.", []),
    "storage": ("Almacenamiento", "Ninguna de las tres borra tus originales. La nube es la tuya: nosotros no guardamos "
                "nada. Nunca se pisa un archivo en silencio: si hay otro distinto, se guardan los dos.",
                [("events", "Carpeta de la sesión y de salida"), ("events", "Qué exportar y el ZIP de originales"),
                 ("flow", "Compartir este documento")]),
    "share": ("Compartir", "Pasada la fecha se quita el enlace de Drive; nada se borra. Lo que se entrega nunca lleva "
              "marca ni se reduce.",
              [("flow", "Galería o revisión de este documento"), ("events", "Subir la entrega de esta sesión")]),
    "privacy": ("Privacidad", "Las caras se analizan solo en este equipo. Tener el permiso de las personas que "
                "salen es cosa de quien usa el programa.",
                [("events", "Personas de esta sesión")]),
    "ai": ("IA y modelos", "Ningún modelo manda tus fotos fuera. Quitar uno lo manda a la Papelera; se vuelve a "
           "descargar la próxima vez que haga falta.",
           [("events", "Mejorar con IA en la revisión"), ("edits", "Borrar con IA y quitar fondo")]),
    "assistant": ("Asistente", "La mascota solo existe en el modo Híbrido; en Manual no aparece y en IA es un "
                  "indicador pequeño junto a la tarea. Una sugerencia nunca sale mientras dibujas o arrastras, y cada "
                  "una se puede silenciar con «No sugerir esto».", []),
    "perf": ("Rendimiento", "Cada foto a la vez usa ≈1,5 GB de memoria al exportar. Si el equipo va justo, baja el "
             "número.",
             [("events", "Calidad de los otros tamaños y formatos")]),
    "color": ("Color", "Un espacio de trabajo amplio conserva los colores que la cámara ve fuera de sRGB (los de un RAW "
              "con perfil de cámara) hasta el final; la pantalla los enseña como puede. Para que lleguen al archivo, "
              "exporta también en un espacio amplio. ProPhoto y Adobe RGB, mejor en TIFF de 16 bits.",
              [("studio", "Espacio de trabajo de una foto: Foto › «Prueba de color: perfil y espacio de trabajo…»"),
               ("studio", "Formato al exportar: JPG o TIFF de 16 bits")]),
    "forms": ("Forms", "Simplificadas: el agujero con un halo del diámetro de la rosca; calcula y pinta más rápido. "
              "Detalladas: la hélice de verdad en las roscas modeladas; las «Para el taller» no tienen hélice y siguen con su "
              "halo. Solo cambia lo que ves: lo que se exporta lo decide cada agujero.",
              [("forms", "Para el taller o Modelada: en la tarjeta de cada agujero"),
               ("forms", "Lo mismo, a mano: «Roscas» en la barra de debajo de la pieza")]),
    "account": ("Cuenta", "La licencia funciona 7 días sin conexión y se comprueba sola cada 6 horas. La cuenta "
                "PhootFlow sirve para compartir, trabajar en equipo y entrar sin clave; no hace falta para editar. "
                "La contraseña, el doble factor y la baja se gestionan en la web de tu cuenta.", []),
    "modules": ("Módulos y espacios", "Los espacios que añades salen primero en el selector de arriba. Un perfil o una "
                "regla nunca abre lo que tu licencia no incluye.",
                [("events", "¿Cómo editar esta sesión?")]),
    "keys": ("Atajos", "Las teclas salen del registro común: son las mismas de Ctrl+K y de la ayuda de cada módulo. "
             "Doble clic en una acción para cambiar su tecla; «Nuevo…» crea un perfil propio. Las del lienzo "
             "(Supr, flechas) y las de todo PhootFlow siguen fijas.", []),
}

LEGEND = ("antes en ⚙ de Events", "NUEVO")


# ------------------------------------------------------------------ búsqueda
def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def matches(query: str, *texts: str) -> bool:
    """Todas las palabras de la búsqueda están en alguno de los textos (sin tildes ni mayúsculas)."""
    words = normalize(query).split()
    if not words:
        return False
    hay = " ".join(normalize(t) for t in texts)
    return all(w in hay for w in words)


# ------------------------------------------------------------------ preferencias sin casa (ajustes.json)
DEFAULT_PREFS = {"history": {"per_file_mb": 250, "total_gb": 5}}
HISTORY_PER_FILE = (50, 100, 250, 500, 1000)       # MB
HISTORY_TOTAL = (1, 2, 5, 10, 20, 50)               # GB


def prefs_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, FILE)


def load_prefs(cfg_dir: str) -> dict:
    """Lo guardado sobre los valores por defecto; un archivo dañado se aparta y vale lo de fábrica."""
    out = json.loads(json.dumps(DEFAULT_PREFS))
    path = prefs_path(cfg_dir)
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return out
    except (OSError, ValueError):
        try:
            os.replace(path, path + ".dañado")
        except OSError:
            pass
        return out
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k].update(v)
            else:
                out[k] = v
    return out


def save_prefs(cfg_dir: str, prefs: dict) -> None:
    os.makedirs(cfg_dir, exist_ok=True)
    path = prefs_path(cfg_dir)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def set_pref(cfg_dir: str, group: str, key: str, value) -> dict:
    p = load_prefs(cfg_dir)
    p.setdefault(group, {})[key] = value
    save_prefs(cfg_dir, p)
    return p


def versions_usage(cfg_dir: str) -> int:
    """Bytes de las carpetas `versiones` de los módulos (dos niveles bajo la carpeta de datos)."""
    total = 0
    if not os.path.isdir(cfg_dir):
        return 0
    for root, dirs, files in os.walk(cfg_dir):
        depth = os.path.relpath(root, cfg_dir).count(os.sep)
        if os.path.basename(root) == "versiones":
            for r2, _d2, f2 in os.walk(root):
                for n in f2:
                    try:
                        total += os.path.getsize(os.path.join(r2, n))
                    except OSError:
                        pass
            dirs[:] = []
        elif depth >= 2:
            dirs[:] = []
    return total


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return (f"{n:.0f} {unit}" if unit in ("B", "KB") or n >= 100 else f"{n:.1f} {unit}").replace(".", ",")
        n /= 1024
    return ""


# ------------------------------------------------------------------ almacenamiento (reglas globales)
def _global_rule(cfg: dict) -> dict | None:
    for r in cfg.get("rules", []):
        if r.get("level") == "global" and r.get("category", "*") == "*":
            return r
    return None


def keep_local(cfg: dict) -> str:
    import storage.config as SC
    return SC.resolve(cfg, "*").get("keep_local", SC.DEFAULTS["keep_local"])


def set_global(cfg: dict, **fields) -> dict:
    """Cambia campos de la regla global (todo PhootFlow); la crea si no la hay."""
    import storage.config as SC
    r = _global_rule(cfg)
    if r is None:
        return SC.add_rule(cfg, "global", "", "*", **fields)
    r.update({k: v for k, v in fields.items() if k in SC.FIELDS})
    return r


def projects_account(cfg: dict) -> str | None:
    import storage.config as SC
    return SC.resolve(cfg, "*").get("account")


def account_choices(cfg: dict) -> list[tuple[str | None, str]]:
    """(id de cuenta o None, texto) para «Proyectos y documentos»."""
    out = [(None, "Este equipo · Documentos")]
    for a in cfg.get("accounts", []):
        out.append((a.get("id"), a.get("label") or a.get("root") or a.get("provider", "")))
    return out


def add_synced(cfg: dict, root: str, label: str = "") -> dict:
    """Una carpeta sincronizada como cuenta (sin repetir la misma carpeta)."""
    import storage.config as SC
    for a in cfg.get("accounts", []):
        if os.path.normcase(os.path.abspath(a.get("root") or "")) == os.path.normcase(os.path.abspath(root)):
            return a
    return SC.add_account(cfg, "synced", root, label or os.path.basename(root.rstrip("\\/")) or root)


# ------------------------------------------------------------------ tableta
CURVE_STEPS = ("Muy suave", "Suave", "Normal", "Firme", "Muy firme")


def curve_points(amount: float) -> tuple[tuple, tuple]:
    """0 = muy suave (poca presión da trazo grueso), 0,5 = lineal, 1 = muy firme. Puntos de control de la Bézier."""
    a = min(1.0, max(0.0, float(amount)))
    soft = ((0.1, 0.45), (0.5, 0.95))
    lin = ((0.25, 0.25), (0.75, 0.75))
    firm = ((0.5, 0.05), (0.9, 0.55))
    lo, hi, t = (soft, lin, a / 0.5) if a <= 0.5 else (lin, firm, (a - 0.5) / 0.5)
    mix = lambda p, q: (round(p[0] + (q[0] - p[0]) * t, 4), round(p[1] + (q[1] - p[1]) * t, 4))
    return mix(lo[0], hi[0]), mix(lo[1], hi[1])


def curve_amount(c1, c2) -> float:
    """Lo contrario de `curve_points` (aproximado por el primer punto de control)."""
    best, err = 0.5, 9.0
    for i in range(101):
        a = i / 100
        p1, p2 = curve_points(a)
        e = abs(p1[0] - c1[0]) + abs(p1[1] - c1[1]) + abs(p2[0] - c2[0]) + abs(p2[1] - c2[1])
        if e < err:
            best, err = a, e
    return best


def curve_label(amount: float) -> str:
    return CURVE_STEPS[min(len(CURVE_STEPS) - 1, int(round(amount * (len(CURVE_STEPS) - 1))))]


def pens(cfg_dir: str):
    """(DeviceStore, [perfiles de lápiz]) de los lápices que PhootFlow ya conoce."""
    from draw.input import DeviceStore
    st = DeviceStore(cfg_dir)
    return st, [p for p in st.profiles.values() if p.kind == "pen"]


def apply_tablet(cfg_dir: str, amount: float | None = None, threshold: float | None = None,
                 eraser: str | None = None) -> int:
    """Aplica la curva, el umbral o el borrador a todos los lápices conocidos. Devuelve cuántos."""
    from draw.input import ERASER_MODES, PressureCurve
    st, ps = pens(cfg_dir)
    for p in ps:
        if amount is not None:
            p.curve = PressureCurve(*curve_points(amount))
        if threshold is not None:
            p.threshold = min(0.5, max(0.0, float(threshold)))
        if eraser is not None and eraser in ERASER_MODES:
            p.eraser = eraser
    if ps:
        st.save()
    return len(ps)


# ------------------------------------------------------------------ modelos de IA
@dataclass(frozen=True)
class Model:
    id: str
    name: str
    mb: float
    kind: str = "download"   # bundled (viene con PhootFlow) · download · faces (con «Reconocer caras»)
    files: tuple = ()        # rutas relativas a la carpeta de modelos


MODELS = (
    Model("yunet", "Caras (YuNet)", 0.3, "bundled"),
    Model("yolox", "Personas y pelota (YOLOX-tiny)", 20, files=("yolox_tiny.onnx",)),
    Model("upscale", "Mejorar con IA (Real-ESRGAN)", 5, files=("real_esrgan_general_x4v3",)),
    Model("gfpgan", "Restaurar caras (GFPGAN 1.4)", 340, files=("gfpgan_1.4",)),
    Model("isnet", "Recortar productos (IS-Net)", 179, files=("isnet-general-use.onnx",)),
    Model("lama", "Borrar con IA (LaMa)", 208, files=("lama_fp32.onnx",)),
    Model("selfie", "Personas y partes (MediaPipe)", 16, files=("selfie_multiclass_256x256.tflite",)),
    Model("eyes", "Ojos y expresión (MediaPipe)", 3.6, files=("face_landmarker.task",)),
    Model("clip", "Tipo de escena (CLIP)", 89, files=("clip-vit-b32-vision-quantized.onnx",)),
    Model("sface", "Reconocer caras (SFace)", 39, "faces", files=("face_recognition_sface_2021dec.onnx",)),
)


def models_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "modelos")


def _size(path: str) -> int:
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for r, _d, fs in os.walk(path):
        for n in fs:
            try:
                total += os.path.getsize(os.path.join(r, n))
            except OSError:
                pass
    return total


def model_paths(m: Model, cfg_dir: str) -> list[str]:
    return [os.path.join(models_dir(cfg_dir), f) for f in m.files]


def model_state(m: Model, cfg_dir: str, faces_on: bool = False) -> tuple[str, int]:
    """(estado, bytes en disco). Estados: incluido, descargado, no descargado, apagado."""
    if m.kind == "bundled":
        return "incluido", 0
    paths = [p for p in model_paths(m, cfg_dir) if os.path.exists(p)]
    size = sum(_size(p) for p in paths)
    ok = bool(paths) and size > 100_000
    if m.kind == "faces" and not faces_on:
        return ("descargado" if ok else "apagado"), size
    return ("descargado" if ok else "no descargado"), size


def model_rows(cfg_dir: str, faces_on: bool = False) -> list[dict]:
    out = []
    for m in MODELS:
        st, size = model_state(m, cfg_dir, faces_on)
        out.append({"id": m.id, "name": m.name, "mb": m.mb, "state": st, "bytes": size, "kind": m.kind})
    return out


def models_total(cfg_dir: str) -> int:
    return sum(r["bytes"] for r in model_rows(cfg_dir))


def ensure_model(mid: str, cfg_dir: str, progress=None) -> str:
    """Descarga un modelo con la función de siempre de su módulo (comprueba su SHA-256)."""
    d = models_dir(cfg_dir)
    os.makedirs(d, exist_ok=True)
    if mid == "yolox":
        import smartcrop as SC
        return SC.ensure_model(d, progress)
    if mid == "upscale":
        import fx_engine as FX
        FX.configure(d)
        return FX.ensure_upscaler(progress)
    if mid == "gfpgan":
        import fx_engine as FX
        FX.configure(d)
        return FX.ensure_face_model(progress)
    if mid == "isnet":
        import product.cutout as PC
        PC.configure(d)
        return PC.ensure_model(progress)
    if mid == "lama":
        import edits_engine as EE
        return EE.ensure_lama(progress)
    if mid == "selfie":
        import masks as M
        return M.ensure_model(d)
    if mid == "eyes":
        import eyes
        return eyes.ensure_model(d)
    if mid == "clip":
        import scene_ai
        return scene_ai.ensure_model(d, progress)
    if mid == "sface":
        import people
        return people.ensure_model(d, progress)
    raise ValueError(f"Este modelo no se descarga: {mid}")


def remove_model(mid: str, cfg_dir: str, trash=None) -> list[str]:
    """Manda a la Papelera los archivos de un modelo descargado. Devuelve lo que mandó."""
    m = next((x for x in MODELS if x.id == mid), None)
    if m is None or m.kind == "bundled":
        return []
    paths = [p for p in model_paths(m, cfg_dir) if os.path.exists(p)]
    if paths:
        if trash is None:
            import engine as E
            trash = E.send_to_trash
        trash(paths)
    return paths


# ------------------------------------------------------------------ atajos
ENV_NAMES = {"shell": "PhootFlow", "events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics",
             "vector": "Vector", "flow": "Flow", "fashion": "Fashion", "render": "Render", "forms": "Forms", "sculpt": "Sculpt", "video": "Video", "music": "Compose", "library": "Library"}


def key_rows(query: str = "", env: str = "") -> list[dict]:
    """Acciones con teclas del registro común: {env, módulo, nombre, teclas}. Sin gestos de ratón."""
    from actions import registry as AR
    out = []
    for a in AR.actions(env or None):
        if not a.keys or a.kind == "gesture":
            continue
        if query and not matches(query, a.name, a.keywords, " ".join(a.keys), ENV_NAMES.get(a.env, a.env)):
            continue
        out.append({"env": a.env, "module": ENV_NAMES.get(a.env, a.env), "name": a.name, "keys": " · ".join(a.keys),
                    "id": a.id})
    return out


def key_envs() -> list[str]:
    from actions import registry as AR
    return [e for e in AR.envs() if any(a.keys for a in AR.actions(e))]

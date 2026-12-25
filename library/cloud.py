"""Lo que enseña LIBRARY sobre dónde está cada archivo (sin Qt; lámina LibraryNube aprobada, D-342).

Solo lee `storage.status` (nunca el registro ni la cola directamente) y prepara los datos de las tres pantallas:
1 · Dónde está cada archivo (recuentos, estado de cada ficha, la ficha de la derecha), 2 · Liberar espacio y traer
(qué se puede quitar, qué se queda y por qué) y 3 · Conflicto (`storage.conflicts`). Nada de aquí toca archivos.

Solo se ve con almacenamiento en uso (`active`: alguna regla elige el modo híbrido o el de caché): sin eso,
LIBRARY es la de siempre.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

# los siete estados de `storage.status`, con las palabras de la lámina, el icono y el color de `theme.py`
STATES = ("both", "local", "cloud", "upload", "download", "conflict", "missing")
WORDS = {"both": "Aquí y en la nube", "local": "Solo aquí", "cloud": "Solo en la nube", "upload": "Subiendo",
         "download": "Bajando", "conflict": "Conflicto", "missing": "No encontrado"}
ICONS = {"both": "cloud", "local": "monitor", "cloud": "cloud", "upload": "cloud_up", "download": "cloud_down",
         "conflict": "warn", "missing": "file_off"}
TONE = {"both": "ok", "local": "muted", "cloud": "info", "upload": "info", "download": "info", "conflict": "warn",
        "missing": "error"}
FILTERS = (("all", "Todos", None), ("here", "Aquí", ("both", "local", "upload")),
           ("cloud", "Solo en la nube", ("cloud",)), ("conflict", "Con conflicto", ("conflict",)),
           ("missing", "No encontrados", ("missing",)))
CATEGORY_GROUP = {"deliveries": "Fotos de la entrega", "exports": "Lo exportado", "photos.edited": "Fotos editadas",
                  "projects": "Documentos de los módulos", "designs": "Diseños", "vectors": "Dibujos",
                  "documents": "Documentos", "videos": "Vídeos", "production": "Archivos de producción",
                  "resources": "Recursos", "presets": "Ajustes guardados"}
KEPT = {"original": "Un original nunca se quita de este equipo desde aquí.",
        "unsynced": "La nube no tiene esta versión: primero hay que subirla.",
        "conflict": "Decide antes qué versión vale.",
        "mode": "Esta carpeta no trabaja en modo híbrido: no se libera espacio.",
        "busy": "Hay un trabajo en marcha con ellos."}
TRASH_TITLE = "Van a la Papelera de Windows, no se borran."
TRASH_TEXT = ("El espacio queda libre del todo cuando la vacíes. Justo antes de quitar cada archivo se comprueba "
              "otra vez que la nube tiene uno igual.")
BRING_TEXT = "Vuelven a su carpeta. Si allí ya hay otro distinto, se guarda al lado como «(de la nube)»."
CLOUD_ONLY_NOTE = "Las que solo están en la nube se ven con su miniatura. Al abrir una, primero se trae."
MISSING_TEXT = "Puede que hayas movido la carpeta o que el disco no esté conectado."
JOB_TEXT = "Va por detrás: puedes seguir trabajando. Si se corta internet, sigue luego por donde iba."
NO_DATE = "PhootFlow no mezcla las dos versiones ni elige por la fecha: la más nueva no siempre es la buena."
CHOICES = (("both", "Quedarme con las dos", "La otra se guarda al lado, con otro nombre. No se pierde nada."),
           ("local", "Vale la de este equipo", "La de la nube pasa a «Versiones anteriores»."),
           ("cloud", "Vale la de la nube", "La de este equipo se guarda antes como versión anterior."))
RECOVER_TITLE = "Elijas lo que elijas, la otra se puede recuperar."
RECOVER_TEXT = "Mientras no decidas, el archivo se puede abrir aquí, y no se libera su espacio."


def active(cfg_dir: str) -> bool:
    """¿Hay almacenamiento en la nube en uso? (lo barato: solo lee almacenamiento.json)."""
    try:
        import storage.hooks as SH
        if SH._wanted(cfg_dir):
            return True
        from storage import config as SC
        from storage import mirror_status as MS
        return MS.on(SC.load(cfg_dir))              # modo Nube (D-437): lo cuenta el espejo
    except Exception:                                # noqa: BLE001
        return False


def size_text(n: int) -> str:
    if n is None or n < 0:
        return "—"
    for unit, k in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= k:
            v = n / k
            s = f"{v:.1f}" if v < 10 else f"{v:.0f}"
            return s.replace(".", ",") + " " + unit
    return f"{n} B"


def count_text(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def word(fs) -> str:
    """La palabra de la ficha: «Subiendo · 62 %»."""
    w = WORDS.get(fs.state, fs.state)
    if fs.state in ("upload", "download") and fs.progress is not None:
        w += f" · {int(round(fs.progress * 100))} %"
    return w


@dataclass
class Summary:
    counts: dict = field(default_factory=lambda: {s: 0 for s in STATES})
    here_bytes: int = 0
    freeable_bytes: int = 0
    freeable: list = field(default_factory=list)       # rutas que se pueden liberar
    missing: list = field(default_factory=list)


def summarize(statuses: dict) -> Summary:
    """`statuses` = {clave: FileStatus} (de `status_many`)."""
    s = Summary()
    for k, fs in statuses.items():
        s.counts[fs.state] = s.counts.get(fs.state, 0) + 1
        if fs.state in ("both", "local", "upload", "conflict") and fs.size > 0:
            s.here_bytes += fs.size
        if fs.can("free_local"):
            s.freeable_bytes += max(0, fs.size)
            s.freeable.append(fs.local_path or k)
        if fs.state == "missing":
            s.missing.append(k)
    return s


def matches(fs, flt: str) -> bool:
    want = dict((k, v) for k, _n, v in FILTERS).get(flt)
    return want is None or fs.state in want


@dataclass
class Group:
    key: str
    label: str
    paths: list = field(default_factory=list)
    bytes: int = 0
    note: str = ""

    @property
    def n(self) -> int:
        return len(self.paths)


def _kept_key(fs) -> str:
    why = fs.actions.get("free_local") or ""
    if fs.state == "conflict":
        return "conflict"
    if fs.role == "original" or "original" in why:
        return "original"
    if "Ya hay un trabajo" in why:
        return "busy"
    if "no se libera" in why:
        return "mode"
    return "unsynced"


def free_plan(statuses: dict) -> tuple[list[Group], list[Group]]:
    """(lo que se puede quitar de aquí, por grupos; lo que se queda, con el motivo). Lo que no ocupa aquí no sale."""
    ok: dict[str, Group] = {}
    kept: dict[str, Group] = {}
    for k, fs in statuses.items():
        if fs.state in ("cloud", "missing", "download"):
            continue
        if fs.can("free_local"):
            key = fs.category or "other"
            g = ok.setdefault(key, Group(key, CATEGORY_GROUP.get(key, "Otros archivos")))
        else:
            key = _kept_key(fs)
            g = kept.setdefault(key, Group(key, "", note=KEPT[key]))
        g.paths.append(fs.local_path or k)
        g.bytes += max(0, fs.size)
    for g in kept.values():
        one = g.n == 1
        g.label = {"original": f"{count_text(g.n)} original{'' if one else 'es'}",
                   "unsynced": f"{count_text(g.n)} archivo{'' if one else 's'} sin subir",
                   "conflict": f"{count_text(g.n)} en conflicto",
                   "mode": f"{count_text(g.n)} en carpetas sin nube",
                   "busy": f"{count_text(g.n)} con un trabajo en marcha"}[g.key]
    order = ["original", "unsynced", "conflict", "mode", "busy"]
    return (sorted(ok.values(), key=lambda g: -g.bytes), sorted(kept.values(), key=lambda g: order.index(g.key)))


def bring_plan(statuses: dict) -> Group:
    g = Group("bring", "")
    for k, fs in statuses.items():
        if fs.can("bring_local"):
            g.paths.append(k)
            g.bytes += max([p.size for p in fs.cloud if p.state == "synced"] or [0])
    g.label = f"{count_text(g.n)} archivo{'' if g.n == 1 else 's'} · {size_text(g.bytes)}"
    return g


def job_text(job: dict, rate_bps: float | None = None) -> str:
    """«Subiendo 6 y bajando 2 · quedan unos 4 min» (con `queue.stats()` o el de un trabajo)."""
    up = job.get("up", 0)
    down = job.get("down", 0)
    parts = []
    if up:
        parts.append(f"Subiendo {up}")
    if down:
        parts.append(("bajando" if parts else "Bajando") + f" {down}")
    text = " y ".join(parts)
    left = job.get("bytes_left", 0)
    if text and rate_bps and left > 0:
        mins = max(1, round(left / rate_bps / 60))
        text += f" · quedan unos {mins} min"
    return text


def queue_counts(stats: dict) -> dict:
    """De `SyncQueue.stats()` → {up, down, bytes_left} de lo pendiente."""
    up = sum(v["files"] for k, v in stats.items() if k in ("upload.queued", "upload.running"))
    down = sum(v["files"] for k, v in stats.items() if k in ("download.queued", "download.running"))
    left = sum(v["bytes"] for k, v in stats.items() if k.endswith((".queued", ".running"))
               and not k.startswith("free_local"))
    return {"up": up, "down": down, "bytes_left": left}


def where_text(fs) -> str:
    """«Google Drive · PhootFlow › Bodas › Marta y Javier» de la primera copia en la nube."""
    p = next((x for x in fs.cloud if x.state == "synced"), None) or (fs.cloud[0] if fs.cloud else None)
    if p is None:
        return ""
    folder = os.path.dirname(p.remote_path.replace("\\", "/")).replace("/", " › ")
    return f"{p.label or 'La nube'} · {folder}" if folder else (p.label or "La nube")


def synced_text(fs) -> str:
    import time
    p = next((x for x in fs.cloud if x.state == "synced" and x.synced_at), None)
    if p is None:
        return ""
    t = time.localtime(p.synced_at)
    return f"Subido el {time.strftime('%d/%m', t)} a las {time.strftime('%H:%M', t)} · {size_text(p.size)}"


def mode_text(fs) -> str:
    return fs.mode_label or ""

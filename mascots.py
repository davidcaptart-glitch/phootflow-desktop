"""Mascotas del asistente como paquetes de datos (sin Qt; 19_AI_API_CONTRACTS §7.1).

Un paquete = una carpeta con `mascota.json` y sus imágenes:
  {id, name, tagline, color, version, still, poses {pose: archivo}, transitions {"a>b": archivo[#rev]},
   states {estado: pose}, badges {estado: distintivo}, expressions {}}
- Una transición sale de la postura en que acaba la pose `a` y llega a la de `b`. No hace falta una por pareja: `route` encadena las
  que haya (Pula se sienta en reposo, habla de pie, saca el ordenador de pie y acaba sentada; D-538).
- Incluidas: `assets/ai/mascotas/<id>/` (D-170: las generadas con Gemini, recortadas a WebP animado de 288 px y
  ≤ 1,6 MB por clip; procedencia en `assets/ai/mascotas/LEEME.md`). Pula completa; DIXI y VALLY solo con idle (D-169).
- Instaladas o propias: `%APPDATA%\\PhootFlow\\ia\\mascotas\\<id>\\`, que mandan por id; un paquete instalado sin
  manifiesto usa el incluido con sus propios archivos.
- Lo que falta tiene respaldo: un estado sin pose → su `idle`; sin idle → la imagen fija (`still`); sin nada, la interfaz
  pinta una inicial con el color de la mascota. Por eso DIXI y VALLY ya funcionan.
- Elegida en QSettings `ai/mascot` (por defecto `pula`); comportamiento en `ai/assistant` (`hidden`, `on_demand`,
  `proactive`)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

KEY = "ai/mascot"
DEFAULT = "pula"
RENAMED = {"malle": "vally"}      # D-169: MALL-E pasa a llamarse VALLY; lo guardado antes se lee con el nombre nuevo
BEHAVIOR_KEY = "ai/assistant"
HIDDEN, ON_DEMAND, PROACTIVE = "hidden", "on_demand", "proactive"
BEHAVIORS = ((HIDDEN, "Oculto", "No se ve"),
             (ON_DEMAND, "A demanda", "Solo cuando lo llamas"),
             (PROACTIVE, "Proactivo", "Sugiere cuando ve algo útil"))
DEFAULT_BEHAVIOR = PROACTIVE   # D-171 B: sugerencias proactivas encendidas por defecto

STATES = ("idle", "listening", "thinking", "working", "suggesting", "waiting_approval", "completed", "error")
POSES = ("idle", "working", "speaking")          # las que pide el contrato a una mascota completa
BADGES = {"listening": "waves", "thinking": "dots", "suggesting": "bulb", "waiting_approval": "hand",
          "completed": "check", "error": "warn"}
MEDIA_EXT = (".webp", ".png", ".gif", ".apng")


def builtin_dir() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "ai", "mascotas")


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "ia", "mascotas")


@dataclass
class Mascot:
    id: str
    name: str
    tagline: str = ""
    color: str = "#F50D8A"
    role: str = ""
    still: str = ""                                   # ruta absoluta o ""
    poses: dict = field(default_factory=dict)         # pose → ruta absoluta (solo las que existen)
    transitions: dict = field(default_factory=dict)   # "a>b" → (ruta absoluta, al revés)
    states: dict = field(default_factory=dict)        # estado → pose
    badges: dict = field(default_factory=dict)
    expressions: dict = field(default_factory=dict)
    origin: str = "incluida"                          # incluida | instalada | propia

    @property
    def complete(self) -> bool:
        """Tiene sus tres poses y se llega de cualquiera a cualquiera sin saltos: si no, «Animaciones en preparación»."""
        return all(p in self.poses for p in POSES) and all(self.route(a, b) for a in POSES for b in POSES if a != b)

    def route(self, a: str, b: str) -> list[str]:
        """Las transiciones («a>c», «c>b») que llevan de una pose a otra, las menos posibles; [] si no se puede."""
        ways, seen = [(a, [])], {a}
        for at, done in ways:
            for t in self.transitions:
                x, y = t.split(">", 1)
                if x == at and y not in seen:
                    if y == b:
                        return done + [t]
                    seen.add(y)
                    ways.append((y, done + [t]))
        return []

    def pose_of(self, state: str) -> str:
        """La pose de un estado (una pose que falta cae en idle)."""
        p = self.states.get(state, "idle")
        return p if p in self.poses else "idle"

    def media(self, pose: str) -> str:
        """El archivo de una pose; sin él, el de idle; sin idle, la imagen fija; sin nada, ""."""
        return self.poses.get(pose) or self.poses.get("idle") or self.still or ""

    def transition(self, a: str, b: str):
        """(ruta, al_revés) del paso de la pose a a la b, o None (se corta directo)."""
        return self.transitions.get(f"{a}>{b}")

    def badge(self, state: str) -> str:
        """El distintivo del estado ("" = ninguno; `working` no lleva: lo dice la pose)."""
        return self.badges.get(state, BADGES.get(state, "")) if state != "working" else ""


def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _file(folder: str, name) -> str:
    """Ruta del archivo dentro del paquete si existe y es una imagen ("" si no). Nunca sale de la carpeta."""
    if not isinstance(name, str) or not name:
        return ""
    name = name.split("#", 1)[0]
    p = os.path.normpath(os.path.join(folder, name))
    if os.path.commonpath([p, os.path.normpath(folder)]) != os.path.normpath(folder):
        return ""
    return p if os.path.splitext(p)[1].lower() in MEDIA_EXT and os.path.isfile(p) else ""


def build(manifest: dict, folder: str, origin: str = "incluida") -> Mascot | None:
    """Un `Mascot` del manifiesto con las rutas de `folder` (solo lo que existe)."""
    mid = str(manifest.get("id") or os.path.basename(folder)).strip().lower()
    if not mid:
        return None
    poses = {k: f for k, v in (manifest.get("poses") or {}).items() if (f := _file(folder, v))}
    trans = {}
    for k, v in (manifest.get("transitions") or {}).items():
        f = _file(folder, v)
        if f and ">" in k:
            trans[k] = (f, isinstance(v, str) and v.endswith("#rev"))
    states = {s: str((manifest.get("states") or {}).get(s, "idle")) for s in STATES}
    badges = {k: str(v) for k, v in (manifest.get("badges") or BADGES).items() if k in STATES and k != "working"}
    return Mascot(id=mid, name=str(manifest.get("name") or mid), tagline=str(manifest.get("tagline") or ""),
                  color=str(manifest.get("color") or "#F50D8A"), role=str(manifest.get("role") or ""),
                  still=_file(folder, manifest.get("still")), poses=poses, transitions=trans, states=states,
                  badges=badges, expressions=dict(manifest.get("expressions") or {}), origin=origin)


def all_mascots(cfg_dir: str = "") -> list[Mascot]:
    """Las incluidas en su orden (Pula, DIXI, VALLY) y luego las propias; una instalada sustituye a la incluida."""
    found: dict[str, Mascot] = {}
    order = []
    base = builtin_dir()
    manifests = {}
    for mid in ("pula", "dixi", "vally") + tuple(sorted(os.listdir(base) if os.path.isdir(base) else ())):
        d = os.path.join(base, mid)
        man = _read(os.path.join(d, "mascota.json"))
        if man is None or mid in found:
            continue
        m = build(man, d)
        if m:
            found[m.id] = m
            manifests[m.id] = man
            order.append(m.id)
    ud = user_dir(cfg_dir) if cfg_dir else ""
    if ud and os.path.isdir(ud):
        for name in sorted(os.listdir(ud)):
            d = os.path.join(ud, name)
            if not os.path.isdir(d):
                continue
            man = _read(os.path.join(d, "mascota.json")) or manifests.get(name.lower())
            if man is None:
                continue
            m = build(man, d, "instalada" if name.lower() in manifests else "propia")
            if m:
                if m.id not in found:
                    order.append(m.id)
                found[m.id] = m
    return [found[i] for i in order]


def get(cfg_dir: str, mid: str) -> Mascot | None:
    """La mascota `mid`, o la de por defecto, o la primera que haya."""
    ms = all_mascots(cfg_dir)
    by = {m.id: m for m in ms}
    mid = str(mid or "").lower()
    return by.get(RENAMED.get(mid, mid)) or by.get(DEFAULT) or (ms[0] if ms else None)


def chosen(settings) -> str:
    try:
        v = str(settings.value(KEY, DEFAULT) or DEFAULT).strip().lower() or DEFAULT
    except Exception:
        return DEFAULT
    return RENAMED.get(v, v)


def choose(settings, mid: str) -> str:
    mid = str(mid or DEFAULT).strip().lower() or DEFAULT
    mid = RENAMED.get(mid, mid)
    try:
        settings.setValue(KEY, mid)
    except Exception:
        pass
    return mid


def behavior(settings) -> str:
    try:
        v = str(settings.value(BEHAVIOR_KEY, DEFAULT_BEHAVIOR) or "").strip().lower()
    except Exception:
        v = ""
    return v if v in {k for k, _n, _d in BEHAVIORS} else DEFAULT_BEHAVIOR


def set_behavior(settings, value: str) -> str:
    v = value if value in {k for k, _n, _d in BEHAVIORS} else DEFAULT_BEHAVIOR
    try:
        settings.setValue(BEHAVIOR_KEY, v)
    except Exception:
        pass
    return v

"""Biblioteca de presets para editar los eventos (sin Qt; D-391, D-398; lámina «Presets para eventos»).

No es otro sistema de color: junta por tipo de evento lo que ya hay —los looks de `engine.COLOR_LOOKS`, los colores de
`night_looks`, los B/N de `engine.BW_STYLES`, los LUT de `luts`— y lo del usuario: sus presets de Studio (donde van también
los traídos de Lightroom), sus LUT, sus estilos aprendidos y sus ajustes de sesión. Aquí solo se guarda lo que ellos no
tienen: favoritos, recientes, para qué evento es cada uno y qué faltó al traerlo (`presets_eventos/biblioteca.json`).

**Un preset puesto es un look.** `Photo.look` y `Settings.look` llevan «preset:<id>#<huella>@<intensidad>» y
`engine.apply_look` lo entiende: vista previa, revisión, exportar, En directo y revision.json funcionan sin saber de
presets. La huella es la del contenido: lo que una sesión usa se copia en `<salida>/.phootflow/presets.json` (`remember`) y
sale igual aunque el preset se cambie o se borre después (`attach`, que llama `engine.load_review`).

**La luz es de EVENTS.** El preset va encima de la foto ya revelada y nunca trae exposición, balance absoluto, ruido, nitidez,
lente, geometría ni recorte (`split`). Las fotos retocadas en Studio o en Edits no pasan por aquí (`put` las deja fuera).

Revelar 26 MP: lo que depende de lo de alrededor (altas luces, sombras, claridad, textura, neblina) es una ganancia suave que
se calcula a `GAIN_PX` y lo demás, una tabla de color como la de un LUT; la viñeta y el grano, al final."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import threading
from dataclasses import dataclass, field

import numpy as np

PREFIX = "preset:"
SUBDIR, INFO_FILE, SESSION_FILE = "presets_eventos", "biblioteca.json", "presets.json"
GAIN_PX, TABLE = 2000, 49
RECENTS = 24

EVENTS = {"boda": "Boda", "comunion": "Comunión", "fiesta": "Fiesta", "discoteca": "Discoteca", "deporte": "Deporte",
          "retrato": "Retrato", "bn": "Blanco y negro"}
_OF_STYLE = {"Boda": "boda", "Cumpleaños / fiesta": "fiesta", "Discoteca / noche": "discoteca", "Deporte": "deporte",
             "Retrato / estudio": "retrato", "Exterior / paisaje": "retrato"}
_PACK_TYPES = {v.lower(): k for k, v in EVENTS.items()}

# lo que ya decide EVENTS en cada foto: nunca viene de un preset
CORRECTION = {"wb_k", "wb_tint", "wb_asshot", "nr_luma", "nr_color", "sharpen", "sharpen_radius", "sharpen_detail",
              "sharpen_mask", "angle", "crop", "crop_ratio", "ws", "cam_look", "rating", "flag", "label", "client", "profile"}
_CORR_PRE = ("persp_", "lens_", "ca_", "ai", "_")
LOCAL = ("highlights", "shadows", "clarity", "texture", "dehaze")
# lo que un preset de Studio puede traer y al lote no se le pone: se dice
_NOT_HERE = (("masks", "las máscaras"), ("flash", "el flash simulado"), ("hl_recover", "recuperar las luces"),
             ("halation", "el halo de las luces"), ("bloom", "el resplandor"), ("chroma_ab", "los bordes de color"),
             ("film_age", "la película caducada"), ("bokeh", "desenfocar el fondo"), ("speed", "el efecto velocidad"),
             ("splash", "el color selectivo"))

# (nombre, para qué, cómo es). Los de siempre de PhootFlow, repartidos por evento
_LOOKS = {"Natural": (tuple(EVENTS)[:-1], "como lo deja EVENTS"), "Cálido": (("boda", "retrato"), "un poco más cálido"),
          "Frío": (("deporte",), "limpio y frío"), "Vivo": (("fiesta", "deporte"), "color y contraste"),
          "Suave": (("boda", "comunion", "retrato"), "claro, poco contraste"), "Mate": (("boda",), "negros suaves"),
          "Cinematográfico": (("retrato", "fiesta"), "sombras frías, piel cálida"),
          "Película": (("boda", "retrato"), "algo desvaído"), "Dorado": (("boda", "comunion"), "dorado, muy cálido"),
          "Noche azul": (("discoteca",), "sombras azules")}
_NIGHT_ALSO = {"Tungsteno cálido": ("fiesta",), "Flash blanco frío": ("fiesta",)}
_LUTS = {"slay/Amber": ("Ámbar", ("fiesta",)), "slay/Fade": ("Lavado", ("boda",)), "slay/Neon": ("Neón", ("discoteca",)),
         "slay/Film": ("Carrete", ("boda", "retrato")), "slay/Portrait": ("Retrato suave", ("retrato", "comunion")),
         "rodaje/alto-contraste": ("Contraste alto", ("deporte",)), "rodaje/calido": ("Tarde cálida", ("fiesta", "boda")),
         "rodaje/cian-suave": ("Cian suave", ("deporte",)), "rodaje/cine": ("Cine", ("retrato",)),
         "rodaje/desvaido": ("Desvaído", ("boda",)), "rodaje/frio": ("Mañana fría", ("deporte",)),
         "rodaje/noche": ("Noche", ("discoteca",)), "rodaje/pastel": ("Pastel", ("comunion",)),
         "rodaje/verde-azulado-naranja": ("Verde azulado y naranja", ("fiesta",)),
         "rodaje/vivo": ("Color vivo", ("deporte", "fiesta")), "rodaje/blanco-y-negro": ("Gris limpio", ("bn",)),
         "rodaje/plata": ("Plata", ("bn",)), "rodaje/sepia": ("Sepia de álbum", ("bn",)),
         "street-monochrome/Eerie": ("Calle inquietante", ("bn",)), "street-monochrome/Flat": ("Calle plana", ("bn",)),
         "street-monochrome/Landscape": ("Calle abierta", ("bn",)), "street-monochrome/Standard": ("Calle", ("bn",))}


# ------------------------------------------------------------------------------------------ contenido de un preset

def split(settings: dict, light: bool = False) -> tuple[dict, list[str]]:
    """(solo el estilo de unos ajustes de Studio, lo que traía y aquí no se aplica). `light`: conservar su «más claro» o
    «más oscuro»."""
    import studio_engine as SE
    out, lost = {}, []
    for k, v in (settings or {}).items():
        if k in CORRECTION or k.startswith(_CORR_PRE) or k not in SE.DEFAULTS or (k == "exposure" and not light):
            continue
        if v != SE.DEFAULTS[k] and v is not None:
            out[k] = copy.deepcopy(v)
    for k, name in _NOT_HERE:
        if out.get(k):
            lost.append(name)
    for k in list(out):
        if k.startswith(("splash", "flash", "bokeh", "speed", "blur_", "halation", "bloom", "glow_", "film_")) or \
                k in ("masks", "hl_recover", "chroma_ab", "grain_mask"):
            del out[k]
    return out, lost


def _studio_id(path: str) -> str:
    """El id de un preset de Studio, por su archivo (Studio cambia los signos que no valen en un nombre)."""
    return "studio:" + os.path.splitext(os.path.basename(path))[0]


def is_mono(spec: dict) -> bool:
    if spec.get("k") == "bw":
        return True
    s = spec.get("s") or {}
    return bool(s.get("bw")) or float(s.get("saturation") or 0) <= -100 or bool(spec.get("mono"))


def signature(spec: dict) -> str:
    return hashlib.sha1(json.dumps({k: v for k, v in spec.items() if k != "name"}, sort_keys=True,
                                   default=str).encode()).hexdigest()[:10]


# ------------------------------------------------------------------------------------------ el look «preset:…»

_SPECS: dict[str, dict] = {}
_COPIES: dict[str, str] = {}          # huella -> copia del .cube en la sesión
_LOCK = threading.RLock()


def is_preset(look) -> bool:
    return isinstance(look, str) and look.startswith(PREFIX)


def make_look(pid: str, spec: dict, pct: float = 100) -> str:
    """El look que se guarda en la foto o en la sesión. «Natural» y los looks de siempre al 100 % siguen con su nombre."""
    pct = int(round(min(max(float(pct), 0), 100)))
    if spec.get("k") == "look" and (pct == 100 or spec["look"] == "Natural"):
        return spec["look"]
    sig = signature(spec)
    with _LOCK:
        _SPECS[sig] = copy.deepcopy(spec)
    return f"{PREFIX}{pid}#{sig}@{pct}"


def parse(look: str) -> tuple[str, str, int]:
    """(id, huella, intensidad)."""
    body = look[len(PREFIX):]
    body, _, pct = body.rpartition("@")
    pid, _, sig = body.rpartition("#")
    try:
        return pid, sig, min(max(int(pct), 0), 100)
    except ValueError:
        return pid, sig, 100


def spec_of(look: str) -> dict | None:
    return _SPECS.get(parse(look)[1]) if is_preset(look) else None


def with_pct(look: str, pct: float) -> str:
    """El mismo preset con otra intensidad."""
    if is_preset(look):
        return look.rpartition("@")[0] + f"@{int(round(min(max(pct, 0), 100)))}"
    return make_look("look:" + look, {"k": "look", "look": look, "name": look}, pct)


def name_of(look: str) -> str:
    if not is_preset(look):
        return look or "Natural"
    return (spec_of(look) or {}).get("name") or parse(look)[0].partition(":")[2]


def label(look: str) -> str:
    """Cómo se dice: «Seda · 80 %»."""
    if not is_preset(look):
        return look or "Natural"
    pct = parse(look)[2]
    return name_of(look) + (f" · {pct} %" if pct < 100 else "")


def look_is_mono(look: str) -> bool:
    """¿Deja la foto en blanco y negro? (se entrega entonces en «Blanco y negro»)."""
    spec = spec_of(look)
    return bool(spec) and is_mono(spec) and parse(look)[2] >= 100


# ------------------------------------------------------------------------------------------ aplicarlo

def zone_of(part: np.ndarray, full: np.ndarray) -> tuple[int, int, int, int] | None:
    """(x, y, ancho, alto de la foto entera) de un trozo que es una vista de `full`: la viñeta y los planos necesitan
    saber dónde caen. None si no es un trozo suyo."""
    a, b = part.__array_interface__["data"][0], full.__array_interface__["data"][0]
    row, px = full.strides[0], full.strides[1]
    y, rest = divmod(a - b, row)
    if part.strides[:2] != full.strides[:2] or not 0 <= y < full.shape[0] or rest % px:
        return None
    return int(rest // px), int(y), full.shape[1], full.shape[0]


def apply(rgb: np.ndarray, look: str, zone=None, seed: int = 0) -> np.ndarray:
    """La foto revelada por EVENTS (sRGB 0..1) con el preset encima. Uno que ya no se encuentra no cambia nada."""
    spec, pct = spec_of(look), parse(look)[2]
    if not spec or pct <= 0:
        return rgb
    return apply_spec(rgb, spec, pct, zone, seed)


def apply_spec(rgb: np.ndarray, spec: dict, pct: float = 100, zone=None, seed: int = 0) -> np.ndarray:
    import engine as E
    import luts as L
    k = min(max(float(pct), 0), 100) / 100
    if k <= 0:
        return rgb
    src = np.clip(rgb, 0, 1).astype(np.float32, copy=False)
    kind = spec.get("k")
    if kind == "look":
        out = E.apply_look(src, spec["look"])
    elif kind == "bw":
        out = E.bw_editorial(src, seed=seed, style=spec["style"])
    elif kind == "lut":
        path = spec["path"]
        if not L.is_builtin(path) and not os.path.exists(path):
            path = _COPIES.get(signature(spec), "")
        if not path:
            return rgb
        return L.apply(src, path, k)
    else:
        out = _studio(src, spec.get("s") or {}, zone, seed)
    if k < 1:
        out = src + (out - src) * k
    return np.clip(out, 0, 1).astype(np.float32, copy=False)


def _studio(y: np.ndarray, style: dict, zone, seed: int) -> np.ndarray:
    import engine as E
    import luts as L
    import night_fx as NF
    import studio_engine as SE
    s = SE.mono_settings(dict(SE.DEFAULTS, sharpen=0, nr_color=0, nr_luma=0, **style))
    h, w = y.shape[:2]
    if any(s[k] for k in LOCAL):
        y = _local(y, s, max(zone[2:]) if zone else max(h, w))
    y = L.apply(y, _table(s), 1.0)
    if s["lut"]:
        try:
            y = L.apply(y, s["lut"], s["lut_strength"] / 100)
        except (OSError, ValueError):
            pass
    if s["bw"]:
        y = E.bw_editorial(y, seed=seed, style=s["bw_style"])
    if s["vignette"]:
        x0, y0, fw, fh = zone or (0, 0, w, h)
        only = dict(SE.DEFAULTS, vignette=s["vignette"], grain=0)
        y = np.concatenate([SE.effects_stage(y[a:a + 1024], only, zone=(x0, y0 + a, fw, fh))
                            for a in range(0, h, 1024)])
    if s["grain"]:
        y = NF.grain_stage(y, s, seed)
    return y


def _local(y: np.ndarray, s: dict, ppl: float) -> np.ndarray:
    """Altas luces, sombras, claridad, textura y neblina, como `studio_engine.tone_stage`: su ganancia se mide en
    pequeño (es suave: esos planos no llevan detalle fino) y se pone a la foto entera por franjas."""
    import cv2
    import studio_engine as SE
    h, w = y.shape[:2]
    f = min(1.0, GAIN_PX / max(h, w))
    small = cv2.resize(y, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else y
    lin = SE._lin(small).astype(np.float32)
    only = dict(SE.DEFAULTS, sharpen=0, nr_color=0, nr_luma=0, **{k: s[k] for k in LOCAL})
    out = SE.tone_stage(lin, only, ppl * f, 1.0, True)
    if s["dehaze"]:                      # la neblina no es solo luz: una ganancia por canal
        gain = np.clip((out + 1e-3) / (lin + 1e-3), 0, 16).astype(np.float32)
    else:
        lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
        gain = np.clip((out @ lum + 1e-4) / (lin @ lum + 1e-4), 0, 16).astype(np.float32)[..., None]
    res = np.empty_like(y)
    gh = gain.shape[0]
    for a in range(0, h, 512):
        b = min(h, a + 512)
        if f < 1:                        # la franja de la ganancia que le toca, con el mismo centrado que cv2.resize
            m = np.array([[w / gain.shape[1], 0, 0.5 * w / gain.shape[1] - 0.5],
                          [0, h / gh, 0.5 * h / gh - 0.5 - a]], np.float64)
            g = cv2.warpAffine(gain, m, (w, b - a), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            g = g if g.ndim == 3 else g[..., None]
        else:
            g = gain[a:b]
        res[a:b] = SE._srgb(np.clip(SE._lin(y[a:b]) * g, 0, 1))
    return res


def _table(s: dict) -> str:
    """Lo que cada color cambia por sí solo (balance relativo, calibración, contraste, color, gradación, curvas), como
    tabla de `luts` con su caché. Devuelve su nombre."""
    import luts as L
    import studio_engine as SE
    own = {k: v for k, v in s.items() if k not in LOCAL and k not in ("vignette", "lut", "lut_strength", "bw", "bw_style",
                                                                      "masks") and not k.startswith("grain")}
    name = "@preset/" + hashlib.sha1(json.dumps(own, sort_keys=True, default=str).encode()).hexdigest()[:16]
    with L._LOCK:
        if name in L._CACHE:
            return name
    g = np.arange(TABLE, dtype=np.float32) / (TABLE - 1)
    b, gr, r = np.meshgrid(g, g, g, indexing="ij")
    grid = np.stack([r, gr, b], -1).reshape(TABLE * TABLE, TABLE, 3)
    t = dict(SE.DEFAULTS, sharpen=0, nr_color=0, nr_luma=0, **{k: v for k, v in own.items()
                                                              if k not in ("sharpen", "nr_color", "nr_luma")})
    for k in LOCAL:
        t[k] = 0
    out = SE.color_stage(SE.tone_stage(SE._lin(grid).astype(np.float32), t, display=True), t)
    L.put_table(name, out.reshape(TABLE, TABLE, TABLE, 3))
    return name


# ------------------------------------------------------------------------------------------ lo que usa cada sesión

def _write(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(work_dir: str, looks) -> None:
    """Copia en la sesión los presets que usa (solo añade)."""
    path = os.path.join(work_dir, SESSION_FILE)
    have = _read(path)
    new = {}
    for look in looks:
        spec = spec_of(look) if is_preset(look) else None
        sig = parse(look)[1] if spec else ""
        if spec and sig not in have:
            new[sig] = spec
            if spec.get("k") == "lut" and not spec["path"].startswith("@") and os.path.exists(spec["path"]):
                dest = os.path.join(work_dir, "presets", sig + ".cube")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copyfile(spec["path"], dest)
                _COPIES[sig] = dest
    if new:
        _write(path, dict(have, **new))


def keep(cfg_dir: str, look: str) -> None:
    """Lo que llevan los ajustes de este equipo (los últimos usados, un perfil): su copia, como en las sesiones."""
    if is_preset(look):
        remember(os.path.join(cfg_dir, SUBDIR), [look])


def attach(work_dir: str) -> int:
    """Lee los presets que usa una sesión: a partir de aquí sus looks se entienden."""
    rows = _read(os.path.join(work_dir, SESSION_FILE))
    n = 0
    with _LOCK:
        for sig, spec in rows.items():
            if isinstance(spec, dict) and spec.get("k") and signature(spec) == sig:
                _SPECS[sig] = spec
                c = os.path.join(work_dir, "presets", sig + ".cube")
                if os.path.exists(c):
                    _COPIES[sig] = c
                n += 1
    return n


# ------------------------------------------------------------------------------------------ la biblioteca

@dataclass
class Preset:
    id: str
    name: str
    kind: str                       # look | night | bw | lut | studio | pack | style | session
    events: tuple = ()
    desc: str = ""
    spec: dict | None = None        # None: no es solo color (estilo aprendido, ajustes de sesión)
    mine: bool = False
    origin: str = ""                # «Traído de Lightroom», «Guardado por ti»…
    folder: str = ""
    missing: tuple = ()
    data: dict = field(default_factory=dict)

    @property
    def mono(self) -> bool:
        return bool(self.spec) and is_mono(self.spec)

    def look(self, pct: float = 100) -> str:
        if not self.spec:
            raise ValueError(f"«{self.name}» no es un preset de color")
        return make_look(self.id, dict(self.spec, name=self.name), pct)


@dataclass
class Incoming:
    """Un archivo que se quiere traer, antes de traerlo."""
    path: str
    name: str
    state: str                      # full | partial | color | bad
    missing: tuple = ()
    own_light: bool = False         # traía su «más claro» o «más oscuro»
    spec: dict | None = None
    settings: dict = field(default_factory=dict)
    why: str = ""


def _norm(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def event_of_style(style_name: str) -> str:
    return _OF_STYLE.get(style_name or "", "")


class Library:
    def __init__(self, cfg_dir: str):
        self.cfg = cfg_dir
        self.dir = os.path.join(cfg_dir, SUBDIR)
        self.info = _read(os.path.join(self.dir, INFO_FILE))
        for k, t in (("favorites", list), ("recents", list), ("info", dict)):
            if not isinstance(self.info.get(k), t):
                self.info[k] = t()
        self._all: list[Preset] | None = None
        attach(self.dir)

    def _save(self) -> None:
        _write(os.path.join(self.dir, INFO_FILE), self.info)

    def reload(self) -> None:
        self._all = None

    # -- leer
    def all(self) -> list[Preset]:
        if self._all is None:
            self._all = self._packs() + _builtin() + self._mine()
            for p in self._all:            # un look guardado en otra sesión o en un perfil se entiende también aquí
                if p.spec:
                    with _LOCK:
                        _SPECS.setdefault(signature(p.spec), dict(p.spec, name=p.name))
        return self._all

    def _packs(self) -> list[Preset]:
        out = []
        try:
            files = sorted(f for f in os.listdir(self.dir) if f.endswith(".json") and f != INFO_FILE)
        except OSError:
            return out
        for f in files:
            for r in _read(os.path.join(self.dir, f)).get("presets") or []:
                if not isinstance(r, dict) or not r.get("nombre") or not isinstance(r.get("estilo"), dict):
                    continue
                s, lost = split(dict(r["estilo"], **({"bw": True, "bw_style": "Del preset"}
                                                     if r.get("blanco_y_negro") else {})))
                ev = _PACK_TYPES.get(str(r.get("tipo", "")).lower(), "")
                out.append(Preset(f"pack:{f[:-5]}/{r['nombre']}", r["nombre"], "pack", (ev,) if ev else (),
                                  r.get("descripcion", "") or describe(s), {"k": "studio", "s": s}, missing=tuple(lost)))
        return out

    def _mine(self) -> list[Preset]:
        import luts as L
        import session_presets as SP
        import studio_engine as SE
        import styles as ST
        out = []

        def add(pid, name, kind, spec, origin, desc="", missing=(), data=None):
            i = self.info["info"].get(pid) or {}
            ev = tuple(e for e in i.get("events") or () if e in EVENTS)
            if spec and is_mono(spec) and "bn" not in ev:
                ev += ("bn",)
            out.append(Preset(pid, name, kind, ev, i.get("desc") or desc, spec, True, i.get("origin") or origin,
                              i.get("folder", ""), tuple(i.get("missing") or missing), data or {}))

        for name, s in SE.list_presets(self.cfg).items():
            if isinstance(s, dict):
                pid = "studio:" + name
                st, lost = split(s, bool((self.info["info"].get(pid) or {}).get("light")))
                add(pid, name, "studio", {"k": "studio", "s": st}, "Guardado por ti", describe(st), lost)
        base = os.path.join(self.cfg, "luts")
        for d in sorted(os.listdir(base)) if os.path.isdir(base) else ():
            for f in sorted(os.listdir(os.path.join(base, d))) if os.path.isdir(os.path.join(base, d)) else ():
                if f.lower().endswith(".cube"):
                    p = os.path.join(base, d, f)
                    ev = event_of_style(next((k for k in ST.PRESETS if L.folder_name(k) == d), ""))
                    add(f"lut:{d}/{f}", f[:-5], "lut", {"k": "lut", "path": p}, "De un archivo .cube", "solo color")
                    if ev and not out[-1].events:
                        out[-1].events = (ev,)
        for name, sty in ST.learned(self.cfg).items():
            add("style:" + name, name.partition(": ")[2] or name, "style", None, "Aprendido de tus fotos",
                "tu estilo, para toda la sesión", data=sty)
            ev = event_of_style(sty.get("_base", ""))
            if ev and not out[-1].events:
                out[-1].events = (ev,)
        for name, v in SP.user_presets(self.cfg).items():
            add("session:" + name, name, "session", None, "Color y entrega", SP.describe(v), data=v)
        return out

    def get(self, pid: str) -> Preset | None:
        return next((p for p in self.all() if p.id == pid), None)

    def by_event(self, event: str) -> list[Preset]:
        return [p for p in self.all() if event in p.events]

    def mine(self, event: str = "") -> list[Preset]:
        return [p for p in self.all() if p.mine and (not event or event in p.events)]

    def favorites(self) -> list[Preset]:
        return [p for i in self.info["favorites"] if (p := self.get(i))]

    def recents(self) -> list[Preset]:
        return [p for i in self.info["recents"] if (p := self.get(i))]

    def for_session(self, event: str, n: int = 6) -> list[Preset]:
        """Los que más encajan con esta sesión: de su tipo, primero los favoritos, los que usas y los tuyos."""
        fav, rec = self.info["favorites"], self.info["recents"]
        pool = [p for p in (self.by_event(event) if event else self.favorites() + self.recents()) if p.id != "look:Natural"]
        pool = list({p.id: p for p in pool}.values())
        pool.sort(key=lambda p: (p.id not in fav, rec.index(p.id) if p.id in rec else RECENTS, not p.mine))
        return pool[:n]

    def search(self, text: str) -> list[Preset]:
        words = _norm(text).split()
        hay = lambda p: _norm(" ".join([p.name, p.desc, p.origin, p.folder] + [EVENTS[e] for e in p.events]))  # noqa: E731
        return [p for p in self.all() if all(w in hay(p) for w in words)] if words else self.all()

    def counts(self, event: str = "") -> dict[str, int]:
        out = {"session": len(self.for_session(event)), "favorites": len(self.favorites()),
               "recents": len(self.recents()), "mine": len(self.mine())}
        out.update({e: len(self.by_event(e)) for e in EVENTS})
        return out

    # -- decidir
    def is_favorite(self, pid: str) -> bool:
        return pid in self.info["favorites"]

    def set_favorite(self, pid: str, on: bool) -> None:
        f = self.info["favorites"]
        if on and pid not in f:
            f.append(pid)
        elif not on and pid in f:
            f.remove(pid)
        self._save()

    def note_used(self, pid: str) -> None:
        r = [i for i in self.info["recents"] if i != pid]
        self.info["recents"] = [pid] + r[:RECENTS - 1]
        self._save()

    def set_events(self, pid: str, events) -> None:
        self._note(pid, events=[e for e in events if e in EVENTS])

    def _note(self, pid: str, **kw) -> None:
        self.info["info"][pid] = dict(self.info["info"].get(pid) or {}, **kw)
        self._save()
        self.reload()

    def _move(self, old: str, new: str) -> None:
        i = self.info["info"]
        if old in i:
            i[new] = i.pop(old)
        for k in ("favorites", "recents"):
            self.info[k] = [new if x == old else x for x in self.info[k]]
        self._save()
        self.reload()

    def _editable(self, pid: str) -> Preset:
        p = self.get(pid)
        if not p or p.kind != "studio":
            raise ValueError("Este no se puede cambiar aquí")
        return p

    def rename(self, pid: str, name: str) -> str:
        import studio_engine as SE
        p = self._editable(pid)
        new = _studio_id(SE._preset_file(self.cfg, SE.rename_preset(self.cfg, p.name, name)))
        if new != pid:
            self._move(pid, new)
        return new

    def duplicate(self, pid: str) -> str:
        """Una copia tuya de cualquier preset de Studio o del lote de PhootFlow."""
        import studio_engine as SE
        p = self.get(pid)
        if not p or not p.spec or p.spec["k"] != "studio":
            raise ValueError("Este no se puede duplicar")
        full = SE.list_presets(self.cfg).get(p.name) if p.kind == "studio" else None
        name = SE.preset_name_free(self.cfg, p.name + " (copia)")
        new = _studio_id(SE.save_preset(self.cfg, name, full or p.spec["s"], full=False))
        self._note(new, events=list(p.events), desc=p.desc, folder=p.folder, missing=list(p.missing),
                   light=bool((self.info["info"].get(pid) or {}).get("light")))
        return new

    def delete(self, pid: str) -> None:
        """A la Papelera. Las sesiones que lo usan siguen igual (tienen su copia)."""
        import studio_engine as SE
        import trash
        p = self.get(pid)
        if p and p.kind == "lut" and p.mine:
            trash.remove(p.spec["path"])
        else:
            SE.delete_preset(self.cfg, self._editable(pid).name)
        self.info["info"].pop(pid, None)
        for k in ("favorites", "recents"):
            self.info[k] = [x for x in self.info[k] if x != pid]
        self._save()
        self.reload()

    def export(self, pid: str, dest: str) -> None:
        import studio_engine as SE
        p = self.get(pid)
        if p and p.kind == "lut" and p.mine:
            shutil.copyfile(p.spec["path"], dest)
        else:
            SE.export_preset(self.cfg, self._editable(pid).name, dest)

    def create(self, name: str, settings: dict, events=()) -> str:
        """Guarda como preset cómo ha quedado una foto retocada en Studio."""
        import studio_engine as SE
        name = SE.preset_name_free(self.cfg, name.strip() or "Mi preset")
        light = ("temp", "tint")                    # la luz de esa foto, no el estilo
        pid = _studio_id(SE.save_preset(self.cfg, name, {k: v for k, v in settings.items() if k not in light}))
        self._note(pid, events=[e for e in events if e in EVENTS])
        return pid

    # -- traer
    def bring(self, items: list[Incoming], events=(), folder: str = "", strip_light: bool = True) -> list[str]:
        """Guarda una copia de lo que se puede leer. Los archivos de partida no se tocan."""
        import luts as L
        import studio_engine as SE
        out = []
        ev = [e for e in events if e in EVENTS]
        for it in items:
            if it.state == "bad":
                continue
            if it.settings.get("presets"):
                name = re.sub(r"[^\w\- ]", "_", it.name) or "lote"
                _write(os.path.join(self.dir, name + ".json"), it.settings)
                out.append("pack:" + name)
                self.reload()
                continue
            if it.spec["k"] == "lut":
                d = L.luts_dir(self.cfg, L.COMMON)
                os.makedirs(d, exist_ok=True)
                name = _free_file(d, it.name, ".cube")
                shutil.copyfile(it.path, os.path.join(d, name))
                pid = f"lut:{L.folder_name(L.COMMON)}/{name}"
            else:
                name = SE.preset_name_free(self.cfg, it.name)
                pid = _studio_id(SE.save_preset(self.cfg, name, it.settings, full=False))
            out.append(pid)
            lr = it.path.lower().endswith((".xmp", ".lrtemplate"))
            self._note(pid, events=ev, folder=folder.strip(), missing=list(it.missing), light=not strip_light,
                       **({"origin": "Traído de Lightroom"} if lr else {}))
        return out


COLOR_KEYS = ("style", "look", "lut", "lutk", "bw", "bw_style")     # «Solo el color» de unos ajustes de sesión


def _builtin() -> list[Preset]:
    import engine as E
    import luts as L
    import night_looks as NL
    out = [Preset("look:" + n, n, "look", ev, d, {"k": "look", "look": n}) for n, (ev, d) in _LOOKS.items()
           if n in E.COLOR_LOOKS]
    out += [Preset("night:" + n, n, "night", ("discoteca",) + _NIGHT_ALSO.get(n, ()), "para la noche",
                   {"k": "studio", "s": dict(v)}) for n, v in NL.COLORS.items()]
    have = {p for _, p in L.builtin()}
    out += [Preset("lut:" + L.BUILTIN + k, n, "lut", ev, "solo color",
                   dict({"k": "lut", "path": L.BUILTIN + k}, **({"mono": True} if "bn" in ev else {})))
            for k, (n, ev) in _LUTS.items() if L.BUILTIN + k in have]
    return out + [Preset("bw:" + n, n, "bw", ("bn",), "blanco y negro", {"k": "bw", "style": n}) for n in E.BW_STYLES]


def describe(s: dict) -> str:
    """Dos o tres palabras de cómo es, por lo que hace: «cálido, contraste suave, con grano»."""
    if s.get("bw") or float(s.get("saturation") or 0) <= -100:
        bits = ["virado" if any(s.get(k) for k in ("grade_sh_sat", "grade_mid_sat", "grade_hi_sat")) else "gris neutro"]
    else:
        v = float(s.get("saturation") or 0) + 0.5 * float(s.get("vibrance") or 0)
        bits = ["color vivo" if v > 8 else "color apagado" if v < -8 else "color natural"]
    c = float(s.get("contrast") or 0)
    if abs(c) > 8:
        bits.append("con contraste" if c > 0 else "suave")
    if s.get("grain"):
        bits.append("grano" if float(s["grain"]) >= 25 else "grano fino")
    return ", ".join(bits)


# ------------------------------------------------------------------------------------------ mirar lo que se trae

PRESET_EXT = (".xmp", ".lrtemplate", ".cube", ".json")


def _free_file(d: str, stem: str, ext: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .") or "color"
    out, n = stem + ext, 2
    while os.path.exists(os.path.join(d, out)):
        out, n = f"{stem} ({n}){ext}", n + 1
    return out


def expand(paths) -> list[str]:
    """Los archivos de presets de lo soltado (carpetas enteras incluidas)."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for r, ds, fs in os.walk(p):
                ds.sort()
                out += [os.path.join(r, f) for f in sorted(fs) if f.lower().endswith(PRESET_EXT[:3])]
        else:
            out.append(p)
    return list(dict.fromkeys(out))


def inspect(path: str) -> Incoming:
    """Qué es un archivo y qué se perdería, sin guardar nada."""
    import luts as L
    import studio_engine as SE
    base, ext = os.path.splitext(os.path.basename(path))
    bad = lambda why: Incoming(path, base, "bad", why=why)  # noqa: E731
    try:
        if ext.lower() == ".cube":
            L.load(path)
            return Incoming(path, base, "color", spec={"k": "lut", "path": path})
        if ext.lower() not in PRESET_EXT:
            return bad("No es un preset")
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        lost: list[str] = []
        name = base
        if ext.lower() == ".json":
            s = json.loads(text)
            if isinstance(s, dict) and isinstance(s.get("presets"), list):
                return Incoming(path, base, "full", settings=s)
            s = {k: v for k, v in s.items() if k in SE.DEFAULTS} if isinstance(s, dict) else {}
        else:
            s, name, ign = SE.lightroom_to_settings(text)
            lost += ign.names
        st, more = split(s)
        if not st:
            return bad("No trae color ni estilo: solo correcciones, que EVENTS ya hace en cada foto" if s else
                       "Está dañado o no es un preset")
        lost += [x for x in more if x not in lost]
        if s.get("wb_k"):
            lost.append("la temperatura de color fija")
        return Incoming(path, name or base, "partial" if lost else "full", tuple(lost),
                        bool(s.get("exposure")), {"k": "studio", "s": st}, s)
    except (OSError, ValueError, TypeError, AttributeError):
        return bad("Está dañado o no es un preset")


# ------------------------------------------------------------------------------------------ ponerlo

def retouched_names(folder: str) -> set[str]:
    """Las fotos (nombre de archivo, en minúsculas) que se entregan con su retoque de Studio o de Edits."""
    out = set()
    for d in ("studio", "edits"):
        base = os.path.join(folder, ".phootflow", d)
        try:
            files = [f for f in os.listdir(base) if f.lower().endswith(".json")] if folder else []
        except OSError:
            continue
        out |= {f[:-5].lower() for f in files if _read(os.path.join(base, f)).get("_events_override")}
    return out


def parts(photos: list, gap_min: float = 25) -> list[dict]:
    """Los momentos de la sesión, por las pausas entre fotos: [{name, photos}] (los de `flow_story.chapters`)."""
    import flow_story as FS
    rows = sorted(({"time": p.when.timestamp(), "ph": p} for p in photos if p.when), key=lambda r: r["time"])
    return [{"name": c["name"], "photos": [r["ph"] for r in c["photos"]]} for c in FS.chapters(rows, gap_min)]


def samples(photos: list) -> list:
    """Tres fotos para probar un preset: una clara, una oscura y una con caras (lo difícil: blancos, noche y piel)."""
    ok = [p for p in photos if p.thumb and not p.error and p.keep] or [p for p in photos if p.thumb and not p.error]
    out = []
    face = lambda p: max([(b[2] - b[0]) for b in p.face_boxes], default=0.0)  # noqa: E731
    for key in (lambda p: p.lum_med, lambda p: -p.lum_med, face):
        rest = [p for p in ok if p not in out]
        if rest:
            out.append(max(rest, key=key))
    return out


@dataclass
class Put:
    """Qué cambiaría al poner un preset, y cómo deshacerlo."""
    look: str
    whole: bool
    targets: list
    studio: list                    # retocadas en Studio o en Edits: se quedan como están
    kept: list                      # ya tenían otro y se ha pedido dejarlas
    before: dict = field(default_factory=dict)
    session_before: str = ""


def plan(photos: list, look: str, chosen: list | None = None, replace: bool = True, retouched=lambda ph: False) -> Put:
    """`chosen`: solo esas (None = toda la sesión). `replace` False = las que ya tienen otro preset se quedan con él."""
    whole = chosen is None
    pool = [p for p in (photos if whole else chosen) if not p.error]
    studio = [p for p in pool if retouched(p)]
    ids = {id(p) for p in studio}
    rest = [p for p in pool if id(p) not in ids]
    kept = [] if replace else [p for p in rest if p.look and p.look != look]
    ids = {id(p) for p in kept}
    return Put(look, whole, [p for p in rest if id(p) not in ids], studio, kept)


def put(pl: Put, session_look: str = "Natural") -> str:
    """Pone el preset. Devuelve el look de la sesión después (lo guarda quien llama; con `undo` se vuelve atrás).
    En toda la sesión es el de la sesión, y así vale también para las fotos que lleguen luego."""
    pl.before = {p.path: p.look for p in pl.targets}
    pl.session_before = session_look
    for p in pl.targets:
        p.look = "" if pl.whole else "" if pl.look == session_look else pl.look
    return pl.look if pl.whole else session_look


def undo(pl: Put, photos: list) -> str:
    for p in photos:
        if p.path in pl.before:
            p.look = pl.before[p.path]
    return pl.session_before


def forget_exports(out_dir: str, photos: list) -> int:
    """Las que cambian de preset dejan de contar como exportadas: la próxima exportación las rehace. Los JPG no se tocan."""
    path = os.path.join(out_dir, ".phootflow", "exportadas.txt")
    names = {os.path.basename(p.path) for p in photos}
    try:
        with open(path, encoding="utf-8") as f:
            lines = [x for x in f.read().splitlines() if x.strip()]
    except OSError:
        return 0
    rest = [x for x in lines if x.strip() not in names]
    if len(rest) != len(lines):
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write("".join(x + "\n" for x in rest))
        os.replace(path + ".tmp", path)
    return len(lines) - len(rest)


def usage(photos: list, session_look: str = "Natural", retouched=lambda ph: False) -> list[tuple[str, int]]:
    """[(nombre, fotos)] de lo que lleva la sesión, para la línea de abajo; «Studio» al final."""
    import collections
    c = collections.Counter()
    st = 0
    for p in photos:
        if p.error:
            continue
        if retouched(p):
            st += 1
        else:
            c[name_of(p.look or session_look)] += 1
    return c.most_common() + ([("Studio", st)] if st else [])

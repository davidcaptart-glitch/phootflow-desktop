"""Marca de PhootFlow: el archivo `.pfbrand` (sin Qt).

Una marca guarda **datos y referencias**, nunca copias de archivos: cada logo o recurso es la ficha de
`flow_assets` (ruta, fecha y tamaño, para saber si cambió o desapareció), la misma que usan los documentos de Flow y
los proyectos de Tattoo. Las claves que no se conocen se conservan (una versión más nueva puede añadir campos).

    {"format": "phootflow-brand", "version": 1, "id", "name", "revision", "status", "parent", "relation", "org",
     "identity": {...}, "voice": {...}, "notes",
     "logos": [{"id", "asset": ficha, "variant", "background", "min": {"mm", "px"},
                "clear_space": {"unit", "value"}, "uses": [], "notes"}],
     "colors": [{"id", "name", "role", "hex", "cmyk": {c, m, y, k, source} | None,
                 "refs": [{"system", "code", "verified"}], "tints": [..], "uses", "restrictions"}],
     "palettes": [{"name", "colors": ["#RRGGBB"]}],
     "typography": {"families": [{"id", "family", "role", "weights", "license", "notes"}],
                    "hierarchy": [{"id", "name", "family", "weight", "size_pt", "leading", "tracking", "uses"}]},
     "assets": [{"id", "asset": ficha, "category", "support", "status", "version", "lang", "campaign",
                 "license", "author", "notes"}],
     "rules": [...], "guidelines": [...], "applications": [...], "created", "modified"}

`revision` sube en cada cambio guardado (`touch`). Un documento que usa la marca guarda `ref(marca)` =
{id, name, revision, fp}; `stale(ref, marca)` dice qué partes (colores, tipografía, logos) han cambiado desde
entonces. Nada se reaplica solo.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
import uuid

from brand_core import color as C

FORMAT = "phootflow-brand"
VERSION = 1
EXT = ".pfbrand"

STATUSES = {"draft": "Borrador", "in_review": "En revisión", "approved": "Aprobada", "published": "Publicada",
            "archived": "Archivada"}
RELATIONS = {"": "Marca principal", "sub": "Submarca", "line": "Línea de producto", "related": "Marca relacionada"}
LOGO_VARIANTS = {
    "principal": "Principal", "secundario": "Secundario", "horizontal": "Horizontal", "vertical": "Vertical",
    "simbolo": "Símbolo", "monocromo": "Monocromático", "positivo": "Positivo", "negativo": "Negativo",
    "simplificado": "Simplificado", "responsive": "Responsive",
}
BACKGROUNDS = {"any": "Cualquier fondo", "light": "Fondos claros", "dark": "Fondos oscuros",
               "color": "Sobre un color de la marca"}
CLEAR_UNITS = {"x": "× altura de la x", "pct": "% del lado menor", "mm": "mm"}
COLOR_ROLES = {"primary": "Principal", "secondary": "Secundario", "complementary": "Complementario",
               "neutral": "Neutro", "support": "De apoyo", "functional": "Funcional"}
FONT_ROLES = {"primary": "Principal", "secondary": "Secundaria", "support": "De apoyo"}
FONT_LICENSES = {"?": "Sin comprobar", "libre": "Libre (OFL, Apache…)", "comercial": "Comercial con licencia",
                 "personal": "Solo uso personal", "sistema": "Del sistema"}
ASSET_CATEGORIES = {"logo": "Logotipos", "symbol": "Símbolos", "photo": "Fotografías",
                    "illustration": "Ilustraciones", "icon": "Iconos", "font": "Tipografías", "pattern": "Patrones",
                    "texture": "Texturas", "template": "Plantillas", "document": "Documentos",
                    "application": "Aplicaciones", "other": "Otros"}
SUPPORTS = {"": "Cualquiera", "print": "Impresión", "digital": "Digital", "social": "Redes sociales",
            "web": "Web", "signage": "Rotulación", "textile": "Textil", "packaging": "Packaging"}
# La jerarquía tipográfica de partida: lo que `fonts_for` traduce a «títulos» y «texto».
DEFAULT_HIERARCHY = (("titulo", "Título", "primary", 700, 32.0, 1.1),
                     ("subtitulo", "Subtítulo", "primary", 600, 20.0, 1.2),
                     ("cuerpo", "Texto", "secondary", 400, 10.0, 1.4),
                     ("pie", "Pie y notas", "secondary", 400, 8.0, 1.3))
AREAS = {"colors": "colores", "fonts": "tipografía", "logos": "logotipos"}
# Lo que una submarca puede heredar de su marca madre (`inherit`, ver brand_core.family).
INHERIT = {"colors": "Colores y paletas", "typography": "Tipografía", "logos": "Logotipos",
           "voice": "Voz y mensajes", "contact": "Datos de contacto", "rules": "Reglas de coherencia"}


def new_id(prefix: str = "br") -> str:
    return prefix + uuid.uuid4().hex[:10]


def _s(v, n: int = 2000) -> str:
    return str(v).strip()[:n] if isinstance(v, (str, int, float)) else ""


def _num(v, default=0.0, lo=None, hi=None) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:
        return default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _strs(v, n: int = 200) -> list[str]:
    return [_s(x, n) for x in v if _s(x, n)] if isinstance(v, list) else []


def _pick(v, options: dict, default: str) -> str:
    return v if v in options else default


# ------------------------------------------------------------------ partes
def new_color(hex_: str, name: str = "", role: str = "primary") -> dict:
    h = C.norm_hex(hex_)
    if h is None:
        raise ValueError(f"No es un color: {hex_!r}")
    return {"id": new_id("c"), "name": name or h, "role": _pick(role, COLOR_ROLES, "primary"), "hex": h,
            "cmyk": None, "refs": [], "tints": [80, 60, 40, 20], "uses": "", "restrictions": ""}


def new_family(family: str, role: str = "primary", license_: str = "?") -> dict:
    return {"id": new_id("f"), "family": _s(family, 120), "role": _pick(role, FONT_ROLES, "primary"),
            "weights": [400, 700], "license": _pick(license_, FONT_LICENSES, "?"), "notes": ""}


def new_logo(asset: dict, variant: str = "principal", background: str = "any") -> dict:
    return {"id": new_id("lg"), "asset": dict(asset), "variant": _pick(variant, LOGO_VARIANTS, "principal"),
            "background": _pick(background, BACKGROUNDS, "any"), "min": {"mm": 0.0, "px": 0},
            "clear_space": {"unit": "x", "value": 1.0}, "uses": [], "notes": ""}


def new_resource(asset: dict, category: str = "other") -> dict:
    return {"id": new_id("rs"), "asset": dict(asset), "category": _pick(category, ASSET_CATEGORIES, "other"),
            "support": "", "status": "draft", "version": "1", "lang": "", "campaign": "", "license": "",
            "author": "", "notes": ""}


def _norm_color(c: dict) -> dict | None:
    if not isinstance(c, dict) or C.norm_hex(c.get("hex", "")) is None:
        return None
    out = dict(c)
    out["id"] = _s(c.get("id"), 40) or new_id("c")
    out["hex"] = C.norm_hex(c["hex"])
    out["name"] = _s(c.get("name"), 80) or out["hex"]
    out["role"] = _pick(c.get("role"), COLOR_ROLES, "primary")
    cm = c.get("cmyk")
    out["cmyk"] = ({k: int(_num(cm.get(k), 0, 0, 100)) for k in "cmyk"} | {"source": _s(cm.get("source"), 120)
                                                                          or "manual"}
                   if isinstance(cm, dict) else None)
    out["refs"] = [{"system": _s(r.get("system"), 40), "code": _s(r.get("code"), 60),
                    "verified": bool(r.get("verified"))} for r in c.get("refs") or [] if isinstance(r, dict)
                   and _s(r.get("code"), 60)]
    out["tints"] = sorted({int(_num(t, 0, 1, 99)) for t in c.get("tints") or [] if _num(t, 0) > 0},
                          reverse=True)
    out["uses"] = _s(c.get("uses"))
    out["restrictions"] = _s(c.get("restrictions"))
    return out


def _norm_asset(a) -> dict | None:
    if not isinstance(a, dict) or not (a.get("id") or a.get("path")):
        return None
    out = dict(a)
    out.setdefault("id", "")
    out.setdefault("path", "")
    out.setdefault("name", out["path"].replace("\\", "/").rsplit("/", 1)[-1] if out["path"] else out["id"])
    out.setdefault("kind", "image")
    return out


def _norm_logo(lg: dict) -> dict | None:
    if not isinstance(lg, dict):
        return None
    asset = _norm_asset(lg.get("asset"))
    if asset is None:
        return None
    out = dict(lg)
    out["id"] = _s(lg.get("id"), 40) or new_id("lg")
    out["asset"] = asset
    out["variant"] = _pick(lg.get("variant"), LOGO_VARIANTS, "principal")
    out["background"] = _pick(lg.get("background"), BACKGROUNDS, "any")
    mn = lg.get("min") if isinstance(lg.get("min"), dict) else {}
    out["min"] = {"mm": _num(mn.get("mm"), 0, 0, 10000), "px": int(_num(mn.get("px"), 0, 0, 100000))}
    cs = lg.get("clear_space") if isinstance(lg.get("clear_space"), dict) else {}
    out["clear_space"] = {"unit": _pick(cs.get("unit"), CLEAR_UNITS, "x"), "value": _num(cs.get("value"), 1, 0, 1000)}
    out["uses"] = _strs(lg.get("uses"), 40)
    out["notes"] = _s(lg.get("notes"))
    return out


def _norm_resource(r: dict) -> dict | None:
    if not isinstance(r, dict):
        return None
    asset = _norm_asset(r.get("asset"))
    if asset is None:
        return None
    out = dict(r)
    out["id"] = _s(r.get("id"), 40) or new_id("rs")
    out["asset"] = asset
    out["category"] = _pick(r.get("category"), ASSET_CATEGORIES, "other")
    out["support"] = _pick(r.get("support"), SUPPORTS, "")
    out["status"] = _pick(r.get("status"), STATUSES, "draft")
    for k, n in (("version", 20), ("lang", 20), ("campaign", 80), ("license", 120), ("author", 80), ("notes", 2000)):
        out[k] = _s(r.get(k), n)
    return out


def _norm_typography(t) -> dict:
    t = t if isinstance(t, dict) else {}
    fams = []
    for f in t.get("families") or []:
        if isinstance(f, dict) and _s(f.get("family"), 120):
            g = dict(f)
            g["id"] = _s(f.get("id"), 40) or new_id("f")
            g["family"] = _s(f["family"], 120)
            g["role"] = _pick(f.get("role"), FONT_ROLES, "primary")
            g["weights"] = sorted({int(_num(w, 400, 100, 1000)) for w in f.get("weights") or [400]})
            g["license"] = _pick(f.get("license"), FONT_LICENSES, "?")
            g["notes"] = _s(f.get("notes"))
            fams.append(g)
    ids = {f["id"] for f in fams}
    hier = []
    for h in t.get("hierarchy") or []:
        if isinstance(h, dict) and _s(h.get("id"), 40):
            g = dict(h)
            g["id"] = _s(h["id"], 40)
            g["name"] = _s(h.get("name"), 60) or g["id"]
            g["family"] = h.get("family") if h.get("family") in ids else ""
            g["weight"] = int(_num(h.get("weight"), 400, 100, 1000))
            g["size_pt"] = _num(h.get("size_pt"), 10, 1, 2000)
            g["leading"] = _num(h.get("leading"), 1.2, 0.5, 4)
            g["tracking"] = _num(h.get("tracking"), 0, -200, 1000)
            g["uses"] = _s(h.get("uses"))
            hier.append(g)
    have = {h["id"] for h in hier}
    for hid, name, role, weight, size, leading in DEFAULT_HIERARCHY:
        if hid not in have:
            fam = next((f["id"] for f in fams if f["role"] == role), fams[0]["id"] if fams else "")
            hier.append({"id": hid, "name": name, "family": fam, "weight": weight, "size_pt": size,
                         "leading": leading, "tracking": 0.0, "uses": ""})
    return dict(t, families=fams, hierarchy=hier)


def normalize(d: dict) -> dict:
    """Sanea una marca leída de disco (o hecha a mano). ValueError si no es una marca."""
    if not isinstance(d, dict) or d.get("format", FORMAT) != FORMAT:
        raise ValueError("No es una marca de PhootFlow")
    if int(_num(d.get("version"), VERSION)) > VERSION:
        raise ValueError("La marca es de una versión más nueva de PhootFlow")
    out = copy.deepcopy(d)
    now = time.time()
    out["format"], out["version"] = FORMAT, VERSION
    out["id"] = _s(d.get("id"), 40) or new_id()
    out["name"] = _s(d.get("name"), 120) or "Marca sin nombre"
    out["revision"] = int(_num(d.get("revision"), 1, 1))
    out["status"] = _pick(d.get("status"), STATUSES, "draft")
    out["parent"] = _s(d.get("parent"), 40)
    out["relation"] = _pick(d.get("relation"), RELATIONS, "sub" if out["parent"] else "")
    out["org"] = _s(d.get("org"), 80)
    out["inherit"] = [a for a in dict.fromkeys(d.get("inherit") or []) if a in INHERIT] if out["parent"] else []
    ident = d.get("identity") if isinstance(d.get("identity"), dict) else {}
    out["identity"] = dict(ident, **{k: _s(ident.get(k)) for k in
                                     ("tagline", "description", "story", "mission", "vision")},
                           values=_strs(ident.get("values")), personality=_strs(ident.get("personality")))
    voice = d.get("voice") if isinstance(d.get("voice"), dict) else {}
    out["voice"] = dict(voice, tone=_s(voice.get("tone")), boilerplate=_s(voice.get("boilerplate"), 5000),
                        **{k: _strs(voice.get(k), 400) for k in ("messages", "terms", "prefer", "avoid")})
    out["notes"] = _s(d.get("notes"), 5000)
    out["colors"] = [c for c in (_norm_color(x) for x in d.get("colors") or []) if c]
    out["palettes"] = [{"name": _s(p.get("name"), 60) or "Paleta",
                        "colors": [h for h in (C.norm_hex(x) for x in p.get("colors") or [] if isinstance(x, str))
                                   if h]}
                       for p in d.get("palettes") or [] if isinstance(p, dict)]
    out["typography"] = _norm_typography(d.get("typography"))
    out["logos"] = [x for x in (_norm_logo(lg) for lg in d.get("logos") or []) if x]
    out["assets"] = [x for x in (_norm_resource(r) for r in d.get("assets") or []) if x]
    for k in ("rules", "guidelines", "applications"):
        out[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    out["created"] = _num(d.get("created"), now)
    out["modified"] = _num(d.get("modified"), now)
    return out


def new_brand(name: str = "Marca sin nombre", **kw) -> dict:
    return normalize(dict({"format": FORMAT, "version": VERSION, "id": new_id(), "name": name}, **kw))


def touch(b: dict) -> dict:
    """Un cambio guardado: sube la revisión."""
    b["revision"] = int(b.get("revision", 1)) + 1
    b["modified"] = time.time()
    return b


# ------------------------------------------------------------------ lecturas
def palette(b: dict) -> list[str]:
    """Los HEX de la marca, los principales primero (sin repetir)."""
    order = list(COLOR_ROLES)
    cols = sorted(b.get("colors") or [], key=lambda c: order.index(c.get("role", "primary"))
                  if c.get("role") in order else 99)
    return list(dict.fromkeys(c["hex"] for c in cols))


def color(b: dict, cid: str) -> dict | None:
    return next((c for c in b.get("colors") or [] if c["id"] == cid), None)


def family(b: dict, fid: str) -> dict | None:
    return next((f for f in b.get("typography", {}).get("families") or [] if f["id"] == fid), None)


def level(b: dict, hid: str) -> dict | None:
    return next((h for h in b.get("typography", {}).get("hierarchy") or [] if h["id"] == hid), None)


def fonts_for(b: dict) -> dict:
    """{"title", "body"}: la familia del nivel «titulo» y la del «cuerpo» (o la principal y la secundaria)."""
    t = b.get("typography") or {}
    fams = t.get("families") or []

    def of(hid: str, role: str) -> str:
        lv = level(b, hid)
        f = family(b, lv["family"]) if lv and lv.get("family") else None
        f = f or next((x for x in fams if x["role"] == role), None) or (fams[0] if fams else None)
        return f["family"] if f else ""
    return {"title": of("titulo", "primary"), "body": of("cuerpo", "secondary")}


def set_fonts(b: dict, title: str = "", body: str = "") -> dict:
    """Fija la familia de títulos y la de texto (crea las familias que falten y enlaza la jerarquía)."""
    t = b.setdefault("typography", {"families": [], "hierarchy": []})

    def fam(name: str, role: str) -> str:
        if not name:
            return ""
        f = next((x for x in t["families"] if x["family"].lower() == name.lower()), None)
        if f is None:
            f = new_family(name, role)
            t["families"].append(f)
        return f["id"]
    b["typography"] = _norm_typography(t)
    t = b["typography"]
    for hid, name, role in (("titulo", title, "primary"), ("subtitulo", title, "primary"),
                            ("cuerpo", body, "secondary"), ("pie", body, "secondary")):
        fid = fam(name, role)
        lv = level(b, hid)
        if fid and lv is not None:
            lv["family"] = fid
    return b


def logos_by_variant(b: dict, variant: str) -> list[dict]:
    return [lg for lg in b.get("logos") or [] if lg["variant"] == variant]


def logo_for(b: dict, background: str = "any", variants=("principal", "secundario", "horizontal")) -> dict | None:
    """El logo a usar sobre un fondo («light», «dark» o un HEX): el de la variante preferida apto para ese fondo."""
    bg = background
    if C.norm_hex(background or ""):
        bg = "dark" if C.luminance(background) < 0.35 else "light"
    logos = b.get("logos") or []
    for v in variants:
        for lg in logos:
            if lg["variant"] == v and lg["background"] in (bg, "any"):
                return lg
    fit = [lg for lg in logos if lg["background"] in (bg, "any")]
    return (fit or logos or [None])[0]


def logo_paths(b: dict) -> list[str]:
    return [lg["asset"].get("path", "") for lg in b.get("logos") or [] if lg["asset"].get("path")]


# ------------------------------------------------------------------ uso en documentos
def fingerprint(b: dict) -> dict:
    """Huella por partes: si cambia, lo que el documento tomó de esa parte puede estar desactualizado."""
    def h(x) -> str:
        return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    return {"colors": h(palette(b)), "fonts": h(fonts_for(b)),
            "logos": h(sorted((lg["asset"].get("id", ""), lg["asset"].get("mtime", 0), lg["variant"])
                              for lg in b.get("logos") or []))}


def ref(b: dict) -> dict:
    """Lo que guarda un documento que usa la marca."""
    return {"id": b["id"], "name": b["name"], "revision": b.get("revision", 1), "fp": fingerprint(b)}


def stale(r: dict | None, b: dict) -> list[str]:
    """Partes («colors», «fonts», «logos») que cambiaron desde que el documento tomó la marca. [] = al día."""
    if not r or r.get("id") != b.get("id"):
        return []
    fp_old, fp_new = r.get("fp") or {}, fingerprint(b)
    if not fp_old:   # documento anterior a las huellas: solo se sabe por la revisión
        return list(AREAS) if int(r.get("revision", 0) or 0) < int(b.get("revision", 1)) else []
    return [k for k in AREAS if fp_old.get(k) != fp_new.get(k)]


# ------------------------------------------------------------------ formato antiguo (Flow / Graphics)
def to_legacy(b: dict) -> dict:
    """La marca con la forma de las marcas de la biblioteca de Flow (la que entienden `apply_brand` y los diálogos
    anteriores): {"id", "name", "colors", "fonts": {title, body}, "logos": [ids], "notes", "revision"}."""
    return {"id": b["id"], "name": b["name"], "colors": palette(b), "fonts": fonts_for(b),
            "logos": [lg["asset"].get("id", "") for lg in b.get("logos") or []], "icons": [], "patterns": [],
            "notes": b.get("notes", ""), "revision": b.get("revision", 1)}


def from_legacy(old: dict, assets: dict | None = None) -> dict:
    """Una marca de la biblioteca de Flow (o la copia de un documento) → marca nueva **con el mismo id**, para que los
    documentos que la nombran la sigan encontrando. `assets` = fichas de la biblioteca por id (para los logos)."""
    assets = assets or {}
    cols = []
    for n, h in enumerate(dict.fromkeys(x for x in (C.norm_hex(c) for c in old.get("colors") or []
                                                     if isinstance(c, str)) if x)):
        cols.append(new_color(h, f"Color {n + 1}", "primary" if n == 0 else "secondary"))
    logos = []
    for i, aid in enumerate(old.get("logos") or []):
        rec = assets.get(aid) or {"id": aid, "path": "", "name": f"(falta en la biblioteca: {aid})"}
        logos.append(new_logo(rec, "principal" if i == 0 else "secundario"))
    b = new_brand(_s(old.get("name"), 120) or "Marca", colors=cols, logos=logos, notes=_s(old.get("notes"), 5000),
                  created=old.get("created") or time.time())
    if old.get("id"):
        b["id"] = _s(old["id"], 40)
    f = old.get("fonts") or {}
    return set_fonts(b, f.get("title", ""), f.get("body", ""))

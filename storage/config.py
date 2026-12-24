"""Dónde se guarda cada cosa: cuentas y reglas por nivel y categoría (sin Qt).

    %APPDATA%\\PhootFlow\\almacenamiento.json

    {"schema": 1,
     "accounts": [{"id": "drive_estudio", "provider": "synced", "label": "…", "root": "G:/Mi unidad",
                   "extra": {"client": "gdrive_desktop"}}],
     "rules": [{"id": "r1", "level": "global", "category": "*",
                "target": {"account": "drive_estudio", "root": "PhootFlow", "structure": "{year}/{project}"},
                "mode": "hybrid", "keep_local": "working", "versions": 10, "backup": false}, …]}

Niveles (`LEVELS`, de menos a más específico): global, product (código PF-…), workspace (id), project (id).
Categoría: «*», un grupo («photos.*») o exacta («photos.raw»). `resolve` aplica las reglas que encajan de la
menos a la más específica **campo a campo**: una regla de proyecto que solo cambia la carpeta hereda el modo y la
copia local de las generales. Primero manda el nivel; a igual nivel, la categoría más concreta; a igualdad total,
la que va después en la lista. `resolve(...)["why"]` dice qué regla decidió cada campo.

Sin reglas, `account` es None: «donde está ahora», que es como funciona PhootFlow hoy. Nada cambia hasta que el
usuario configura algo. Los secretos nunca van aquí (D-06). Las claves que no se conocen se conservan.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import time
import uuid

from storage.registry import CATEGORIES
from storage import providers as P
from textos import claro

SCHEMA = 1
FILE = "almacenamiento.json"
LEVELS = ("global", "product", "workspace", "project")
MODES = {"local": "Solo en este equipo",
         "share": "En este equipo; la nube solo para compartir",
         "hybrid": "Híbrido: la copia buena aquí y otra en la nube",
         "cloud_cache": "En la nube; aquí solo lo que estás usando"}
MODE_ALIASES = {"cloud_first": "cloud_cache"}      # nombre de la etapa S2
KEEP_LOCAL = {"all": "Todo", "working": "Lo que estoy usando", "none": "Nada (solo una copia temporal)"}
FIELDS = ("account", "root", "structure", "mode", "keep_local", "versions", "backup")
DEFAULTS = {"account": None, "root": "", "structure": "", "mode": "share", "keep_local": "working",
            "versions": 10, "backup": False}          # «share»: conectar una cuenta no enciende el híbrido
PLACEHOLDERS = ("project", "workspace", "product", "category", "year", "month", "client")
_PH = re.compile(r"\{([a-z]+)\}")


def default_config() -> dict:
    return {"schema": SCHEMA, "accounts": [], "rules": []}


def path_for(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, FILE)


# ------------------------------------------------------------------ cargar y guardar
def load(cfg_dir: str) -> dict:
    """Lee la configuración. Un archivo dañado se aparta (`almacenamiento.dañado-<fecha>.json`) y se empieza de
    cero; uno de una versión más nueva se lee tal cual sin tocarlo."""
    p = path_for(cfg_dir)
    if not os.path.exists(p):
        return default_config()
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError("no es un objeto")
    except (OSError, ValueError):
        try:
            os.replace(p, os.path.join(cfg_dir, f"almacenamiento.dañado-{time.strftime('%Y%m%d-%H%M%S')}.json"))
        except OSError:
            pass
        return default_config()
    d.setdefault("schema", SCHEMA)
    d["accounts"] = [a for a in d.get("accounts") or [] if isinstance(a, dict) and a.get("id")]
    d["rules"] = [r for r in d.get("rules") or [] if isinstance(r, dict)]
    for r in d["rules"]:
        r.setdefault("id", "r" + uuid.uuid4().hex[:8])
    return d


def save(cfg_dir: str, cfg: dict) -> str:
    if int(cfg.get("schema", SCHEMA)) > SCHEMA:
        raise ValueError("Esta configuración es de una versión más nueva de PhootFlow: no se sobrescribe")
    os.makedirs(cfg_dir, exist_ok=True)
    p = path_for(cfg_dir)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return p


# ------------------------------------------------------------------ cuentas
def account(cfg: dict, aid: str) -> dict | None:
    return next((a for a in cfg.get("accounts", []) if a.get("id") == aid), None)


def add_account(cfg: dict, provider: str, root: str = "", label: str = "", **extra) -> dict:
    if provider not in P.PROVIDERS:
        raise ValueError(f"Proveedor desconocido: {provider}")
    base = re.sub(r"[^a-z0-9]+", "_", (label or provider).lower()).strip("_") or provider
    aid, n = base, 2
    while account(cfg, aid):
        aid, n = f"{base}_{n}", n + 1
    a = {"id": aid, "provider": provider, "label": label or P.LABELS.get(provider, provider), "root": root,
         "extra": dict(extra)}
    cfg.setdefault("accounts", []).append(a)
    return a


def remove_account(cfg: dict, aid: str) -> list[str]:
    """Quita la cuenta si ninguna regla la usa. Devuelve los ids de las reglas que la usan (y entonces no quita)."""
    used = [r["id"] for r in cfg.get("rules", []) if (r.get("target") or {}).get("account") == aid]
    if not used:
        cfg["accounts"] = [a for a in cfg.get("accounts", []) if a.get("id") != aid]
    return used


def provider_for(cfg: dict, aid: str, **kw) -> P.StorageProvider:
    a = account(cfg, aid)
    if not a:
        raise P.NotFound(f"Cuenta desconocida: {aid}")
    return P.make(a, **kw)


# ------------------------------------------------------------------ reglas
def add_rule(cfg: dict, level: str = "global", key: str = "", category: str = "*", **fields) -> dict:
    r = {"id": "r" + uuid.uuid4().hex[:8], "level": level, "key": key, "category": category}
    tgt = {k: fields.pop(k) for k in ("account", "root", "structure") if k in fields}
    if tgt:
        r["target"] = tgt
    r.update(fields)
    cfg.setdefault("rules", []).append(r)
    return r


def _cat_rank(rule_cat: str, cat: str) -> int | None:
    """None si no encaja; 0 = «*», 1 = grupo, 2 = exacta."""
    rc = rule_cat or "*"
    if rc == "*":
        return 0
    if rc == cat:
        return 2
    if rc.endswith(".*") and cat.startswith(rc[:-1]):
        return 1
    return None


def _matches(r: dict, ctx: dict) -> bool:
    lv, key = r.get("level", "global"), r.get("key", "")
    if lv == "global":
        return True
    if lv == "product":
        return key in (ctx.get("products") or ())
    if lv == "workspace":
        return bool(key) and key == ctx.get("workspace")
    if lv == "project":
        return bool(key) and key == ctx.get("project")
    return False


def _fields(r: dict) -> dict:
    out = {k: (r.get("target") or {})[k] for k in ("account", "root", "structure") if k in (r.get("target") or {})}
    out.update({k: r[k] for k in ("mode", "keep_local", "versions", "backup") if k in r})
    return out


def resolve(cfg: dict, category: str, products=(), workspace: str = "", project: str = "") -> dict:
    """La configuración que vale para un archivo de `category` en ese contexto (ver el docstring del módulo)."""
    ctx = {"products": tuple(products or ()), "workspace": workspace, "project": project}
    ranked = []
    for i, r in enumerate(cfg.get("rules", [])):
        if r.get("level", "global") not in LEVELS:
            continue
        c = _cat_rank(r.get("category", "*"), category)
        if c is None or not _matches(r, ctx):
            continue
        ranked.append((LEVELS.index(r.get("level", "global")), c, i, r))
    out = dict(DEFAULTS)
    why = {k: None for k in FIELDS}
    for *_, r in sorted(ranked, key=lambda t: t[:3]):
        for k, v in _fields(r).items():
            out[k] = v
            why[k] = r["id"]
    # una regla que cambia de cuenta sin decir carpeta no hereda la carpeta de otra cuenta
    if why["account"] and why["root"] and _rank_of(ranked, why["root"]) < _rank_of(ranked, why["account"]):
        out["root"], why["root"] = "", None
    out["mode"] = MODE_ALIASES.get(out["mode"], out["mode"])
    out["category"] = category
    out["why"] = why
    return out


def _rank_of(ranked, rid) -> tuple:
    return next(t[:3] for t in ranked if t[3]["id"] == rid)


def _clean_name(v: str) -> str:
    v = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", str(v)).strip().rstrip(".")
    return v or "sin nombre"


def expand(structure: str, values: dict) -> str:
    """«{year}/{project}» → «2026/Boda Ana y Luis». Lo que falta se queda fuera (sin carpetas vacías)."""
    def one(part: str) -> str:
        missing = False

        def sub(m):
            nonlocal missing
            k = m.group(1)
            v = values.get(k)
            if k == "year" and not v:
                v = str(_dt.date.today().year)
            if k == "month" and not v:
                v = f"{_dt.date.today().month:02d}"
            if not v:
                missing = True
                return ""
            return _clean_name(v)
        s = _PH.sub(sub, part)
        return s.strip(" -_") if missing else s
    return "/".join(p for p in (one(x) for x in (structure or "").replace("\\", "/").split("/")) if p.strip())


def destination(cfg: dict, category: str, relpath: str, values: dict | None = None, **ctx):
    """(proveedor, ruta dentro de él) donde va `relpath` de esa categoría, o (None, None) si no hay regla: el
    llamador hace lo de siempre."""
    r = resolve(cfg, category, **ctx)
    if not r["account"]:
        return None, None
    prov = provider_for(cfg, r["account"])
    vals = {"category": category, **{k: v for k, v in ctx.items() if isinstance(v, str)}, **(values or {})}
    return prov, P.join(r["root"], expand(r["structure"], vals), relpath)


# ------------------------------------------------------------------ comprobar
def problems(cfg: dict) -> list[str]:
    out = []
    ids = set()
    for a in cfg.get("accounts", []):
        if a["id"] in ids:
            out.append(f"Cuenta repetida: {a['id']}")
        ids.add(a["id"])
        if a.get("provider") not in P.PROVIDERS:
            out.append(f"Cuenta «{a['id']}»: proveedor desconocido «{a.get('provider')}»")
        elif a.get("provider") in ("local", "synced") and not os.path.isdir(a.get("root") or ""):
            out.append(f"Cuenta «{a.get('label') or a['id']}»: no existe la carpeta {a.get('root')}")
    for r in cfg.get("rules", []):
        rid = r.get("id")
        lv = r.get("level", "global")
        if lv not in LEVELS:
            out.append(f"Regla {rid}: nivel desconocido «{lv}»")
        elif lv != "global" and not r.get("key"):
            out.append(f"Regla {rid}: falta a qué {lv} se aplica")
        cat = r.get("category", "*")
        if cat != "*" and not (cat in CATEGORIES or (cat.endswith(".*") and
                                                     any(c.startswith(cat[:-1]) for c in CATEGORIES))):
            out.append(f"Regla {rid}: categoría desconocida «{cat}»")
        acc = (r.get("target") or {}).get("account")
        if acc and acc not in ids:
            out.append(f"Regla {rid}: la cuenta «{acc}» no existe")
        if "mode" in r and r["mode"] not in MODES and r["mode"] not in MODE_ALIASES:
            out.append(f"Regla {rid}: modo desconocido «{r['mode']}»")
        if "keep_local" in r and r["keep_local"] not in KEEP_LOCAL:
            out.append(f"Regla {rid}: copia local desconocida «{r['keep_local']}»")
        if "versions" in r and (not isinstance(r["versions"], int) or r["versions"] < 0):
            out.append(f"Regla {rid}: el número de versiones tiene que ser 0 o más")
        for ph in _PH.findall((r.get("target") or {}).get("structure", "")):
            if ph not in PLACEHOLDERS:
                out.append(f"Regla {rid}: «{{{ph}}}» no se puede usar en la estructura")
        try:
            P.clean_path((r.get("target") or {}).get("root", ""))
        except P.PathError as e:
            out.append(f"Regla {rid}: {claro(e)}")
    return out

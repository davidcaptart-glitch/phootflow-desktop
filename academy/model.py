"""ACADEMY: modelo de tutoriales, fuentes y categorías (sin Qt).

Un tutorial es una ficha JSON: qué enseña, para qué entorno y workspace, con qué acciones reales de PhootFlow
(ids del registro común, `actions/`), cuánto se tarda, qué se consigue y de dónde sale (sus fuentes: un vídeo
externo, una guía propia…). El cuerpo es Markdown. Las recetas reproducibles llegan en la entrega C1 y aquí solo
se referencian por id.

Del contenido externo se guarda la URL y sus datos, **nunca** el vídeo ni una copia del contenido
(`docs/academy_arquitectura.md` §7). Los textos que vienen de fuera son datos: aquí nada se ejecuta.

Las categorías no están en el código: salen de `assets/academy/categorias.json` y de las del usuario.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
import unicodedata
from urllib.parse import urlparse

import derechos as D

SCHEMA = 1
LEVELS = ("inicial", "intermedio", "avanzado")
ORIGINS = ("incluida", "propia", "importada", "comunidad")
PLATFORMS = ("youtube", "instagram", "vimeo", "tiktok", "phootflow", "web")
EMBED = ("allowed", "link_only", "unknown")       # si la plataforma deja incrustar; hoy siempre se abre fuera
AVAILABILITY = ("unknown", "ok", "missing")
SHELL_ENV = "shell"

_HOSTS = {"youtube.com": "youtube", "youtu.be": "youtube", "instagram.com": "instagram", "vimeo.com": "vimeo",
          "tiktok.com": "tiktok"}
# Instagram y TikTok no dan sus datos sin una app registrada: solo enlace (§7)
_EMBED_DEFAULT = {"youtube": "allowed", "vimeo": "allowed", "instagram": "link_only", "tiktok": "link_only",
                  "phootflow": "link_only", "web": "link_only"}

_TUT_LISTS = ("categories", "envs", "workspaces", "actions", "techniques", "programs", "recipes", "tags")


def fold(s: str) -> str:
    """Minúsculas y sin acentos, para buscar."""
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if unicodedata.category(c) != "Mn")


def slug(s: str, size: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", fold(s)).strip("-")
    return s[:size].strip("-") or "tutorial"


def make_id(title: str, salt: str = "") -> str:
    """«mascara-de-capa-en-edits-3f9a1c»: legible y sin choques entre dos fichas con el mismo título."""
    h = hashlib.sha1(f"{title}|{salt}".encode("utf-8")).hexdigest()[:6] if salt else secrets.token_hex(3)
    return f"{slug(title)}-{h}"


# ------------------------------------------------------------------ fuentes

def platform_for(url: str) -> str:
    """Plataforma por el dominio de la URL; «web» si no se conoce."""
    host = (urlparse(url).hostname or "").lower()
    for dom, p in _HOSTS.items():
        if host == dom or host.endswith("." + dom):
            return p
    return "web"


def valid_url(url: str) -> bool:
    u = urlparse(url or "")
    return u.scheme in ("http", "https") and bool(u.hostname)


def new_source(url: str, **kw) -> dict:
    p = kw.pop("platform", None) or platform_for(url)
    src = {"url": url.strip(), "platform": p, "creator": "", "title": "", "description": "", "thumbnail": "",
           "duration": None, "embed": _EMBED_DEFAULT.get(p, "unknown"), "availability": "unknown",
           "fetched": None, "license_note": ""}
    src.update(kw)
    return src


def clean_source(s) -> dict | None:
    if not isinstance(s, dict) or not isinstance(s.get("url"), str):
        return None
    base = new_source(s["url"], platform=s.get("platform") if s.get("platform") in PLATFORMS else None)
    for k in ("creator", "title", "description", "thumbnail", "license_note"):
        if isinstance(s.get(k), str):
            base[k] = s[k]
    if isinstance(s.get("duration"), (int, float)) and s["duration"] >= 0:
        base["duration"] = float(s["duration"])
    if s.get("embed") in EMBED:
        base["embed"] = s["embed"]
    if s.get("availability") in AVAILABILITY:
        base["availability"] = s["availability"]
    if isinstance(s.get("fetched"), (int, float)):
        base["fetched"] = float(s["fetched"])
    return base


# ------------------------------------------------------------------ tutoriales

def new_tutorial(title: str, **kw) -> dict:
    now = time.time()
    t = {"id": kw.pop("id", None) or make_id(title), "schema": SCHEMA, "title": title.strip(), "summary": "",
         "body_md": "", "level": "inicial", "minutes": None, "result": "", "author": "", "origin": "propia",
         "premium": False, "version": 1, "created": now, "modified": now}
    for k in _TUT_LISTS:
        t[k] = []
    t["sources"] = []
    t.update(kw)
    return clean_tutorial(t)


def migrate(t: dict) -> dict:
    """Pone al día fichas antiguas. Hoy solo hay el esquema 1: una ficha sin `schema` es del 1."""
    t = dict(t)
    t.setdefault("schema", SCHEMA)
    return t


def _str_list(v) -> list[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    return list(dict.fromkeys(x.strip() for x in v if isinstance(x, str) and x.strip()))


def clean_tutorial(t: dict) -> dict:
    """Tipos correctos y valores dentro de lo permitido, sin perder las claves que no se conocen (una versión
    futura puede traer más)."""
    t = migrate(t)
    out = dict(t)
    out["id"] = str(t.get("id") or make_id(str(t.get("title", ""))))
    for k in ("title", "summary", "body_md", "result", "author"):
        out[k] = t[k].strip() if isinstance(t.get(k), str) else ""
    out["level"] = t.get("level") if t.get("level") in LEVELS else "inicial"
    out["origin"] = t.get("origin") if t.get("origin") in ORIGINS else "propia"
    m = t.get("minutes")
    out["minutes"] = int(m) if isinstance(m, (int, float)) and not isinstance(m, bool) and 0 < m < 100000 else None
    out["premium"] = bool(t.get("premium", False))
    v = t.get("version")
    out["version"] = int(v) if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 1
    for k in ("created", "modified"):
        out[k] = float(t[k]) if isinstance(t.get(k), (int, float)) else time.time()
    for k in _TUT_LISTS:
        out[k] = _str_list(t.get(k))
    out["sources"] = [s for s in (clean_source(x) for x in (t.get("sources") or [])) if s]
    return out


def validate(t: dict, categories: dict | None = None, workspaces=None, action_exists=None) -> list[str]:
    """Problemas de una ficha (vacía = bien). Lo desconocido se avisa, no se borra: una categoría o una acción
    puede llegar en una versión posterior. `categories`: {id: categoría}; `workspaces`: ids conocidos;
    `action_exists(id) -> bool`."""
    p = []
    if not re.match(r"^[a-z0-9][a-z0-9\-]{0,80}$", t.get("id", "")):
        p.append(f"id no válido: {t.get('id')!r}")
    if not t.get("title"):
        p.append("sin título")
    if not t.get("summary") and not t.get("body_md") and not t.get("sources"):
        p.append("sin contenido: ni resumen, ni guía, ni fuente")
    import video_shell
    for e in t.get("envs", []):
        if e not in D.APP_ENVIRONMENTS and e != SHELL_ENV and not video_shell.has(e):
            p.append(f"entorno desconocido: {e}")
    if workspaces is not None:
        p += [f"workspace desconocido: {w}" for w in t.get("workspaces", []) if w not in workspaces]
    if categories is not None:
        p += [f"categoría desconocida: {c}" for c in t.get("categories", []) if c not in categories]
    if action_exists is not None:
        p += [f"acción desconocida: {a}" for a in t.get("actions", []) if not action_exists(a)]
    for s in t.get("sources", []):
        if not valid_url(s["url"]):
            p.append(f"URL no válida: {s['url']!r}")
        elif s["platform"] != "phootflow" and not (s["creator"] or s["title"]):
            p.append(f"fuente sin autor ni título (atribución): {s['url']}")
    return p


# ------------------------------------------------------------------ categorías

def clean_categories(items) -> dict[str, dict]:
    """{id: {id, name, parent, icon, order}} en orden; se descartan las rotas y los ciclos de padres."""
    out: dict[str, dict] = {}
    for c in items or []:
        if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not isinstance(c.get("name"), str):
            continue
        cid = c["id"].strip()
        if not re.match(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$", cid):
            continue
        out[cid] = {"id": cid, "name": c["name"].strip() or cid, "parent": c.get("parent") or None,
                    "icon": c.get("icon") or "", "order": c.get("order") if isinstance(c.get("order"), int) else 0}
    for cid, c in out.items():   # padre desconocido o ciclo → raíz
        seen, p = {cid}, c["parent"]
        while p is not None:
            if p not in out or p in seen:
                c["parent"] = None
                break
            seen.add(p)
            p = out[p]["parent"]
    return dict(sorted(out.items(), key=lambda kv: (kv[1]["order"], kv[1]["name"])))


def descendants(categories: dict, cid: str) -> set[str]:
    """La categoría y todas las que cuelgan de ella."""
    out, todo = {cid}, [cid]
    while todo:
        cur = todo.pop()
        for k, c in categories.items():
            if c["parent"] == cur and k not in out:
                out.add(k)
                todo.append(k)
    return out


def roots(categories: dict) -> list[dict]:
    return [c for c in categories.values() if c["parent"] is None]


def children(categories: dict, cid: str) -> list[dict]:
    return [c for c in categories.values() if c["parent"] == cid]


# ------------------------------------------------------------------ buscar

def _hay(t: dict) -> str:
    parts = [t["title"], t["summary"], t["result"], t["author"], *t["techniques"], *t["programs"], *t["tags"],
             *t["categories"], *t["actions"]]
    parts += [x for s in t["sources"] for x in (s["creator"], s["title"])]
    return fold(" ".join(parts))


def matches(t: dict, text: str = "", env: str | None = None, workspace: str | None = None,
            category: str | None = None, level: str | None = None, program: str | None = None,
            categories: dict | None = None, free_only: bool = False) -> bool:
    """Filtros de la biblioteca. `category` incluye sus subcategorías si se pasan las `categories`."""
    if env and env not in t["envs"]:
        return False
    if workspace and workspace not in t["workspaces"]:
        return False
    if level and t["level"] != level:
        return False
    if program and fold(program) not in {fold(p) for p in t["programs"]}:
        return False
    if free_only and t["premium"]:
        return False
    if category:
        cats = descendants(categories, category) if categories else {category}
        if not cats & set(t["categories"]):
            return False
    words = fold(text).split()
    if words:
        hay = _hay(t)
        return all(w in hay for w in words)
    return True


def search(tutorials, **filters) -> list[dict]:
    """Los que pasan los filtros; con texto, primero los que lo tienen en el título."""
    out = [t for t in tutorials if matches(t, **filters)]
    words = fold(filters.get("text") or "").split()
    if words:
        out.sort(key=lambda t: (not all(w in fold(t["title"]) for w in words), fold(t["title"])))
    return out


def related(t: dict, tutorials, n: int = 5) -> list[dict]:
    """Los que más comparten con `t`: acciones y técnicas pesan más que categorías y entornos."""
    def score(o):
        return (3 * len(set(t["actions"]) & set(o["actions"])) + 3 * len(set(t["techniques"]) & set(o["techniques"]))
                + 2 * len(set(t["categories"]) & set(o["categories"])) + len(set(t["envs"]) & set(o["envs"]))
                + len(set(t["workspaces"]) & set(o["workspaces"])))
    scored = [(score(o), o) for o in tutorials if o["id"] != t["id"]]
    return [o for s, o in sorted(scored, key=lambda x: (-x[0], fold(x[1]["title"]))) if s > 0][:n]

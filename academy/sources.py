"""ACADEMY: datos de las fuentes externas (sin Qt). Entrega B3 de `docs/academy_arquitectura.md` §7.

Solo se piden por los servicios **oEmbed públicos** que no necesitan clave ni cuenta: YouTube y Vimeo. Instagram
y TikTok quedan como enlace y sus datos se escriben a mano. Lo único que sale del equipo es la URL del vídeo.

Qué se guarda: título, autor, duración (si la da), si sigue disponible y la **dirección** de la miniatura. La
miniatura no se guarda en disco: la ficha la pide al verse y la tiene en memoria mientras el programa está abierto.
Del contenido no se descarga ni se copia nada.

La respuesta de fuera es un dato no fiable: se lee como JSON con tamaño máximo, solo campos de texto con longitud
limitada, la miniatura solo de hosts conocidos por https, y el campo `html` (el reproductor) se ignora siempre.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlunparse

from academy import model as M

OEMBED = {"youtube": "https://www.youtube.com/oembed?format=json&url=",
          "vimeo": "https://vimeo.com/api/oembed.json?url="}
THUMB_HOSTS = ("i.ytimg.com", "img.youtube.com", "i.vimeocdn.com")
MAX_JSON = 256 * 1024
MAX_THUMB = 2 * 1024 * 1024
UA = "PhootFlow-Academy"

# estados de una consulta
OK, MISSING, UNSUPPORTED, OFFLINE, ERROR = "ok", "missing", "unsupported", "offline", "error"
STATUS_TEXT = {OK: "Datos actualizados.", MISSING: "El vídeo no está disponible (borrado o privado).",
               UNSUPPORTED: "Esta plataforma no da sus datos sin una cuenta: escríbelos a mano.",
               OFFLINE: "Sin conexión: se mantienen los datos guardados.", ERROR: "La plataforma respondió algo raro."}

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


def canonical(url: str) -> str:
    """Quita lo que no identifica el vídeo (rastreo, `si=`, `feature=`) y unifica las formas de YouTube
    (youtu.be/ID, /shorts/ID, /embed/ID, m.youtube.com) en `https://www.youtube.com/watch?v=ID`."""
    url = (url or "").strip()
    if not M.valid_url(url):
        return url
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if M.platform_for(url) == "youtube":
        vid = None
        if host == "youtu.be":
            vid = u.path.strip("/").split("/")[0]
        else:
            parts = [p for p in u.path.split("/") if p]
            if parts and parts[0] in ("shorts", "embed", "live", "v") and len(parts) > 1:
                vid = parts[1]
            else:
                vid = (parse_qs(u.query).get("v") or [None])[0]
        if vid and _YT_ID.match(vid):
            return f"https://www.youtube.com/watch?v={vid}"
        return url
    keep = [(k, v) for k, vs in parse_qs(u.query, keep_blank_values=True).items() for v in vs
            if not (k.startswith("utm_") or k in ("si", "feature", "igsh", "igshid", "fbclid", "_r", "_t"))]
    return urlunparse((u.scheme, u.netloc, u.path, "", urlencode(keep), ""))


def _open(url: str, timeout: float, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, image/*"})
    if opener is not None:
        return opener(req, timeout)
    import net
    return net.urlopen(req, timeout=timeout)


def _read(resp, limit: int) -> bytes:
    data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError("respuesta demasiado grande")
    return data


def _text(v, size: int) -> str:
    if not isinstance(v, str):
        return ""
    v = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]+", " ", v)).strip()
    return v[:size]


def thumb_ok(url) -> bool:
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    host = (urlparse(url).hostname or "").lower()
    return host in THUMB_HOSTS


def fetch_metadata(src: dict, opener=None, endpoints: dict | None = None, timeout: float = 10,
                   overwrite: bool = False) -> tuple[dict, str]:
    """(fuente actualizada, estado). Sin conexión o con error, la fuente vuelve como estaba (más `fetched`).
    `overwrite`: sustituye el autor y el título escritos a mano; si no, solo rellena los vacíos."""
    src = M.clean_source(src) or {}
    if not src:
        return src, ERROR
    endpoints = OEMBED if endpoints is None else endpoints
    url = canonical(src["url"])
    if src["platform"] not in endpoints:
        return src, UNSUPPORTED
    try:
        with _open(endpoints[src["platform"]] + quote(url, safe=""), timeout, opener) as r:
            data = json.loads(_read(r, MAX_JSON).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404, 410):   # privado, borrado o sin permiso para insertar
            return {**src, "availability": "missing", "fetched": time.time()}, MISSING
        return src, ERROR
    except (urllib.error.URLError, TimeoutError, OSError):
        return src, OFFLINE
    except ValueError:
        return src, ERROR
    if not isinstance(data, dict):
        return src, ERROR
    out = dict(src, availability="ok", fetched=time.time())
    title, author = _text(data.get("title"), 300), _text(data.get("author_name"), 200)
    if title and (overwrite or not out["title"]):
        out["title"] = title
    if author and (overwrite or not out["creator"]):
        out["creator"] = author
    if thumb_ok(data.get("thumbnail_url")):
        out["thumbnail"] = data["thumbnail_url"]
    d = data.get("duration")
    if isinstance(d, (int, float)) and not isinstance(d, bool) and 0 < d < 100 * 3600:
        out["duration"] = float(d)
    return M.clean_source(out), OK


def refresh_tutorial(store, tid: str, opener=None, endpoints: dict | None = None) -> tuple[dict, list[str]]:
    """Actualiza las fuentes de un tutorial y lo guarda si cambió algo. (tutorial, estados por fuente).
    Uno incluido sin copia del usuario no se guarda (no se crea una copia solo por esto): vuelve actualizado."""
    t = store.get(tid)
    if t is None:
        raise KeyError(tid)
    states, sources = [], []
    for s in t["sources"]:
        new, st = fetch_metadata(s, opener, endpoints)
        states.append(st)
        sources.append(new)
    if sources != t["sources"]:
        if store.is_builtin(tid) and not store.is_user(tid):
            t = {**t, "sources": sources}
        else:
            t = store.save({**t, "sources": sources})
    return t, states


_THUMBS: dict[str, bytes] = {}   # solo en memoria: no se guarda en disco


def fetch_thumbnail(url: str, opener=None, timeout: float = 10) -> bytes | None:
    """Los bytes de la miniatura para enseñarla (no se guarda). None si no es de un host conocido o falla."""
    if not thumb_ok(url):
        return None
    if url in _THUMBS:
        return _THUMBS[url]
    try:
        with _open(url, timeout, opener) as r:
            data = _read(r, MAX_THUMB)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    if not data.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF")):   # JPEG, PNG o WebP
        return None
    if len(_THUMBS) > 200:
        _THUMBS.clear()
    _THUMBS[url] = data
    return data

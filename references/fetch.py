"""Descargar una imagen de referencia por URL (sin Qt).

Reglas: solo http(s) (también al redirigir), como mucho `MAX_BYTES`, y solo si los primeros bytes son de una imagen
conocida (`kind_of`: JPEG, PNG, GIF, WebP, BMP, TIFF, AVIF/HEIC). Nada se ejecuta ni se descomprime: los bytes se
devuelven tal cual y quien llama los guarda con su extensión (`EXT`). Sin red o con un error, `FetchError` con un
motivo legible.
"""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request

MAX_BYTES = 30 * 1024 * 1024
TIMEOUT = 20
EXT = {"jpeg": ".jpg", "png": ".png", "gif": ".gif", "webp": ".webp", "bmp": ".bmp", "tiff": ".tif",
       "avif": ".avif", "heic": ".heic"}
UA = "PhootFlow/referencias"


class FetchError(Exception):
    pass


def kind_of(head: bytes) -> str | None:
    """Tipo de imagen por la cabecera, o None."""
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:2] == b"BM":
        return "bmp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
            return "heic"
    return None


def check_url(url: str) -> str:
    p = urllib.parse.urlparse((url or "").strip())
    if p.scheme not in ("http", "https") or not p.netloc:
        raise FetchError("Solo se descargan enlaces http:// o https://")
    return p.geturl()


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, max_bytes: int = MAX_BYTES, timeout: float = TIMEOUT) -> tuple[bytes, str, str]:
    """(bytes, tipo, url final). Lanza `FetchError` si no es una imagen, es demasiado grande o no se puede."""
    url = check_url(url)
    opener = urllib.request.build_opener(_SafeRedirect())
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*"})
    try:
        with opener.open(req, timeout=timeout) as r:
            final = r.geturl()
            check_url(final)
            n = r.headers.get("Content-Length")
            if n and n.isdigit() and int(n) > max_bytes:
                raise FetchError(f"La imagen pesa más de {max_bytes // (1024 * 1024)} MB")
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and not (ctype.startswith("image/") or ctype == "application/octet-stream"):
                raise FetchError("El enlace no es una imagen (es una página u otro archivo)")
            data = r.read(max_bytes + 1)
    except FetchError:
        raise
    except urllib.error.HTTPError as e:
        raise FetchError(f"El servidor respondió {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise FetchError("No se pudo descargar: sin conexión o el enlace no responde") from e
    if len(data) > max_bytes:
        raise FetchError(f"La imagen pesa más de {max_bytes // (1024 * 1024)} MB")
    kind = kind_of(data[:32])
    if not kind:
        raise FetchError("Lo descargado no es una imagen que PhootFlow sepa abrir")
    return data, kind, final


def site_of(url: str) -> str:
    host = urllib.parse.urlparse(url or "").hostname or ""
    return host[4:] if host.startswith("www.") else host

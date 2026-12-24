"""El paquete `.pfscan` que manda el móvil: un ZIP con `scan.json` y las fotos, cada una con su SHA-256 (sin Qt).

    r = read(ruta, key=…)  →  Arrival: fotos buenas, las que faltan y las que han llegado mal, con su motivo

Con rostro o cuerpo va cifrado: `sobre.json` solo dice con qué emparejamiento, y todo lo demás, incluido `scan.json`, va con AES-GCM (`crypt`).
Nada del paquete se descomprime en el disco ni se usa como ruta: los nombres se comprueban uno a uno.
"""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field

from scan import crypt as X
from scan import photo as PH
from scan.cameras import ScanError

SCHEMA, VERSION = "phootflow-scan", 1
KINDS = {"object": "Objeto", "forearm": "Antebrazo", "face": "Rostro"}
PRIVATE = ("forearm", "face")
NAME = re.compile(r"fotos/[0-9]{4}\.jpg")
MOST, MOST_JSON = 400, 4_000_000
WHERE = ("lap", "yaw", "pitch", "sharp", "at")                # lo que el móvil cuenta de cada foto, en números


@dataclass
class Arrival:
    info: dict
    photos: dict[str, bytes] = field(default_factory=dict)    # nombre → JPEG ya limpio
    bad: list[dict] = field(default_factory=list)             # {"file", "why"}

    @property
    def expected(self) -> int:
        return len(self.info["photos"])

    def text(self) -> str:
        n, all_ = len(self.photos), self.expected
        if n == all_:
            return f"Han llegado las {n} fotos."
        miss = ", ".join(f"{b['file'].split('/')[-1]} ({b['why']})" for b in self.bad[:6])
        return f"Han llegado {n} de {all_} fotos. Faltan: {miss}{' y más' if len(self.bad) > 6 else ''}."


def _number(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12 else None


def clean_info(d) -> dict:
    """`scan.json` comprobado: solo lo que se conoce. Lanza `ScanError` si no es un escaneo."""
    if not isinstance(d, dict) or d.get("schema") != SCHEMA:
        raise ScanError("Este archivo no es un escaneo de PhootFlow.")
    if not isinstance(d.get("version"), int) or d["version"] > VERSION:
        raise ScanError("Este escaneo es de una versión más nueva de PhootFlow. Actualiza el programa.")
    if d.get("kind") not in KINDS:
        raise ScanError("Este escaneo es de un tipo que no se conoce.")
    out = {"schema": SCHEMA, "version": VERSION, "kind": d["kind"], "photos": [], "id": "", "extends": ""}
    for k in ("id", "extends"):
        v = d.get(k)
        out[k] = v if isinstance(v, str) and re.fullmatch(r"[0-9A-Za-z-]{8,64}", v) else ""
    for k in ("name", "device", "camera"):
        out[k] = " ".join(str(d.get(k) or "").split())[:80]
    rows, seen = d.get("photos"), set()
    if not isinstance(rows, list) or not 1 <= len(rows) <= MOST:
        raise ScanError("Este escaneo no trae fotos." if not rows else "Este escaneo trae demasiadas fotos.")
    for r in rows:
        if not (isinstance(r, dict) and isinstance(r.get("file"), str) and NAME.fullmatch(r["file"]) and r["file"] not in seen
                and isinstance(r.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", r["sha256"])):
            raise ScanError("La lista de fotos de este escaneo está dañada.")
        seen.add(r["file"])
        out["photos"].append({"file": r["file"], "sha256": r["sha256"], **{k: _number(r.get(k)) for k in WHERE if _number(r.get(k)) is not None}})
    c = d.get("consent")
    if out["kind"] in PRIVATE:
        if not (isinstance(c, dict) and c.get("adult") is True and c.get("agrees") is True):
            raise ScanError("Este escaneo es de una persona y no trae su permiso. No se ha guardado nada.")
        out["consent"] = {"adult": True, "agrees": True, "who": " ".join(str(c.get("who") or "").split())[:80], "at": str(c.get("at") or "")[:32]}
    return out


def check(row: dict, data: bytes) -> bytes:
    """La foto limpia, si es la que dice la lista."""
    if not data:
        raise PH.BadPhoto("está vacía")
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise PH.BadPhoto("ha llegado cambiada o cortada")
    return PH.clean(data)[0]


def _entry(z: zipfile.ZipFile, name: str, most: int) -> bytes | None:
    try:
        i = z.getinfo(name)
    except KeyError:
        return None
    if i.file_size > most:
        raise ScanError("Este escaneo trae un archivo demasiado grande.")
    try:
        with z.open(i) as f:
            return f.read(most + 1)
    except (zipfile.BadZipFile, EOFError, OSError, RuntimeError, NotImplementedError, ValueError):
        return b""


def _json(b: bytes | None) -> dict:
    try:
        return json.loads((b or b"").decode("utf-8"))
    except ValueError:
        raise ScanError("Este escaneo está dañado o a medias. Vuelve a pasarlo desde el móvil.") from None


def read(path: str, key=None) -> Arrival:
    """`key(emparejamiento)` → la clave de ese móvil, o None. Un paquete a medias da lo que ha llegado y lo que falta."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise ScanError("Este escaneo está dañado o a medias. Vuelve a pasarlo desde el móvil.") from None
    with z:
        cover = _entry(z, "sobre.json", MOST_JSON)
        k = None
        if cover is not None:
            pair = str(_json(cover).get("pair") or "")
            k = key(pair) if key else None
            if not k:
                raise ScanError("Este escaneo va cifrado para otro PC, o su permiso ha caducado. Empareja el móvil otra vez y vuelve a enviarlo.")

        def take(name: str, most: int) -> bytes | None:
            b = _entry(z, name, most + X.NONCE + X.TAG)
            if b is None or k is None:
                return b
            try:
                return X.unseal(k, b, name.encode())
            except X.CryptError:
                return b""

        info = clean_info(_json(take("scan.json", MOST_JSON)))
        if info["kind"] in PRIVATE and k is None:
            raise ScanError("Un rostro o un cuerpo tienen que venir cifrados. No se ha guardado nada.")
        a = Arrival(info)
        for row in info["photos"]:
            b = take(row["file"], PH.MOST_BYTES)
            try:
                if b is None:
                    raise PH.BadPhoto("no ha llegado")
                a.photos[row["file"]] = check(row, b)
            except PH.BadPhoto as e:
                a.bad.append({"file": row["file"], "why": str(e)})
    return a


def write(path: str, info: dict, photos: dict[str, bytes], key: bytes | None = None, pair: str = "") -> None:
    """El mismo paquete, escrito aquí (pruebas y copias)."""
    d = dict(info, schema=SCHEMA, version=VERSION, photos=[dict(r, sha256=r.get("sha256") or hashlib.sha256(photos[r["file"]]).hexdigest()) for r in info["photos"]])
    put = (lambda n, b: X.seal(key, b, n.encode())) if key else (lambda n, b: b)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        if key:
            z.writestr("sobre.json", json.dumps({"schema": SCHEMA, "version": VERSION, "pair": pair}))
        z.writestr("scan.json", put("scan.json", json.dumps(d, ensure_ascii=False).encode()))
        for n, b in photos.items():
            z.writestr(n, put(n, b))

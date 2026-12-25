"""SPORTS STUDIO: reconocer a cada deportista por fotos suyas de referencia (D-312, D-315; sin Qt).

El fotógrafo carga de 1 a `MAX_REFS` fotos suyas y el programa **propone** quién es en las fotos de los partidos. Todo
en este PC y con los modelos que ya tiene Events (YuNet para encontrar caras, SFace para describirlas): nada nuevo.

Reglas, comprobadas aquí y no solo en la ventana:

- Nada sin `active(doc)`: el interruptor del club **y** el general de PhootFlow (`engine.faces_enabled`, Ajustes ›
  Privacidad), los dos encendidos de fábrica. No se exige el permiso de nadie (D-348: es cosa de quien usa el programa),
  pero a quien está marcado «No reconocer» (`SM.can_recognize`) ni se le guarda una referencia ni se le propone.
- El modelo (39 MB) se baja la primera vez que hace falta (`ensure`); sin él, lo demás de SPORTS funciona.
- Referencias = vectores de SFace (nunca la foto ni el recorte), cifrados con DPAPI (`storage.secrets.SecretFile`)
  en `<cfg>/sports/caras/<club>.bin`: fuera del `.pfsports` (no viajan al exportar ni al duplicar), fuera de
  `personas/conocidas.json`, de la nube y de los registros. El `log` del club apunta el hecho, nunca el dato.
- Una foto de referencia se rechaza, diciendo por qué, si no tiene cara, si tiene varias y no se ha elegido cual,
  si la cara es pequeña o si está borrosa.
- En los partidos se compara solo con los deportistas de los equipos de ese evento que tienen referencia. Las caras de los demás se comparan en memoria y se tiran: ni vector, ni recorte, ni recuento. No se usan
  los vectores que pueda traer `analisis.json` de Events: se calculan aquí, de la vista previa, y se olvidan.
- Siempre sugerencia (`sports.assign`, origen `face`) con su confianza y motivo; lo rechazado no vuelve y lo
  confirmado no se toca. Si la cara se parece casi igual a dos deportistas (hermanos), se proponen los dos y se dice.
- `sync`: marcar «No reconocer» (o retirar el permiso), dar de baja, quitar la ficha, apagar el club o acabar la
  temporada (`_expired`) borran su referencia y sus sugerencias por cara sin confirmar. En lo que ya decidió la persona se queda
  la decisión y se quita lo que salió de su cara (parecido y motivo). `forget_groups` quita además los grupos en
  revisión, donde también puede estar; `forget_club`, al borrar el club; `leftovers` dice qué queda en el disco.

Lo que no se puede medir sin caras reales (y no hay ninguna en el repositorio): los umbrales `MATCH`, `MARGIN`,
`MIN_SIDE` y `MIN_BLUR` vienen de SFace en LFW y de `people.py`; falta comprobarlos con fotos de partidos.
"""
from __future__ import annotations

import base64
import datetime as dt
import os
from dataclasses import dataclass, field

import numpy as np

import sports.assign as SA
import sports.model as SM
from storage.secrets import SecretError, SecretFile
from workspaces import photo_sessions as PS

ENTROPY = b"PhootFlow-sports-faces-v1"
VERSION = 1
MAX_REFS = 5            # fotos de referencia por deportista
MIN_SIDE = 80           # lado mínimo de la cara en px (en la foto a ≤ 1600 px) para servir de referencia
MIN_BLUR = 60.0         # nitidez mínima (varianza del laplaciano en la cara alineada de 112 px)
MIN_SCORE = 0.75        # confianza de YuNet
MATCH = 0.45            # parecido mínimo (coseno de SFace) para proponer a alguien (people.KNOWN)
MARGIN = 0.05           # si el segundo se queda a menos de esto, son «parecidos» y se proponen los dos
MAX_SIDE = 1600         # la foto de referencia se reduce a esto antes de buscar la cara


# ------------------------------------------------------------------ interruptores
def global_on() -> bool:
    import engine as E
    return E.faces_enabled()


def active(doc: dict) -> bool:
    """El club lo tiene encendido y PhootFlow también."""
    return bool(doc["privacy"]["face_recognition"]) and global_on()


GET_TEXT = "Bajando lo que hace falta para reconocer caras (39 MB, solo esta vez)…"
NO_MODEL = ("No se ha podido bajar el modelo que hace falta para reconocer caras (39 MB). Comprueba la conexión y prueba otra "
            "vez. Lo demás de SPORTS funciona igual.")


def ready() -> bool:
    import engine as E
    return bool(E.FACES.get("ready"))


def ensure(cfg: str, progress=None) -> bool:
    """El modelo de caras, listo para usar; si no está en el equipo, lo baja (`progress(hecho, total)`). Tarda: en un
    hilo. False si no se ha podido o si las caras están apagadas."""
    import engine as E
    return global_on() and (ready() or E.setup_faces(os.path.join(cfg, "modelos"), progress))


# ------------------------------------------------------------------ describir caras (YuNet + SFace)
@dataclass
class Face:
    box: tuple                  # x, y, ancho, alto en px de la imagen dada
    side: float
    blur: float
    emb: np.ndarray = field(repr=False)


def _rgb8(img) -> np.ndarray:
    if isinstance(img, str):
        import cv2
        try:
            bgr = cv2.imdecode(np.fromfile(img, np.uint8), cv2.IMREAD_COLOR)
        except OSError:
            bgr = None
        if bgr is None:
            raise ValueError("No se puede leer la imagen.")
        img = bgr[..., ::-1]
    a = np.asarray(img)
    if a.dtype != np.uint8:
        a = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=2)
    return np.ascontiguousarray(a[..., :3])


def describe(img) -> list[Face]:
    """Caras de la imagen con su vector (en memoria). Necesita el modelo SFace de Events (`E.setup_faces`)."""
    import cv2

    import engine as E
    if not E.FACES.get("ready"):
        raise RuntimeError(NO_MODEL)
    rgb = _rgb8(img)
    h, w = rgb.shape[:2]
    s = min(1.0, MAX_SIDE / max(h, w))
    if s < 1:
        rgb = cv2.resize(rgb, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    raw = E.faces_raw_shared(rgb, MIN_SCORE)
    rec = E._sface()
    if rec is False:
        raise RuntimeError("No se puede cargar el modelo de caras.")
    bgr = np.ascontiguousarray(rgb[..., ::-1])
    out = []
    for r in raw:
        crop = rec.alignCrop(bgr, np.asarray(r, np.float32).reshape(1, -1))
        f = rec.feature(crop).reshape(-1).astype(np.float32)
        blur = float(cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var())
        x, y, fw, fh = (float(v) for v in r[:4])
        out.append(Face((x, y, fw, fh), min(fw, fh), blur, f / (np.linalg.norm(f) or 1.0)))
        del crop
    return out


# ------------------------------------------------------------------ almacén cifrado de referencias
def refs_path(cfg: str, club_id: str) -> str:
    return os.path.join(cfg, "sports", "caras", f"{club_id}.bin")


def _enc(v: np.ndarray) -> str:
    return base64.b64encode(np.asarray(v, np.float32).tobytes()).decode("ascii")


def _dec(s: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), np.float32).copy()


def _stamp(doc: dict, today: dt.date | None = None) -> dict:
    """De qué temporada y qué día es una referencia: con eso se sabe cuándo caduca."""
    return {"season": doc["current"], "day": (today or dt.date.today()).isoformat()}


def _expired(doc: dict, rec: dict, today: dt.date | None = None) -> bool:
    """¿Toca borrarla? Es de una temporada que no es la actual, la temporada ha acabado después de guardarla, o tiene más de
    un año. Las guardadas con la temporada ya acabada (se siguen repasando sus partidos) duran hasta la siguiente."""
    today = (today or dt.date.today()).isoformat()
    if rec.get("season") != doc["current"]:
        return True
    s = SM.item(doc, "seasons", doc["current"]) if doc["current"] else None
    day = rec.get("day") or ""
    return bool(s and s["end"] and day <= s["end"] < today) or day < SM._year_before(today)


def _read(cfg: str, club_id: str) -> dict:
    sf = SecretFile(refs_path(cfg, club_id), ENTROPY)
    try:
        d = sf.read()
    except SecretError:
        d = None      # ilegible (otro usuario de Windows, dañado): como si no hubiera nada
    if not isinstance(d, dict) or d.get("v") != VERSION:
        return {"v": VERSION, "athletes": {}}
    d["athletes"] = {k: x for k, x in (d.get("athletes") or {}).items()
                     if isinstance(x, dict) and isinstance(x.get("emb"), list)}
    for x in d["athletes"].values():
        if "season" not in x:                  # de antes de D-348: «firma|fecha|huella|temporada»
            old = str(x.pop("auth", "")).rsplit("|", 3)
            x["season"], x["day"] = (old[3], old[1]) if len(old) == 4 else ("", "")
    return d


def _write(cfg: str, club_id: str, d: dict) -> None:
    sf = SecretFile(refs_path(cfg, club_id), ENTROPY)
    if d["athletes"]:
        sf.write(d)
    else:
        sf.delete()          # sin nadie, ni el archivo


def ref_count(cfg: str, doc: dict, aid: str) -> int:
    return len(_read(cfg, doc["id"])["athletes"].get(aid, {}).get("emb", []))


@dataclass
class RefResult:
    ok: bool
    why: str = ""
    faces: list = field(default_factory=list)    # cajas de las caras si hay varias y hay que elegir


def add_reference(cfg: str, doc: dict, aid: str, img, pick: int | None = None, describer=describe) -> RefResult:
    """Añade una foto de referencia de un deportista (ruta o imagen RGB). `pick` = qué cara si hay varias. Solo se
    guarda el vector, cifrado; la foto no se copia. `describer` (img → [Face]) se cambia en las pruebas."""
    a = SM.item(doc, "athletes", aid)
    if a is None:
        raise KeyError(aid)
    if not active(doc):
        return RefResult(False, "El reconocimiento de caras está apagado (en el club o en PhootFlow).")
    ok, why = SM.can_recognize(doc, a)
    if not ok:
        return RefResult(False, why)
    sync(cfg, doc)
    d = _read(cfg, doc["id"])
    rec = d["athletes"].get(aid)
    if rec and len(rec["emb"]) >= MAX_REFS:
        return RefResult(False, f"Ya tiene {MAX_REFS} fotos de referencia: quita una antes.")
    try:
        faces = describer(img)
    except (ValueError, RuntimeError) as e:          # ilegible, o falta el modelo de caras
        return RefResult(False, str(e))
    if not faces:
        return RefResult(False, "No se ve ninguna cara.")
    if len(faces) > 1 and pick is None:
        return RefResult(False, f"Hay {len(faces)} caras: elige cuál es {a['name']}.", [f.box for f in faces])
    f = faces[pick or 0] if (pick or 0) < len(faces) else None
    if f is None:
        return RefResult(False, "Esa cara no está en la foto.")
    if f.side < MIN_SIDE:
        return RefResult(False, f"La cara es pequeña ({f.side:.0f} px): hace falta al menos {MIN_SIDE} px.")
    if f.blur < MIN_BLUR:
        return RefResult(False, "La cara está borrosa.")
    if rec is None:
        rec = d["athletes"][aid] = dict(_stamp(doc), emb=[])
    rec["emb"].append(_enc(f.emb))
    _write(cfg, doc["id"], d)
    SM.log(doc, "caras", f"{a['name']}: foto de referencia añadida ({len(rec['emb'])} de {MAX_REFS})")
    return RefResult(True)


def store_vectors(cfg: str, doc: dict, aid: str, embs: list) -> int:
    """Guarda como referencia los vectores dados (los mejores primero) hasta `MAX_REFS`, solo con el club encendido
    y si no está marcada «No reconocer». Devuelve cuántos se guardaron."""
    a = SM.item(doc, "athletes", aid)
    if a is None or not embs or not active(doc) or not SM.can_recognize(doc, a)[0]:
        return 0
    sync(cfg, doc)
    d = _read(cfg, doc["id"])
    rec = d["athletes"].get(aid)
    if rec is None:
        rec = d["athletes"][aid] = dict(_stamp(doc), emb=[])
    room = MAX_REFS - len(rec["emb"])
    new = [_enc(np.asarray(e, np.float32) / (np.linalg.norm(e) or 1.0)) for e in embs[:max(0, room)]]
    if not new:
        return 0
    rec["emb"] += new
    _write(cfg, doc["id"], d)
    return len(new)


def remove_reference(cfg: str, doc: dict, aid: str, index: int | None = None) -> int:
    """Quita una referencia (o todas con `index=None`). Devuelve cuántas quedan."""
    d = _read(cfg, doc["id"])
    rec = d["athletes"].get(aid)
    if not rec:
        return 0
    if index is None or len(rec["emb"]) <= 1:
        del d["athletes"][aid]
    elif 0 <= index < len(rec["emb"]):
        del rec["emb"][index]
    _write(cfg, doc["id"], d)
    a = SM.item(doc, "athletes", aid)
    SM.log(doc, "caras", f"{a['name'] if a else 'Deportista'}: foto de referencia quitada")
    return len(d["athletes"].get(aid, {}).get("emb", []))


# ------------------------------------------------------------------ borrar lo que ya no vale
def _purge_suggestions(doc: dict, keep: set) -> int:
    """Quita de las sesiones del club lo que salió de la cara de quien no está en `keep`: sus sugerencias por cara sin
    confirmar, y el parecido y el motivo de las demás. Lo que decidió la persona (sí o no) se queda como suyo."""
    n = 0
    for e in doc["events"]:
        for s in e["sessions"]:
            out = PS.out_dir(s)
            if not os.path.isfile(SA.path_of(out)):
                continue
            d = SA.load(out, club=doc["id"], event=e["id"])
            changed = False
            rows = []
            for x in d["assign"]:
                if x["kind"] == "athlete" and x["ref"] not in keep:
                    if x["state"] == "suggested" and x["source"] == "face":
                        n += 1
                        changed = True
                        continue
                    if x["source"] == "face":
                        x.update(source="manual", score=1.0 if x["state"] == "confirmed" else 0.0, note="")
                        changed = True
                    if "face" in x or "face_note" in x:
                        x.pop("face", None)
                        x.pop("face_note", None)
                        changed = True
                rows.append(x)
            if changed:
                d["assign"] = rows
                SA.save(out, d)
    return n


def sync(cfg: str, doc: dict, today: dt.date | None = None) -> dict:
    """Borra las referencias y las sugerencias por cara de quien ya no puede tenerlas («No reconocer», de
    baja, sin ficha, temporada acabada, o el club apagado). Idempotente: se llama al cambiar algo y antes de usar las referencias.
    Devuelve {"refs": deportistas borrados, "suggestions": sugerencias quitadas}."""
    d = _read(cfg, doc["id"])
    club_off = not doc["privacy"]["face_recognition"]
    keep = set() if club_off else {a["id"] for a in doc["athletes"] if SM.can_recognize(doc, a)[0]}
    gone = {aid for aid, rec in d["athletes"].items() if aid not in keep or _expired(doc, rec, today)}
    for aid in gone:
        del d["athletes"][aid]
    if gone or (not keep and os.path.isfile(refs_path(cfg, doc["id"]))):     # también un archivo que ya no se lee
        _write(cfg, doc["id"], d)
    n = _purge_suggestions(doc, keep - gone)
    if gone or n:
        SM.log(doc, "caras", f"Datos de caras borrados: {SM.count(len(gone), 'referencia')}, {SM.count(n, 'sugerencia')} sin confirmar"
               + (" (reconocimiento apagado)" if club_off else ""))
    return {"refs": len(gone), "suggestions": n}


def forget_groups(cfg: str, club_id: str) -> int:
    """Los grupos de caras en revisión de ese club, fuera del disco. Devuelve cuántos archivos."""
    d = os.path.dirname(refs_path(cfg, club_id))
    files = [f for f in os.listdir(d) if f.startswith(f"grupos_{club_id}_") and f.endswith((".bin", ".tmp"))] \
        if os.path.isdir(d) else []
    for f in files:
        os.remove(os.path.join(d, f))
    return len(files)


def leftovers(cfg: str, doc: dict, aid: str) -> list[str]:
    """Qué queda en el disco de la cara de esa persona, en palabras (vacío = nada). Una sesión en un disco que no está
    conectado no se puede mirar: se dice, y se borra cuando vuelva (`sync` al abrir el club)."""
    out = []
    try:
        d = SecretFile(refs_path(cfg, doc["id"]), ENTROPY).read()
        if aid in ((d or {}).get("athletes") or {}):
            out.append("sus fotos de referencia")
    except SecretError:
        out.append("un archivo de referencias que no se puede leer")
    folder = os.path.dirname(refs_path(cfg, doc["id"]))
    if os.path.isdir(folder) and any(f.startswith(f"grupos_{doc['id']}_") for f in os.listdir(folder)):
        out.append("los grupos de un partido sin terminar")
    away = 0
    for e in doc["events"]:
        for s in e["sessions"]:
            if not os.path.isdir(s["folder"]):
                away += 1
                continue
            rows = SA.load(PS.out_dir(s), club=doc["id"], event=e["id"])["assign"]
            if any(x["kind"] == "athlete" and x["ref"] == aid and (x["source"] == "face" or "face" in x)
                   for x in rows):
                out.append(f"propuestas por su cara en «{SM.event_title(doc, e)}»")
    if away:
        out.append("lo que haya en " + SM.count(away, "carpeta de fotos que ahora no está conectada", "carpetas de fotos que ahora no están conectadas"))
    return out


def forget_club(cfg: str, club_id: str) -> None:
    """Al borrar un club: sus referencias y sus grupos de caras en revisión fuera (la papelera del club no los lleva)."""
    SecretFile(refs_path(cfg, club_id), ENTROPY).delete()
    forget_groups(cfg, club_id)


# ------------------------------------------------------------------ proponer en los partidos
class Matcher:
    """Las referencias de los deportistas de un evento, en memoria mientras se clasifica. `suggest` mira las caras de
    una foto, propone y olvida. Se crea con `matcher` (None si no hay a quién buscar)."""

    def __init__(self, refs: dict, names: dict, describer=None):
        self.refs = refs                  # {deportista: matriz de vectores (n × 128)}
        self.names = names
        self.describer = describer or describe

    def suggest(self, d: dict, photo: str, img) -> set:
        """Sugerencias por cara en `photo` (en `d`, el `sports.json` de la sesión). Devuelve {("athlete", id)}."""
        try:
            faces = self.describer(img)
        except (ValueError, RuntimeError):
            return set()
        best: dict[str, tuple[float, str]] = {}
        for f in faces:
            sims = sorted(((float(np.max(m @ f.emb)), aid) for aid, m in self.refs.items()), reverse=True)
            del f           # la cara de esta foto: comparada y fuera (de nadie de la lista no queda nada)
            if not sims or sims[0][0] < MATCH:
                continue
            (s1, a1), rest = sims[0], sims[1:]
            twins = [(s, a) for s, a in rest if s >= MATCH and s1 - s < MARGIN]
            if not twins:
                why = f"Se parece a sus fotos de referencia ({s1:.0%})"
                if s1 > best.get(a1, (0.0, ""))[0]:
                    best[a1] = (s1, why)
                continue
            group = [(s1, a1)] + twins
            for s, aid in group:
                others = ", ".join(self.names[x] for _, x in group if x != aid)
                why = f"Se parece casi igual a {others}: revisa quién es ({s:.0%})"
                if s > best.get(aid, (0.0, ""))[0]:
                    best[aid] = (s, why)
        faces.clear()
        made = set()
        for aid, (score, why) in best.items():
            a = SA.find(d, photo, "athlete", aid)
            if a is not None and a["state"] == "suggested" and a["source"] != "face":
                a["face"], a["face_note"] = round(score, 3), why     # otra razón (dorsal): la cara la refuerza
            else:
                SA.suggest(d, photo, "athlete", aid, "face", score, note=why)
            made.add(("athlete", aid))
        return made


def matcher(cfg: str, doc: dict, event: dict, athletes: list[dict], describer=None,
            today: dt.date | None = None) -> Matcher | None:
    """Prepara la búsqueda por cara de un evento: solo `athletes` (los de los equipos del partido) con
    referencia y sin «No reconocer». None si está apagado o no hay nadie."""
    if not active(doc):
        return None
    sync(cfg, doc, today)
    stored = _read(cfg, doc["id"])["athletes"]
    refs, names = {}, {}
    for a in athletes:
        rec = stored.get(a["id"])
        if rec and rec["emb"] and SM.can_recognize(doc, a)[0]:
            refs[a["id"]] = np.stack([_dec(x) for x in rec["emb"]])
            names[a["id"]] = a["name"]
    return Matcher(refs, names, describer) if refs else None

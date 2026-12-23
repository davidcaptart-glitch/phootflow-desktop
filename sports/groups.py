"""SPORTS STUDIO: agrupar por caras las fotos de un partido y poner nombre a cada grupo (D-316; sin Qt).

La otra manera, sin fotos de referencia: se buscan las caras de las fotos del evento, se agrupan con el mismo
agrupador de Events (`people.People`: unir, sacar o pasar una cara, «No es X») y el fotógrafo pone nombre a cada
grupo eligiendo un deportista de la plantilla (con el dorsal y la equipación como pista, `hints`) o escribiendo uno
nuevo. Lo dice él: las fotos del grupo quedan **confirmadas** para esa persona en el `sports.json` de cada sesión.

- Respeta el interruptor general de PhootFlow (`engine.faces_enabled`): apagado, no se busca ninguna cara.
- Mientras se revisa, los grupos viven en memoria y en un temporal **cifrado** (DPAPI) en
  `<cfg>/sports/caras/grupos_<club>_<evento>.bin`; se borra al terminar (`finish`) o, si se olvida, a los
  `KEEP_DAYS` días (`load`, `sweep`). Nunca en `analisis.json` ni en `personas/conocidas.json`.
- Al nombrar un grupo, sus caras salen del temporal. **Solo** si esa persona tiene la autorización de caras vigente
  (`SM.face_auth_ok`) y el reconocimiento del club está encendido, sus mejores caras (`sports.faces`, hasta
  `MAX_REFS`) se guardan como referencia cifrada para reconocerla en otros partidos. Sin autorización, el nombre vale
  para esas fotos y no se guarda ninguna cara.

Agrupar trata las caras de **todos** los que salen, también de quien no ha dado permiso (pendiente de la revisión
legal, docs/sports_studio_auditoria.md §6.5).
"""
from __future__ import annotations

import os
import time
from types import SimpleNamespace

import numpy as np

import people as P
import sports.assign as SA
import sports.faces as SF
import sports.model as SM
from storage.secrets import SecretError, SecretFile
from workspaces import photo_sessions as PS

KEEP_DAYS = 7
SEP = "::"        # clave de foto = «sesión::foto» (people usa el nombre del archivo como clave)


def temp_path(cfg: str, club_id: str, event_id: str) -> str:
    return os.path.join(cfg, "sports", "caras", f"grupos_{club_id}_{event_id}.bin")


def _session_of(event: dict, sid: str) -> dict | None:
    return next((s for s in event["sessions"] if s["id"] == sid), None)


class Grouping:
    """Los grupos de un evento mientras se revisan. `people` = `people.People` (las mismas operaciones de Events)."""

    def __init__(self, club_id: str, event_id: str, people: P.People, created: float):
        self.club, self.event, self.people, self.created = club_id, event_id, people, created

    # ---- consultas
    def groups(self) -> list[str]:
        return self.people.groups(1)

    def photos(self, pid: str) -> list[tuple[str, str]]:
        """[(sesión, foto)] del grupo."""
        return sorted(tuple(k.split(SEP, 1)) for k in self.people.photos_of(pid))

    def faces(self, pid: str) -> list[str]:
        """Claves de las caras del grupo, la mejor primero (para enseñar la muestra y sacar una)."""
        return self.people.members(pid)

    def box(self, face_key: str) -> list:
        """Caja de la cara (0..1 de la vista previa) para recortarla al enseñarla; nada se guarda recortado."""
        return list(self.people.faces[face_key]["box"])

    # ---- cambios a mano (people.People)
    def merge(self, keep: str, other: str) -> None:
        self.people.merge(keep, other)

    def remove_face(self, face_key: str) -> None:
        self.people.remove_face(face_key)

    def move_face(self, face_key: str, pid: str) -> None:
        self.people.move_face(face_key, pid)

    def not_this(self, pid: str, athlete_id: str) -> None:
        """«No es X»: ese deportista deja de salir como pista de este grupo."""
        rej = self.people.rejected.setdefault(pid, [])
        if athlete_id not in rej:
            rej.append(athlete_id)

    # ---- disco (cifrado)
    def to_json(self) -> dict:
        p = self.people
        return {"v": 1, "club": self.club, "event": self.event, "created": self.created, "people": p.to_json(),
                "faces": {k: {"e": SF._enc(f["emb"]), "box": [float(x) for x in f["box"]], "px": f["px"],
                              "score": f["score"], "blur": f["blur"], "ok": f["ok"], "q": f["q"]}
                          for k, f in p.faces.items()}}

    @classmethod
    def from_json(cls, d: dict) -> "Grouping":
        p = P.People()
        saved = d.get("people") or {}
        p.faces = {k: {"emb": SF._dec(f["e"]), "box": f["box"], "px": f["px"], "score": f["score"],
                       "blur": f["blur"], "ok": f["ok"], "q": f["q"]} for k, f in (d.get("faces") or {}).items()}
        p.assign = {k: v for k, v in (saved.get("assign") or {}).items() if k in p.faces}
        p.names = dict(saved.get("names") or {})
        p.rejected = {k: list(v) for k, v in (saved.get("rejected") or {}).items()}
        p.hand = set(saved.get("hand") or [])
        p.next = int(saved.get("next") or 1)
        return cls(d["club"], d["event"], p, float(d.get("created") or time.time()))


def save(cfg: str, g: Grouping) -> None:
    SecretFile(temp_path(cfg, g.club, g.event), SF.ENTROPY).write(g.to_json())


def load(cfg: str, club_id: str, event_id: str, now: float | None = None) -> Grouping | None:
    """La revisión guardada, si la hay y no ha caducado (pasados `KEEP_DAYS` días se borra)."""
    sf = SecretFile(temp_path(cfg, club_id, event_id), SF.ENTROPY)
    try:
        d = sf.read()
    except SecretError:
        d = None
    if not isinstance(d, dict) or d.get("club") != club_id or d.get("event") != event_id:
        sf.delete()
        return None
    g = Grouping.from_json(d)
    if (now or time.time()) - g.created > KEEP_DAYS * 86400:
        sf.delete()
        return None
    return g


def finish(cfg: str, club_id: str, event_id: str) -> None:
    """Terminar la revisión: el temporal fuera (los grupos sin nombre se olvidan)."""
    SecretFile(temp_path(cfg, club_id, event_id), SF.ENTROPY).delete()


def sweep(cfg: str, now: float | None = None, everything: bool = False) -> int:
    """Borra las revisiones de cualquier club con más de `KEEP_DAYS` días; con `everything`, todas (al abrir SPORTS:
    si el programa se cerró a medias, las caras de los grupos no sobreviven, D-324). Devuelve cuántas."""
    d = os.path.join(cfg, "sports", "caras")
    if not os.path.isdir(d):
        return 0
    n = 0
    for f in os.listdir(d):
        if f.startswith("grupos_") and f.endswith(".bin"):
            p = os.path.join(d, f)
            if everything or (now or time.time()) - os.path.getmtime(p) > KEEP_DAYS * 86400:
                os.remove(p)
                n += 1
    return n


# ------------------------------------------------------------------ agrupar
def build(cfg: str, doc: dict, event: dict, describer=None, progress=None, cancelled=lambda: False,
          skip_discarded: bool = True) -> Grouping:
    """Busca las caras de las fotos del evento (vista previa del análisis de Events) y las agrupa. Lanza
    PermissionError con el interruptor general apagado."""
    import sports.classify as SCL
    if not SF.global_on():
        raise PermissionError("El reconocimiento de caras está apagado en PhootFlow (⚙ › Privacidad).")
    describer = describer or SF.describe
    shots = []
    for s in event["sessions"]:
        rows = SCL.analysis_rows(s)
        out = (SCL.kept_names(s) or set()) if skip_discarded else set()
        shots += [(s, name, rows[name].get("data") or {}) for name in sorted(rows) if name not in out]
    photos = []
    for i, (s, name, data) in enumerate(shots):
        if cancelled():
            break
        img = SCL.load_image(s, name, data)
        if img is not None:
            try:
                faces = describer(img)
            except (ValueError, RuntimeError):
                faces = []
            if faces:
                h, w = img.shape[:2]
                b = [[f.box[0] / w, f.box[1] / h, (f.box[0] + f.box[2]) / w, (f.box[1] + f.box[3]) / h, f.side,
                      0.9, f.blur] for f in faces]
                photos.append(SimpleNamespace(path=f"{s['id']}{SEP}{name}", error="",
                                              people={"v": 1, "b": b, "e": P.encode(np.stack([f.emb for f in faces]))}))
                faces.clear()
        if progress:
            progress(i + 1, len(shots))
    p = P.People().build(photos)       # sin `library`: nada de personas conocidas de Events
    g = Grouping(doc["id"], event["id"], p, time.time())
    save(cfg, g)
    SM.log(doc, "caras", f"Agrupar por caras: {SM.event_title(doc, event)}")
    return g


def not_in_club(cfg: str, g: Grouping, pid: str) -> None:
    """«No es del club»: el grupo se quita y sus caras se borran (no se nombra ni se guarda nada)."""
    for k in g.faces(pid):
        g.people.faces.pop(k, None)
        g.people.assign.pop(k, None)
    g.people.rejected.pop(pid, None)
    save(cfg, g)


def propose_names(cfg: str, doc: dict, event: dict, g: Grouping) -> dict[str, tuple[dict, float, str]]:
    """Con referencias guardadas (club y PhootFlow encendidos, autorización vigente): para cada grupo sin nombre,
    el deportista del partido al que más se parece {grupo: (deportista, parecido, por qué)}. **Solo propuesta**:
    nada se confirma hasta que el fotógrafo dice «Sí». Apagado = {} sin leer nada."""
    team_ids = set(event["teams"])
    people = [a for a in doc["athletes"] if a["active"] and set(a["teams"]) & team_ids]
    m = SF.matcher(cfg, doc, event, people)
    if m is None:
        return {}
    out = {}
    for pid in g.groups():
        keys = g.faces(pid)
        if not keys:
            continue
        E = np.array([g.people.faces[k]["emb"] for k in keys], np.float32)
        best = []
        for aid, refs in m.refs.items():
            if aid in g.people.rejected.get(pid, []):
                continue
            best.append((float(np.mean(np.max(E @ refs.T, axis=1))), aid))
        best.sort(reverse=True)
        if not best or best[0][0] < SF.MATCH:
            continue
        s1, aid = best[0]
        a = SM.item(doc, "athletes", aid)
        why = f"Se parece a sus fotos de referencia ({s1:.0%})"
        if len(best) > 1 and best[1][0] >= SF.MATCH and s1 - best[1][0] < SF.MARGIN:
            why = (f"Se parece casi igual a {SM.item(doc, 'athletes', best[1][1])['name']}: revisa quién es "
                   f"({s1:.0%})")
        out[pid] = (a, s1, why)
    return out


def hints(doc: dict, event: dict, g: Grouping, pid: str) -> list[tuple[dict, int, str]]:
    """Pistas para poner nombre: deportistas que el dorsal o la equipación (o la cara) ya proponen en las fotos del
    grupo, [(deportista, fotos, por qué)] de más a menos. Sin los de «No es X»."""
    count: dict[str, list] = {}
    loaded: dict = {}
    for sid, photo in g.photos(pid):
        s = _session_of(event, sid)
        if s is None:
            continue
        if sid not in loaded:
            loaded[sid] = SA.load(PS.out_dir(s), club=doc["id"], event=event["id"])
        for a in SA.for_photo(loaded[sid], photo):
            if a["kind"] == "athlete" and a["ref"] not in g.people.rejected.get(pid, []):
                count.setdefault(a["ref"], []).append(SA.SOURCES[a["source"]])
    out = []
    for aid, why in count.items():
        a = SM.item(doc, "athletes", aid)
        if a:
            out.append((a, len(why), ", ".join(sorted(set(why)))))
    return sorted(out, key=lambda x: -x[1])


def name_group(cfg: str, doc: dict, event: dict, g: Grouping, pid: str, athlete_id: str = "",
               new_name: str = "") -> dict:
    """Pone nombre a un grupo: un deportista de la plantilla o uno nuevo (`new_name`, en el primer equipo del
    evento). Confirma sus fotos para esa persona y saca sus caras del temporal; solo con autorización vigente y el
    club encendido guarda las mejores como referencia. Devuelve {"athlete", "photos", "refs", "why_no_refs"}."""
    if athlete_id:
        a = SM.item(doc, "athletes", athlete_id)
        if a is None:
            raise KeyError(athlete_id)
    elif new_name.strip():
        a = SM.add(doc, "athletes", name=new_name.strip(), teams=event["teams"][:1])
        SM.log(doc, "alta", f"{a['name']} (desde agrupar por caras)")
    else:
        raise ValueError("Elige un deportista o escribe un nombre.")
    keys = g.faces(pid)
    if not keys:
        raise KeyError(pid)
    by_session: dict[str, list[str]] = {}
    for sid, photo in g.photos(pid):
        by_session.setdefault(sid, []).append(photo)
    n = 0
    for sid, photos in by_session.items():
        s = _session_of(event, sid)
        if s is None:
            continue
        d = SA.load(PS.out_dir(s), club=doc["id"], event=event["id"])
        for photo in photos:
            SA.set_manual(d, photo, "athlete", a["id"], by="agrupar por caras")
            n += 1
        SA.save(PS.out_dir(s), d)
    refs, why = 0, ""
    ok, why_auth = SM.face_auth_ok(doc, a)
    if not ok:
        why = why_auth + " No se guarda ninguna cara."
    elif not SF.active(doc):
        why = "El reconocimiento de caras del club está apagado: no se guarda ninguna cara."
    else:
        good = [g.people.faces[k] for k in keys if g.people.faces[k]["px"] >= SF.MIN_SIDE
                and g.people.faces[k]["blur"] >= SF.MIN_BLUR]
        refs = SF.store_vectors(cfg, doc, a["id"], [f["emb"] for f in good])
        if not refs:
            why = "Ninguna de sus caras es lo bastante grande y nítida para servir de referencia."
    for k in keys:                     # nombrado: sus caras fuera del temporal
        g.people.faces.pop(k, None)
        g.people.assign.pop(k, None)
    g.people.rejected.pop(pid, None)
    save(cfg, g)
    SM.log(doc, "caras", f"Grupo de caras con nombre: {a['name']}, {n} foto(s) confirmada(s)"
           + (f", {refs} referencia(s) guardada(s)" if refs else ", sin guardar caras"))
    return {"athlete": a, "photos": n, "refs": refs, "why_no_refs": why}

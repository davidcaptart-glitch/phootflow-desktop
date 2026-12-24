"""Perfiles de trabajo (WORKSPACE CONTEXT ENGINE, fase 5; sin Qt).

Un perfil dice **dónde** se abre una carpeta y **con qué ajustes**, sin duplicar lo que ya existe: referencia un
destino (`target`, id de `targets`: `events:disco`, `env:studio`, `ws:nightlife`…), unos ajustes guardados de Events
por nombre (`events.preset`, de `session_presets`) y, si hace falta, unas pocas claves sueltas de Events encima
(`events.values`, solo de `session_presets.KEYS`).

    {"schema": 1, "id": "concierto-editorial", "name": "Concierto editorial", "desc": "…", "icon": "music",
     "category": "Noche", "target": "events:disco", "origin": "incluido" | "propio" | "importado",
     "events": {"preset": "", "values": {"bw": true}}, "tags": ["concierto"], "version": 1}

Incluidos en `assets/workspaces/perfiles/*.json`; los tuyos en `%APPDATA%\\PhootFlow\\workspaces\\perfiles\\<id>.json`
(uno con el id de un incluido lo sustituye; borrarlo lo restaura). Exportar/importar `.pfperfil`: al importar
nunca se pisa un id y se quitan las claves que borran o mandan a la Papelera (`DANGEROUS`). Las claves que no se
conocen se conservan. Un perfil **no concede nada**: si su destino no está en la licencia, `access` lo dice.
"""
from __future__ import annotations

import json
import os
import trash
import re
import time
import unicodedata

SCHEMA = 1
EXT = ".pfperfil"
ORIGINS = ("incluido", "propio", "importado")
DANGEROUS = ("del_disc", "trash_orig")   # borrar descartadas / originales a la Papelera: nunca desde fuera

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILTIN_DIR = os.path.join(HERE, "assets", "workspaces", "perfiles")


def _keys() -> tuple:
    import session_presets as SP
    return SP.KEYS


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:48] or "perfil"


def clean(p: dict, origin: str = "") -> dict:
    """Perfil con la forma esperada; conserva las claves desconocidas. `events.values` solo con claves de Events."""
    out = dict(p) if isinstance(p, dict) else {}
    out["schema"] = SCHEMA
    out["name"] = str(out.get("name") or "").strip() or "Perfil sin nombre"
    out["id"] = slug(str(out.get("id") or out["name"]))
    for k in ("desc", "icon", "category", "target"):
        out[k] = str(out.get(k) or "")
    out["icon"] = out["icon"] or "sliders"
    out["origin"] = origin or (out.get("origin") if out.get("origin") in ORIGINS else "propio")
    ev = out.get("events") if isinstance(out.get("events"), dict) else {}
    ev = dict(ev)
    ev["preset"] = str(ev.get("preset") or "")
    vals = ev.get("values") if isinstance(ev.get("values"), dict) else {}
    ev["values"] = {k: v for k, v in vals.items() if k in _keys()}
    out["events"] = ev
    out["tags"] = [str(t) for t in out.get("tags", []) if str(t).strip()] if isinstance(out.get("tags"), list) else []
    out["version"] = int(out.get("version") or 1) if str(out.get("version") or "1").isdigit() else 1
    return out


def validate(p: dict, cfg_dir: str = "") -> list[str]:
    """Avisos (no impiden guardar): destino desconocido, ajustes de Events que no existen, claves ignoradas."""
    from workspace_context import targets as T
    import session_presets as SP
    warn = []
    if not p.get("target"):
        warn.append("No dice dónde se abre.")
    elif T.get(p["target"]) is None:
        warn.append(f"El destino «{p['target']}» no existe en este PhootFlow.")
    pre = (p.get("events") or {}).get("preset")
    if pre and pre not in (SP.KEEP, SP.OWN) and pre not in SP.all_presets(cfg_dir):
        warn.append(f"Los ajustes guardados «{pre}» no existen en este equipo.")
    return warn



def session_type(p: dict) -> str:
    t = p.get("target", "")
    return t.split(":", 1)[1] if t.startswith("events:") else ""


def target_open(p: dict) -> str:
    """Lo que recibe `Shell.switch` (entorno o «ws:<id>»)."""
    from workspace_context import targets as T
    t = T.get(p.get("target", ""))
    return t.open if t is not None else ""


def access(p: dict, disc) -> tuple[bool, str]:
    """¿Se puede usar con esta licencia? (ok, motivo). Un workspace que aún no se abre usa su sustituto."""
    tid = p.get("target", "")
    if tid in disc.ids():
        return True, ""
    alt = disc.stand_in(tid)
    if alt is not None:
        return True, f"Se abre en {alt.name} mientras tanto."
    for a in disc.locked + disc.planned:
        if a.target.id == tid:
            return False, a.message or "No está en tu licencia."
    return False, "Ese destino no existe en este PhootFlow."


def effective_target(p: dict, disc):
    """Target en el que se abrirá de verdad (el suyo o su sustituto), o None."""
    from workspace_context import targets as T
    tid = p.get("target", "")
    if tid in disc.ids():
        return T.get(tid)
    return disc.stand_in(tid)


class Store:
    def __init__(self, cfg_dir: str, builtin_dir: str | None = None):
        self.cfg_dir = cfg_dir
        self.builtin_dir = BUILTIN_DIR if builtin_dir is None else builtin_dir
        self.dir = os.path.join(cfg_dir, "workspaces", "perfiles")

    # ------------------------------------------------------------ lectura
    def _read_dir(self, d: str, origin: str) -> dict[str, dict]:
        out = {}
        if not os.path.isdir(d):
            return out
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            path = os.path.join(d, fn)
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError
            except (OSError, ValueError):
                if origin != "incluido":   # el JSON dañado de un usuario se aparta, no se pierde
                    try:
                        os.replace(path, path + ".dañado")
                    except OSError:
                        pass
                continue
            p = clean(data, "incluido" if origin == "incluido" else "")
            out[p["id"]] = p
        return out

    def builtin(self) -> dict[str, dict]:
        return self._read_dir(self.builtin_dir, "incluido")

    def user(self) -> dict[str, dict]:
        return self._read_dir(self.dir, "")

    def all(self) -> list[dict]:
        """Incluidos y tuyos (los tuyos mandan por id), por categoría y nombre."""
        merged = {**self.builtin(), **self.user()}
        return sorted(merged.values(), key=lambda p: (p.get("category", ""), p["name"].lower()))

    def get(self, pid: str) -> dict | None:
        return next((p for p in self.all() if p["id"] == pid), None)

    def is_user(self, pid: str) -> bool:
        return os.path.isfile(self._path(pid))

    def overrides_builtin(self, pid: str) -> bool:
        return self.is_user(pid) and pid in self.builtin()

    # ------------------------------------------------------------ escritura
    def _path(self, pid: str) -> str:
        return os.path.join(self.dir, slug(pid) + ".json")

    def _free_id(self, base: str) -> str:
        taken = {p["id"] for p in self.all()}
        pid, n = slug(base), 2
        while pid in taken:
            pid, n = f"{slug(base)}-{n}", n + 1
        return pid

    def save(self, p: dict) -> dict:
        """Guarda un perfil tuyo (si era incluido, pasa a ser tu versión de ese id)."""
        p = clean(p)
        if p["origin"] == "incluido":
            p["origin"] = "propio"
        os.makedirs(self.dir, exist_ok=True)
        tmp = self._path(p["id"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._path(p["id"]))
        return p

    def create(self, name: str, target: str, preset: str = "", values: dict | None = None, **extra) -> dict:
        p = {"name": name, "target": target, "events": {"preset": preset, "values": dict(values or {})}, **extra}
        p["id"] = self._free_id(name)
        p["origin"] = "propio"
        return self.save(p)

    def from_session_type(self, key: str, snapshot: dict | None = None) -> dict:
        """Perfil nuevo a partir de un tipo de sesión de Events: lo que propone el tipo, sin nube/calidad/hilos."""
        import session_setup as SS
        st = SS.BY_KEY[key]
        vals = SS.propose(key, dict(snapshot or {}))
        vals = {k: v for k, v in vals.items() if (snapshot or {}).get(k) != v or k == "style"}
        return self.create(f"{st.label}", f"events:{key}", values=vals, icon=st.icon, desc=st.text,
                           category="Events")

    def duplicate(self, pid: str) -> dict:
        src = self.get(pid)
        if src is None:
            raise KeyError(pid)
        p = json.loads(json.dumps(src))
        p["name"] = src["name"] + " (copia)"
        p["id"] = self._free_id(p["name"])
        p["origin"] = "propio"
        return self.save(p)

    def delete(self, pid: str) -> bool:
        """Borra el tuyo. Si sustituía a un incluido, vuelve el incluido."""
        try:
            trash.remove(self._path(pid))
            return True
        except OSError:
            return False

    # ------------------------------------------------------------ .pfperfil
    def export(self, pid: str, path: str) -> str:
        p = self.get(pid)
        if p is None:
            raise KeyError(pid)
        if not path.lower().endswith(EXT):
            path += EXT
        with open(path, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
        return path

    def import_file(self, path: str) -> tuple[dict, list[str]]:
        """Importa sin pisar ningún id. Devuelve (perfil, avisos): las claves peligrosas se quitan y se dice."""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("No es un perfil de PhootFlow.")
        notes = []
        vals = ((data.get("events") or {}).get("values") or {}) if isinstance(data.get("events"), dict) else {}
        for k in DANGEROUS:
            if isinstance(vals, dict) and k in vals:
                vals.pop(k)
                notes.append(f"Se ha quitado «{k}»: borrar o mandar a la Papelera solo lo eliges tú.")
        p = clean(data, "importado")
        p["id"] = self._free_id(p["id"])
        p = self.save(p)
        return p, notes + validate(p, self.cfg_dir)

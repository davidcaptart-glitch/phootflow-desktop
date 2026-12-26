"""Proyectos de un Specialized Workspace en disco: guardar, autoguardar, recuperar, versiones y papelera (sin Qt).

    <cfg>/<raíz>/proyectos/<id>/proyecto<ext>      el proyecto (una carpeta por proyecto: cabe lo que genere)
    <cfg>/<raíz>/versiones/<id>/<fecha><ext>        versiones (como mucho una cada `version_every` s al guardar)
    <cfg>/<raíz>/papelera/<id>-<fecha>/             proyectos eliminados (se pueden recuperar)

Es el esquema de FLOW (`flow_store`: escritura atómica, autoguardado aparte que no pisa lo guardado a mano y se
ofrece al abrir si es más nuevo, versiones con límite) hecho una vez para todos los workspaces. TATTOO STUDIO tiene
aún su copia (`tattoo/store.py`, la primera); los workspaces nuevos usan esta clase.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from typing import Callable

import flow_store as FS

AUTOSAVE = FS.AUTOSAVE


def recover(store, cfg: str, pid: str, doc: dict, ask: Callable[[], bool]) -> dict:
    """Al abrir `doc` (lo guardado): si hay una copia más nueva de un cierre inesperado, se pregunta con `ask` y se
    devuelve lo que hay que abrir. Lo recuperado se guarda **aquí, al momento**, y lo de antes queda como versión: si
    cada vista lo dejaba para luego y se cerraba sin tocar nada, se perdía. Si el disco falla, la copia sigue en su
    sitio y se volverá a preguntar. `store`: un `ProjectStore` o un módulo con sus mismas funciones."""
    rec = store.recovery(cfg, pid)
    if rec is None:
        return doc
    if not ask():
        store.discard_recovery(cfg, pid)
        return doc
    try:
        store.snapshot(cfg, doc, "Antes de recuperar")
        store.save(cfg, rec)
    except OSError:
        pass
    return rec


class ProjectStore:
    def __init__(self, root_name: str, ext: str, normalize: Callable[[dict], dict], new_id: Callable[[], str],
                 summary: Callable[[dict], dict] | None = None, keep_versions: int = 40,
                 version_every: float = 300.0, private: tuple = ()):
        self.root_name = root_name
        self.ext = ext
        self.normalize = normalize
        self.new_id = new_id
        self.summary = summary or (lambda d: {})
        self.keep_versions = keep_versions
        self.version_every = version_every
        self.private = private          # subcarpetas que no se copian al duplicar
        self.project_file = "proyecto" + ext

    # ------------------------------------------------------------------ rutas
    def root(self, cfg: str) -> str:
        d = os.path.join(cfg, self.root_name)
        os.makedirs(d, exist_ok=True)
        return d

    def _work(self, cfg: str, sub: str) -> str:
        """`<cfg>/<espacio>/<sub>`, o en la carpeta PhootFlow si se llevó allí (D-439, `storage.home`)."""
        from storage import home as H
        return H.work_dir(cfg, f"{self.root_name}/{sub}")

    def projects_dir(self, cfg: str) -> str:
        self.root(cfg)
        d = self._work(cfg, "proyectos")
        os.makedirs(d, exist_ok=True)
        return d

    def project_dir(self, cfg: str, pid: str) -> str:
        return os.path.join(self.projects_dir(cfg), pid)

    def path_of(self, cfg: str, pid: str) -> str:
        return os.path.join(self.project_dir(cfg, pid), self.project_file)

    def versions_dir(self, cfg: str, pid: str) -> str:
        return os.path.join(self._work(cfg, "versiones"), pid)

    def trash_dir(self, cfg: str) -> str:
        return self._work(cfg, "papelera")

    # ------------------------------------------------------------------ leer y guardar
    def read(self, path: str) -> dict:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        from storage import paths as SP
        SP.fix_doc(d)                   # rutas de otro equipo, solo en memoria: no se reescribe al leer (D-437)
        return self.normalize(d)

    def save(self, cfg: str, doc: dict, version: bool = True) -> str:
        doc["modified"] = time.time()
        path = self.path_of(cfg, doc["id"])
        FS._write_json(path, doc, compact=False)
        try:
            os.remove(path + AUTOSAVE)
        except OSError:
            pass
        if version:
            self.snapshot(cfg, doc, min_gap=self.version_every)
        try:                                    # la copia de seguridad, si el usuario la eligió (nunca falla)
            import storage.hooks as SH
            SH.after_save([path], self.root_name, cfg_dir=cfg, base=self.projects_dir(cfg))
        except Exception:  # noqa: BLE001
            pass
        return path

    def autosave(self, cfg: str, doc: dict) -> str:
        path = self.path_of(cfg, doc["id"]) + AUTOSAVE
        FS._write_json(path, dict(doc, autosaved=time.time()))
        return path

    def recovery(self, cfg: str, pid: str) -> dict | None:
        """El autoguardado si es más nuevo que lo guardado (cierre inesperado)."""
        path = self.path_of(cfg, pid)
        a = path + AUTOSAVE
        if not os.path.exists(a) or (os.path.exists(path) and os.path.getmtime(path) >= os.path.getmtime(a)):
            return None
        try:
            doc = self.read(a)
        except (OSError, ValueError):
            return None
        doc.pop("autosaved", None)
        return doc

    def discard_recovery(self, cfg: str, pid: str) -> None:
        try:
            os.remove(self.path_of(cfg, pid) + AUTOSAVE)
        except OSError:
            pass

    def recover(self, cfg: str, pid: str, doc: dict, ask: Callable[[], bool]) -> dict:
        """El documento que hay que abrir: ver `recover` del módulo."""
        return recover(self, cfg, pid, doc, ask)

    def load(self, cfg: str, pid: str) -> dict:
        return self.read(self.path_of(cfg, pid))

    def import_file(self, cfg: str, path: str) -> dict:
        """Un archivo de proyecto de fuera (doble clic, «Abrir…»): se copia a la biblioteca. Si ya hay uno con el
        mismo id y no es ese mismo archivo, entra con un id nuevo (nunca pisa otro proyecto)."""
        doc = self.read(path)
        if os.path.normcase(os.path.abspath(path)) != os.path.normcase(self.path_of(cfg, doc["id"])):
            if os.path.exists(self.path_of(cfg, doc["id"])):
                doc["id"] = self.new_id()
            self.save(cfg, doc)
        return doc

    def list_projects(self, cfg: str) -> list[dict]:
        """Proyectos guardados, el último que se tocó primero. Los ilegibles se saltan."""
        out = []
        base = self.projects_dir(cfg)
        for pid in os.listdir(base):
            p = os.path.join(base, pid, self.project_file)
            if not os.path.isfile(p):
                continue
            try:
                d = self.read(p)
            except (OSError, ValueError):
                continue
            out.append(dict(self.summary(d), id=d["id"], name=d["name"], modified=d["modified"], path=p,
                            recovery=os.path.exists(p + AUTOSAVE)))
        return sorted(out, key=lambda r: -r["modified"])

    def damaged(self, cfg: str) -> list[dict]:
        """Los proyectos cuyo archivo no se puede leer: {id, name, when} de su última versión buena, o sin ellos si no la hay."""
        out = []
        base = self.projects_dir(cfg)
        for pid in os.listdir(base):
            p = os.path.join(base, pid, self.project_file)
            if not os.path.isfile(p):
                continue
            try:
                self.read(p)
            except json.JSONDecodeError:
                pass
            except UnicodeDecodeError:
                pass
            except (OSError, ValueError):               # de una versión más nueva o sin permiso: no está dañado
                continue
            else:
                continue
            doc, when = self._last_good(cfg, pid)
            out.append({"id": pid, "name": doc["name"] if doc else "", "when": when})
        return out

    def _last_good(self, cfg: str, pid: str) -> tuple[dict | None, float | None]:
        a = self.path_of(cfg, pid) + AUTOSAVE
        for p, when in sorted([(v["path"], v["when"]) for v in self.versions(cfg, pid)] + ([(a, os.path.getmtime(a))] if os.path.exists(a) else []),
                              key=lambda x: -x[1]):
            try:
                doc = self.restore_version(p)
            except (OSError, ValueError):
                continue
            doc.pop("autosaved", None)
            doc["id"] = pid
            return doc, when
        return None, None

    def repair(self, cfg: str, pid: str) -> dict:
        """Vuelve a la última versión buena de un proyecto dañado. El archivo dañado se aparta, no se borra."""
        doc, _when = self._last_good(cfg, pid)
        if doc is None:
            raise ValueError("No hay ninguna versión guardada de este proyecto.")
        p = self.path_of(cfg, pid)
        if os.path.exists(p):
            os.replace(p, p + time.strftime(".%Y%m%d-%H%M%S.dañado"))
        self.save(cfg, doc)
        return doc

    def duplicate(self, cfg: str, doc: dict, name: str | None = None, clean: Callable[[dict], None] | None = None
                  ) -> dict:
        """Copia el proyecto y su carpeta (menos las privadas); `clean` quita lo que no debe pasar a la copia."""
        new = self.normalize(dict(json.loads(json.dumps(doc)), id=self.new_id(),
                                  name=name or doc["name"] + " (copia)", created=time.time()))
        if clean:
            clean(new)
        src, dst = self.project_dir(cfg, doc["id"]), self.project_dir(cfg, new["id"])
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(self.project_file + "*", *self.private))
        self.save(cfg, new)
        return new

    # ------------------------------------------------------------------ papelera
    def delete(self, cfg: str, pid: str) -> str:
        """A la papelera del workspace (se puede recuperar), nunca borrado directo."""
        src = self.project_dir(cfg, pid)
        dst = os.path.join(self.trash_dir(cfg), f"{pid}-{time.strftime('%Y%m%d-%H%M%S')}")
        os.makedirs(self.trash_dir(cfg), exist_ok=True)
        shutil.move(src, dst)
        return dst

    def deleted_projects(self, cfg: str) -> list[dict]:
        out = []
        t = self.trash_dir(cfg)
        if not os.path.isdir(t):
            return out
        for n in os.listdir(t):
            p = os.path.join(t, n, self.project_file)
            try:
                d = self.read(p)
            except (OSError, ValueError):
                continue
            out.append({"id": d["id"], "name": d["name"], "folder": os.path.join(t, n),
                        "deleted": os.path.getmtime(os.path.join(t, n))})
        return sorted(out, key=lambda r: -r["deleted"])

    def restore_deleted(self, cfg: str, folder: str) -> str:
        d = self.read(os.path.join(folder, self.project_file))
        dst = self.project_dir(cfg, d["id"])
        if os.path.exists(dst):
            raise ValueError("Ya hay un proyecto con ese identificador.")
        shutil.move(folder, dst)
        return self.path_of(cfg, d["id"])

    # ------------------------------------------------------------------ versiones
    def snapshot(self, cfg: str, doc: dict, label: str = "", min_gap: float = 0.0) -> str | None:
        d = self.versions_dir(cfg, doc["id"])
        os.makedirs(d, exist_ok=True)
        names = sorted(n for n in os.listdir(d) if n.endswith(self.ext))
        if min_gap and names and time.time() - os.path.getmtime(os.path.join(d, names[-1])) < min_gap:
            return None
        while True:
            now = time.time()
            path = os.path.join(d, time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}" + self.ext)
            if not os.path.exists(path):
                break
            time.sleep(0.001)                                  # dos en la misma milésima: la segunda no pisa a la primera
        FS._write_json(path, dict(doc, version_label=label))
        for old in names[: max(0, len(names) + 1 - self.keep_versions)]:
            try:
                with open(os.path.join(d, old), encoding="utf-8") as f:
                    if json.load(f).get("version_label"):      # las que tienen nombre no se tiran nunca
                        continue
            except (OSError, ValueError):                      # si no se puede leer, no se sabe si tiene nombre
                continue
            try:
                os.remove(os.path.join(d, old))
            except OSError:
                pass
        return path

    def versions(self, cfg: str, pid: str) -> list[dict]:
        d = self.versions_dir(cfg, pid)
        if not os.path.isdir(d):
            return []
        out = []
        for n in sorted(os.listdir(d), reverse=True):
            if not n.endswith(self.ext):
                continue
            p = os.path.join(d, n)
            try:
                with open(p, encoding="utf-8") as f:
                    label = json.load(f).get("version_label", "")
            except (OSError, ValueError):
                continue
            out.append({"path": p, "when": os.path.getmtime(p), "label": label})
        return out

    def restore_version(self, path: str) -> dict:
        doc = self.read(path)
        doc.pop("version_label", None)
        return doc

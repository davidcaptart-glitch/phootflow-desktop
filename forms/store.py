"""Los documentos de FORMS en disco: guardar, autoguardar, versiones y papelera, y qué pasa si uno se daña (sin Qt).

    <cfg>/forms/proyectos/<id>/proyecto.pfpart      el documento (`.pfweld` si es una pieza soldada; y `cuerpos/`, lo importado que usa)
    <cfg>/forms/proyectos/<id>/archivo.json         si se ha guardado en una carpeta: dónde y con qué receta
    <cfg>/forms/versiones/<id>/<fecha>.pfpart       versiones
    <cfg>/forms/papelera/                           eliminados, recuperables

Es el almacén común (`workspaces.project_store`) con tres añadidos:

- **La extensión dice el tipo** (`forms.kinds`). Un `.pfform` de antes se abre igual; al guardarlo pasa a la suya y el de antes solo se quita
  cuando el nuevo se ha vuelto a leer y es el mismo. Sus versiones cambian de nombre sin tocarse por dentro.
- `open`: si el archivo está dañado (a medias, a ceros tras un corte de luz…) se aparta sin borrarlo y se abre **lo último bueno**, sea el
  autoguardado o una versión, y se dice. Un archivo de una versión más nueva de PhootFlow no está dañado: no se toca.
- **El archivo de fuera** (`publish`, `bring`): lo que se guarda en una carpeta es un ZIP con todo dentro (`forms.package`). La copia de trabajo
  sigue aquí. Al abrirlo se mira qué ha cambiado en cada lado desde la última vez; si han cambiado los dos, entra como otro documento:
  nunca se pisa nada sin decirlo.
"""
from __future__ import annotations

import io                                                       # `open`, aquí, es la de este módulo
import json
import os
import re
import time

from workspaces import project_store as PS

from . import doc as D
from . import kinds as K
from . import package as PK

AUTOSAVE, FILE = PS.AUTOSAVE, "archivo.json"
_VERSION = re.compile(r"\d{8}-\d{6}-\d{3}")


def _summary(d: dict) -> dict:
    return {"kind": K.of(d), "parts": len(d["parts"]), "features": sum(len(p.get("features", ())) for p in d["parts"])}


class FormStore(PS.ProjectStore):
    def __init__(self, root_name: str, exts: tuple, clean, summary):
        super().__init__(root_name, exts[0], clean, D.new_id, summary, private=(FILE,))
        self.project_file = "proyecto."                        # lo que `duplicate` no copia: el documento, tenga la extensión que tenga
        self.exts = (*exts, K.OLD)
        self.names = tuple("proyecto" + e for e in self.exts)

    # ------------------------------------------------------------------ rutas
    def _in(self, folder: str) -> str:
        """El documento de una carpeta: el de su extensión nueva si está; si no, el de antes. Sin ninguno, el que tenga autoguardado."""
        for tail in ("", AUTOSAVE):
            for n in self.names:
                if os.path.isfile(os.path.join(folder, n + tail)):
                    return n
        return self.names[0]

    def path_of(self, cfg: str, pid: str) -> str:
        folder = self.project_dir(cfg, pid)
        return os.path.join(folder, self._in(folder))

    def _own(self, cfg: str, doc: dict) -> str:
        """Dónde le toca por lo que es."""
        ext = K.KINDS[K.of(doc)].ext
        if ext not in self.exts:
            raise ValueError(f"Aquí no se guarda {K.KINDS[K.of(doc)].the}.")
        return os.path.join(self.project_dir(cfg, doc["id"]), "proyecto" + ext)

    # ------------------------------------------------------------------ guardar
    def read(self, path: str) -> dict:
        d = PK.load_json(path)
        from storage import paths as SP
        SP.fix_doc(d)                                          # los originales enlazados, en otro equipo u otra carpeta (D-437); solo en memoria
        return self.normalize(d)

    def save(self, cfg: str, doc: dict, version: bool = True) -> str:
        doc["modified"] = time.time()
        own = self._own(cfg, doc)
        PS.FS._write_json(own, doc, compact=False)
        old = [p for n in self.names if (p := os.path.join(os.path.dirname(own), n)) != own and os.path.isfile(p)]
        if old:
            self._leave(cfg, doc, own, old)
        for n in self.names:
            try:
                os.remove(os.path.join(os.path.dirname(own), n + AUTOSAVE))
            except OSError:
                pass
        if version:
            self.snapshot(cfg, doc, min_gap=self.version_every)
        try:                                                   # la copia de seguridad, si el usuario la eligió: con los cuerpos que usa
            import storage.hooks as SH
            folder = os.path.dirname(own)
            beside = [os.path.join(folder, s, n) for s in ("cuerpos", "piezas") if os.path.isdir(os.path.join(folder, s)) for n in os.listdir(os.path.join(folder, s))]
            SH.after_save([own, *beside], self.root_name, cfg_dir=cfg, base=self.projects_dir(cfg))
        except Exception:  # noqa: BLE001 — nunca estorba al guardado
            pass
        return own

    def _leave(self, cfg: str, doc: dict, own: str, old: list[str]) -> None:
        """El de antes se va cuando el nuevo, leído otra vez del disco, es lo que se quería guardar."""
        with io.open(own, encoding="utf-8") as f:
            if json.load(f) != json.loads(json.dumps(doc)):
                raise OSError("Lo guardado no se lee igual: el archivo de antes se queda donde está.")
        d = self.versions_dir(cfg, doc["id"])
        for n in os.listdir(d) if os.path.isdir(d) else ():
            if n.endswith(K.OLD):
                to = os.path.join(d, n[:-len(K.OLD)] + os.path.splitext(own)[1])
                if not os.path.exists(to):
                    os.rename(os.path.join(d, n), to)
        for p in old:
            os.remove(p)

    def autosave(self, cfg: str, doc: dict) -> str:
        path = self.path_of(cfg, doc["id"]) if os.path.isfile(self.path_of(cfg, doc["id"])) else self._own(cfg, doc)
        PS.FS._write_json(path + AUTOSAVE, dict(doc, autosaved=time.time()))
        return path + AUTOSAVE

    # ------------------------------------------------------------------ listas
    def list_projects(self, cfg: str) -> list[dict]:
        out = []
        for pid in os.listdir(self.projects_dir(cfg)):
            p = self.path_of(cfg, pid)
            try:
                d = self.read(p)
            except (OSError, ValueError, TypeError, KeyError):
                continue
            out.append(dict(self.summary(d), id=d["id"], name=d["name"], modified=d["modified"], path=p, recovery=os.path.exists(p + AUTOSAVE)))
        return sorted(out, key=lambda r: -r["modified"])

    def deleted_projects(self, cfg: str) -> list[dict]:
        out, t = [], self.trash_dir(cfg)
        for n in os.listdir(t) if os.path.isdir(t) else ():
            f = os.path.join(t, n)
            try:
                d = self.read(os.path.join(f, self._in(f)))
            except (OSError, ValueError, TypeError, KeyError):
                continue
            out.append({"id": d["id"], "name": d["name"], "folder": f, "deleted": os.path.getmtime(f)})
        return sorted(out, key=lambda r: -r["deleted"])

    def restore_deleted(self, cfg: str, folder: str) -> str:
        d = self.read(os.path.join(folder, self._in(folder)))
        dst = self.project_dir(cfg, d["id"])
        if os.path.exists(dst):
            raise ValueError("Ya hay un proyecto con ese identificador.")
        os.rename(folder, dst)
        return self.path_of(cfg, d["id"])

    # ------------------------------------------------------------------ versiones
    def _versions(self, cfg: str, pid: str) -> list[str]:
        """Las rutas, de la más nueva a la más vieja, tengan la extensión que tengan."""
        d = self.versions_dir(cfg, pid)
        return [os.path.join(d, n) for n in sorted(os.listdir(d) if os.path.isdir(d) else (), reverse=True) if n.endswith(self.exts)]

    def snapshot(self, cfg: str, doc: dict, label: str = "", min_gap: float = 0.0) -> str | None:
        have = self._versions(cfg, doc["id"])
        if min_gap and have and time.time() - os.path.getmtime(have[0]) < min_gap:
            return None
        while True:
            now = time.time()
            path = os.path.join(self.versions_dir(cfg, doc["id"]),
                                time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}" + os.path.splitext(self._own(cfg, doc))[1])
            if not os.path.exists(path):
                break
            time.sleep(0.001)                                  # dos en la misma milésima: la segunda no pisa a la primera
        PS.FS._write_json(path, dict(doc, version_label=label))
        for old in have[self.keep_versions - 1:]:
            try:
                with io.open(old, encoding="utf-8") as f:
                    if json.load(f).get("version_label"):      # las que tienen nombre no se tiran nunca
                        continue
            except (OSError, ValueError, AttributeError):      # si no se puede leer, no se sabe si tiene nombre
                continue
            try:
                os.remove(old)
            except OSError:
                pass
        return path

    def versions(self, cfg: str, pid: str) -> list[dict]:
        out = []
        for p in self._versions(cfg, pid):
            try:
                with io.open(p, encoding="utf-8") as f:
                    label = json.load(f).get("version_label", "")
            except (OSError, ValueError, AttributeError):
                continue
            out.append({"path": p, "when": os.path.getmtime(p), "label": label})
        return out

    # ------------------------------------------------------------------ el archivo de fuera
    def outside(self, cfg: str, pid: str) -> dict | None:
        """{path, recipe}: dónde lo ha guardado el usuario y con qué receta. None si solo está aquí."""
        try:
            with io.open(os.path.join(self.project_dir(cfg, pid), FILE), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d["path"], str) and isinstance(d["recipe"], str) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _remember(self, cfg: str, doc: dict, path: str) -> None:
        PS.FS._write_json(os.path.join(self.project_dir(cfg, doc["id"]), FILE), {"path": os.path.abspath(path), "recipe": PK.recipe_sig(doc)})

    def behind(self, cfg: str, doc: dict) -> str:
        """Por qué el archivo de fuera no es lo que hay aquí: «» si está al día o no hay archivo, «old» o «missing»."""
        o = self.outside(cfg, doc["id"])
        if o is None:
            return ""
        return "missing" if not os.path.isfile(o["path"]) else "" if o["recipe"] == PK.recipe_sig(doc) else "old"

    def publish(self, cfg: str, doc: dict, path: str, step: bytes | None = None, png: bytes | None = None, notes: list[str] | None = None) -> dict:
        """Escribe el archivo de fuera, comprobado, y recuerda dónde está."""
        man = PK.write(path, doc, self.project_dir(cfg, doc["id"]), step, png, notes)
        self._remember(cfg, doc, path)
        return man

    def bring(self, cfg: str, path: str) -> tuple[dict, str]:
        """Abrir un archivo de fuera: (documento, aviso). Lo que hubiera aquí no se pierde: si se sustituye, queda como versión."""
        path = os.path.abspath(path)
        got = PK.read(path, ("files",)) if PK.is_package(path) else {"doc": PK.load_json(path), "files": {}, "stale": False}
        doc = self.normalize(got["doc"])
        for k in ("autosaved", "version_label"):
            doc.pop(k, None)
        notes = [n for n in [K.mismatch(path, K.of(doc))] if n]
        self._own(cfg, doc)                                    # que sea de este almacén
        if os.path.normcase(path) == os.path.normcase(self.path_of(cfg, doc["id"])):
            return doc, ""
        here = None
        if os.path.isdir(self.project_dir(cfg, doc["id"])):
            try:
                here = self.load(cfg, doc["id"])
            except (OSError, ValueError, TypeError, KeyError):
                doc["id"] = D.new_id()                         # el de aquí está dañado o sin guardar: eso lo arregla `open`, no esto
        if here is not None:
            a, b, was = PK.recipe_sig(here), PK.recipe_sig(doc), (self.outside(cfg, doc["id"]) or {}).get("recipe")
            if a == b:
                self._remember(cfg, doc, path)
                return here, " ".join(notes)
            if was == b:
                self._remember(cfg, doc, path)
                return here, " ".join([*notes, "Aquí tienes cambios que ese archivo aún no lleva: se abre lo de aquí. Con «Guardar» se ponen al día."])
            if was == a:
                self.snapshot(cfg, here, "Antes de traer el archivo")
                notes.append("El archivo tiene cambios hechos fuera: son los que ves. Lo que había aquí ha quedado en las versiones.")
            else:
                doc["id"] = D.new_id()
                notes.append(f"Ya tenías «{here['name']}» y es distinta: esta entra aparte, como otro documento.")
        folder = self.project_dir(cfg, doc["id"])
        files = got["files"] or _beside(path)
        PK.put(files, folder)
        PK.needs(doc, folder)                                  # si falta algo, se dice ahora y no al rehacerlo
        self.save(cfg, doc)
        self._remember(cfg, doc, path)
        return doc, " ".join(notes)

    def import_file(self, cfg: str, path: str) -> dict:
        return self.bring(cfg, path)[0]


def _beside(path: str) -> dict[str, bytes]:
    """Lo que una receta suelta tiene al lado (la carpeta de un proyecto copiada tal cual). Lo que no cumple su huella no entra."""
    out, src = {}, os.path.dirname(path)
    for sub in ("piezas", "cuerpos"):
        here = os.path.join(src, sub)
        for n in os.listdir(here) if os.path.isdir(here) else ():
            if PK.EXTRA.fullmatch(f"{sub}/{n}"):
                with io.open(os.path.join(here, n), "rb") as f:
                    raw = f.read()
                if PK._good(n, raw):
                    out[f"{sub}/{n}"] = raw
    return out


STORE = FormStore("forms", (K.KINDS["part"].ext, K.KINDS["weld"].ext), D.clean, _summary)


def _try(path: str, store=STORE) -> dict | None:
    try:
        d = store.read(path)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    for k in ("autosaved", "version_label"):
        d.pop(k, None)
    return d


def last_good(cfg: str, pid: str, store=STORE) -> tuple[dict, float, str] | None:
    """(documento, cuándo, «autoguardado» o «versión») más reciente que se puede leer, sin mirar el archivo principal."""
    got, main = [], store.path_of(cfg, pid)
    for n in store.names:
        p = os.path.join(os.path.dirname(main), n)
        for q, kind in ((p + AUTOSAVE, "autoguardado"), (p, "archivo")):      # el de antes, si el cambio de extensión se quedó a medias
            if q != main and (d := _try(q, store)) is not None:
                got.append((d, os.path.getmtime(q), kind))
    for v in store.versions(cfg, pid):
        if (d := _try(v["path"], store)) is not None:
            got.append((d, v["when"], "versión"))
            break
    return max(got, key=lambda g: g[1], default=None)


def _why(e: Exception) -> str:
    """El motivo, en palabras. Aquí y no con `textos`: `forms` no depende de nada de la ventana."""
    if isinstance(e, FileNotFoundError):
        return "el archivo ya no está"
    if isinstance(e, PermissionError):
        return "lo tiene abierto otro programa o no hay permiso"
    if isinstance(e, OSError):
        return "el disco no responde"
    return str(e) if type(e) is ValueError and str(e) else "el archivo está dañado"


def open(cfg: str, pid: str, store=STORE) -> tuple[dict, str]:  # noqa: A001
    """(documento, aviso). El aviso va vacío si todo está bien. `ValueError` si no se puede abrir de ninguna forma."""
    path = store.path_of(cfg, pid)
    try:
        return store.load(cfg, pid), ""
    except D.Newer:
        raise
    except OSError as e:
        if os.path.exists(path):                               # está, pero otro programa lo tiene cogido: no está dañado
            raise ValueError(f"Ahora no se puede leer: {_why(e)}. Prueba otra vez en un momento; no se ha tocado nada.") from None
        return _rescue(cfg, pid, store, path, e)
    except (ValueError, TypeError, KeyError) as e:
        return _rescue(cfg, pid, store, path, e)


def _rescue(cfg: str, pid: str, store, path: str, e: Exception) -> tuple[dict, str]:
    """Lo último bueno; el dañado, aparte."""
    good = last_good(cfg, pid, store)
    if good is None:
        raise ValueError(f"No se puede abrir y no hay ninguna versión buena guardada ({_why(e)}).") from None
    d, when, kind = good
    aside = ""
    if os.path.exists(path):
        aside = f"{path}.dañado-{time.strftime('%Y%m%d-%H%M%S')}"
        try:
            os.replace(path, aside)
        except OSError:
            aside = ""
    d["id"] = pid
    store.save(cfg, d, version=False)
    t = time.strftime("%d/%m a las %H:%M", time.localtime(when))
    return d, (f"El archivo {'estaba dañado' if aside else 'no estaba'}: se ha abierto "
               f"{ {'autoguardado': 'el autoguardado', 'archivo': 'el archivo de antes'}.get(kind, 'la versión')} del {t}."
               + (f" El dañado se ha dejado aparte como «{os.path.basename(aside)}»." if aside else ""))


def listing(cfg: str, store=STORE) -> list[dict]:
    """Todos, el último que se tocó primero; también los dañados y los que solo tienen autoguardado (`state`)."""
    out = [dict(r, state="ok") for r in store.list_projects(cfg)]
    seen = {r["id"] for r in out}
    for pid in os.listdir(store.projects_dir(cfg)):
        p = store.path_of(cfg, pid)
        if pid in seen or not (os.path.exists(p) or os.path.exists(p + AUTOSAVE)):
            continue
        if os.path.exists(p):
            try:
                store.read(p)
            except D.Newer as e:
                out.append({"id": pid, "name": str(e), "modified": os.path.getmtime(p), "path": p, "state": "newer"})
                continue
            except (OSError, ValueError, TypeError, KeyError):
                pass
        good = last_good(cfg, pid, store)
        out.append({"id": pid, "name": good[0]["name"] if good else pid, "path": p,
                    "modified": good[1] if good else os.path.getmtime(p),
                    "state": "damaged" if os.path.exists(p) else "unsaved"})
    return sorted(out, key=lambda r: -r["modified"])

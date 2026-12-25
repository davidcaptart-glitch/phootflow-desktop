"""El documento de Graphics de un encargo de la IA, sin ventana (D-250/D-251, opción B acordada con Flow).

La IA trabaja en segundo plano sobre **su propio documento**, nunca sobre el que la persona tiene abierto. Lo hace con
**las mismas funciones** que la ventana: `graphics_ai_core.apply(tool, d, ctx, **params)`. La ventana las llama
sobre `GraphicsView.d`; aquí se llaman sobre `Host.d`. No hay un segundo camino.

- Lo de fuera entra por un contexto explícito (`graphics_ai_core.Ctx`): la marca (una copia tomada al empezar), la
  caché de imágenes, las fotos que se pueden usar (`photo`: lo de «solo referencia» se rechaza en la herramienta) y
  las fuentes. Si una herramienta falla, `apply` deja el documento como estaba.
- `commit` guarda una instantánea (JSON) tras cada cambio: es el historial del encargo. El motor de herramientas lo
  usa para sus puntos de control y para deshacer (`token`/`rollback`). No toca el historial de la persona ni el
  registro global de `actions.bind`.
- `graphics.doc.new` es de aquí: `Ctx` da el dict y el documento vive en el encargo. Lo que solo tiene sentido con
  el lienzo (`WINDOW_ONLY`) no se ofrece.
- Fotos: la miniatura que ve el modelo (`graphics.page.thumbnail`, `layout_png`) sale de `LayoutCache`: tamaño real,
  píxeles **grises**. Lo que sale al proveedor es la composición sin una sola foto. `text_space` sí mira la foto de
  verdad, pero en local, y solo devuelve zonas. La vista previa de la persona (`preview_png`) usa la caché real y no
  sale del equipo.
- En un hilo de trabajo: solo `QImage`/`QPainter`/`QFontDatabase`.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import time

import graphics_ai_core as C
import graphics_engine as G

GRAY = "#9AA0A6"
MAX_UNDO = 300
NO_DOC = ("graphics.templates.list", "graphics.templates.slots")   # se pueden mirar antes de crear el diseño
OWN = ("graphics.doc.new",)                     # las da el encargo, no `graphics_ai_core`


class LayoutCache:
    """Caché para lo que sale: tamaño real de cada foto, píxeles de un gris liso."""

    def __init__(self, real):
        self.real = real
        self._gray = {}

    def full_size(self, path):
        return self.real.full_size(path)

    def loading(self, path) -> bool:
        return False

    def _img(self, path, max_side):
        from PySide6.QtGui import QColor, QImage
        w, h = self.full_size(path)
        if not w or not h:
            w, h = 3, 2
        s = max(1.0, float(max_side)) / max(w, h)
        key = (max(1, round(w * s)), max(1, round(h * s)))
        img = self._gray.get(key)
        if img is None:
            img = QImage(key[0], key[1], QImage.Format_RGB32)
            img.fill(QColor(GRAY))
            self._gray[key] = img
        return img

    def get(self, path, max_side, *a, **k):
        return self._img(path, max_side)

    def nearest(self, path, *a, **k):
        return self._img(path, 256)

    def forget(self, path):
        pass


def _canon(d: dict) -> str:
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


class History:
    """El historial del encargo con la forma que espera el motor (`token`/`rollback`/`describe`)."""

    def __init__(self, host: "Host"):
        self.host = host

    def token(self):
        return self.host.token()

    def rollback(self, token) -> bool:
        return self.host.restore(token)

    def describe(self) -> str:
        return (self.host.d or {}).get("name", "")


class Host:
    """Un diseño de Graphics del encargo. `d`: el diseño (None hasta `graphics.doc.new`).

    Lo propio del módulo va en unos pocos ganchos (`module`, `_prep`, `_sync`, `size_label`, `pages`, `export_pdf`,
    `save_to`, `history_key`): `flow_host.Host` los cambia y hereda lo demás (historial del encargo, diario en disco,
    fotos en gris)."""
    module = "graphics"
    core = C
    deliver, deliver_name, place_name = ".pdf", "PDF", ""        # lo que se prepara al quedárselo, y dónde se guarda

    def __init__(self, cfg_dir: str, d: dict | None = None, brand: dict | None = None, uploads: str = "",
                 real_cache=None, photo=None, fonts=None, journal: str = ""):
        self.cfg_dir = cfg_dir
        self.journal = journal                       # pasos.jsonl: cada paso al disco (sobrevive a cerrar)
        self.real_cache = real_cache or G.ImageCache()
        self.ctx = C.Ctx(cfg_dir=cfg_dir, brand=dict(brand if brand is not None else self._active_brand()),
                         cache=self.real_cache, uploads_dir=uploads, photo=photo, fonts=fonts)
        self.layout_cache = LayoutCache(self.real_cache)
        self.names = C.Names()                       # «foto N», «logo N»: la correspondencia se queda en el equipo
        self.snaps: dict[str, str] = {}
        self.order: list[tuple[str, str, float]] = []  # [(token, nombre de la acción, hora)]
        self.d = None
        self._replay()
        if d is not None:
            if self.order and self.snaps.get(self.order[-1][0]) == _canon(self._prep(copy.deepcopy(d))):
                self.d = self._prep(d)                 # se retoma tal cual: sus pasos ya están en el diario
            else:
                self.load_design(d)

    def _replay(self) -> None:
        if not self.journal or not os.path.isfile(self.journal):
            return
        with open(self.journal, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    self.snaps[r["tok"]] = r["d"]
                    self.order.append((r["tok"], r.get("label", ""), r.get("t", 0.0)))
                except (ValueError, KeyError):
                    continue                           # una línea a medias (corte de luz): se salta

    @property
    def brand(self) -> dict:
        return self.ctx.brand

    @brand.setter
    def brand(self, b: dict) -> None:
        self.ctx.brand = dict(b or {})

    def _active_brand(self) -> dict:
        try:
            import brand_core.kit as BK
            return BK.active(self.cfg_dir) or {}
        except Exception:  # noqa: BLE001
            return {}

    # ------------------------------------------------------------------ documento e historial
    # ganchos del módulo
    def _prep(self, d: dict) -> dict:
        return G.ensure_pages(d)

    def _sync(self) -> None:
        G.sync_page(self.d)

    def size_label(self) -> str:
        return G.size_label(self.d) if self.d else ""

    def pages(self) -> int:
        return len((self.d or {}).get("pages") or [1])

    def history_key(self) -> str:
        return f"{self.module}:{(self.d or {}).get('id')}"

    def export_pdf(self, path: str) -> None:
        import free_export as FE
        why = FE.blocked_path(self.module, path)     # versión gratuita: el PDF es de imprenta o vectorial
        if why:
            raise PermissionError(why)
        d = self.snapshot()
        mm = d.get("unit") == "mm"
        G.export_pdf(d, path, self.real_cache, bleed_mm=3.0 if mm else 0.0, marks=mm)

    def why_no_file(self) -> str:
        """Por qué no se prepara el archivo de entrega (versión gratuita); '' si se puede. Se le dice a la persona."""
        import free_export as FE
        return FE.blocked_path(self.module, "diseño" + self.deliver)

    def uses(self, d: dict) -> list[tuple]:
        """[(para qué, con qué)] de la entrega, si no son las de un diseño."""
        return []

    def extra_outputs(self) -> list:
        """Documentos nuevos que ha dado una herramienta además del del encargo (Flow: combinar, campaña)."""
        return []

    def save_outputs(self) -> list:
        """Guarda esos documentos al quedárselo la persona; devuelve sus rutas."""
        return []

    def load_design(self, d: dict, label: str = "Abrir") -> None:
        self.d = self._prep(d)
        self.commit(label)

    def commit(self, label: str = "") -> None:
        if self.d is None:
            return
        self._sync()
        js = _canon(self.d)
        tok = hashlib.sha256(js.encode("utf-8")).hexdigest()[:24]
        if not self.order or self.order[-1][0] != tok:
            self.snaps[tok] = js
            self.order.append((tok, label, time.time()))
            if self.journal:
                os.makedirs(os.path.dirname(self.journal), exist_ok=True)
                with open(self.journal, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"tok": tok, "label": label, "t": self.order[-1][2], "d": js},
                                       ensure_ascii=False) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
            while len(self.order) > MAX_UNDO:
                old = self.order.pop(0)[0]
                if all(t[0] != old for t in self.order):
                    self.snaps.pop(old, None)

    def token(self):
        if self.d is None:
            return None
        self._sync()
        return hashlib.sha256(_canon(self.d).encode("utf-8")).hexdigest()[:24]

    def restore(self, token) -> bool:
        if token is None:
            self.d = None
            return True
        js = self.snaps.get(token)
        if js is None:
            return False
        self.d = self._prep(json.loads(js))
        self.commit("Volver atrás")
        return True

    def history(self) -> History:
        return History(self)

    def steps(self) -> list[tuple[str, dict, float]]:
        """[(nombre, diseño, hora)] de cada paso, del primero al último (para pasarlo a la tira «Historial»)."""
        return [(label, json.loads(self.snaps[t]), when) for t, label, when in self.order if t in self.snaps]

    # ------------------------------------------------------------------ herramientas
    def handlers(self) -> dict:
        """Las que funcionan sobre este documento: las de `graphics_ai_core` sin las del lienzo, más `doc.new`."""
        out = {t: None for t in C.TOOLS if t not in C.WINDOW_ONLY}
        out.update({t: None for t in OWN})
        return out

    def call(self, action_id: str, params: dict | None = None):
        """Como `actions.bind.call`, sobre este documento: devuelve `bind.Result`. Un `ToolError` sube tal cual (el
        motor lo da como fallo con su mensaje) y el documento queda como estaba."""
        import actions as A
        from actions import bind as AB
        from actions import params as P
        if action_id not in self.handlers():
            return AB.Result(False, "unbound")
        a = A.get(action_id)
        schema = (a.params if a is not None else None) or {}
        bad = P.check(schema, params or {})
        if bad:
            return AB.Result(False, "invalid_params", problems=tuple(bad))
        args = P.fill(schema, params) or {}
        name = a.name if a is not None else action_id
        if action_id == "graphics.doc.new":
            self.load_design(C.new_design(self.ctx, **args), name)
            return AB.Result(True, "done", C.read(self.d, self.ctx))
        if self.d is None and action_id not in NO_DOC:
            raise C.ToolError("Aún no hay diseño: créalo con graphics.doc.new.")
        if action_id == "graphics.page.thumbnail":
            ctx = copy.copy(self.ctx)
            ctx.cache = self.layout_cache                         # lo que ve el modelo: fotos en gris
            return AB.Result(True, "done", C.apply(action_id, self.d, ctx, **args))
        value = C.apply(action_id, self.d, self.ctx, **args)
        if action_id not in C.READ:
            self.commit(name)
        return AB.Result(True, "done", value)

    # ------------------------------------------------------------------ imágenes
    def _png(self, d: dict, cache, page: int, side: int) -> bytes:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        views = G.page_views(d)
        page = max(0, min(page if page >= 0 else d.get("page", 0), len(views) - 1))
        img = G.thumbnail(views[page], cache, side)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    def layout_png(self, page: int = -1, side: int = 768) -> bytes:
        """Lo que puede salir del equipo: la página con las fotos en gris (sobre una copia)."""
        return self._png(self.snapshot(), self.layout_cache, page, side)

    def preview_png(self, page: int = -1, side: int = 768, d: dict | None = None) -> bytes:
        """La vista previa de la persona, con las fotos de verdad (sobre una copia). Nunca se envía."""
        return self._png(d if d is not None else self.snapshot(), self.real_cache, page, side)

    def private_names(self) -> list[tuple[str, str]]:
        """[(texto de verdad, neutro)] de todo lo que no debe salir tal cual: nombres, carpetas y rutas de las fotos del
        diseño (también las que ya estaban al abrirlo), de Subidos y de los logos de la marca. El encargo lo quita de
        todo lo que manda al proveedor."""
        def walk(v):
            if isinstance(v, dict):
                if v.get("type") == "image":
                    for k in ("path", "orig", "cut_src"):
                        if isinstance(v.get(k), str) and v[k]:
                            self.names.alias(v[k])
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(self.d or {})
        try:
            for p in C.upload_files(self.ctx):
                self.names.alias(p)
        except Exception:  # noqa: BLE001 - sin Subidos, nada
            pass
        for lg in (self.ctx.brand or {}).get("logos") or []:
            p = lg if isinstance(lg, str) else ((lg or {}).get("asset") or {}).get("path", "")
            if p:
                self.names.alias(p, "logo")
        return self.names.pairs()

    def snapshot(self) -> dict:
        return copy.deepcopy(self.d) if self.d is not None else {}

    def outgoing(self) -> dict:
        """El diseño como puede salir: sin rutas de archivos (las fotos se quedan con su `source`)."""
        def strip(v):
            if isinstance(v, dict):
                return {k: strip(x) for k, x in v.items() if k not in ("path", "src", "orig", "cut_src")}
            if isinstance(v, list):
                return [strip(x) for x in v]
            return v
        return strip(self.snapshot())

    def save_to(self, ddir: str, base: str = "", replace: str = "", expect: str = "") -> str:
        """Guarda el diseño como uno más de Graphics. Por defecto en un archivo nuevo (nunca pisa). Con `replace`,
        sustituye ese archivo solo si su contenido sigue siendo `expect` (la huella de lo último que se escribió o se
        leyó de él); si alguien lo cambió, va a uno nuevo. Escritura segura: .tmp + fsync + replace."""
        d = self.snapshot()
        G.sync_page(d)
        if replace and os.path.isfile(replace) and expect and file_sig(replace) == expect:
            write_json(replace, d)
            return replace
        os.makedirs(ddir, exist_ok=True)
        base = base or d.get("id") or "ia"
        path = os.path.join(ddir, f"{base}.json")
        n = 2
        while os.path.exists(path):
            path = os.path.join(ddir, f"{base}-{n}.json")
            n += 1
        write_json(path, d)
        return path


def file_sig(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return ""


def write_json(path: str, obj) -> None:
    from ai_system import budget as BU
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    BU.replace_file(tmp, path)        # LIBRARY o GRAPHICS pueden estar leyéndolo en ese momento

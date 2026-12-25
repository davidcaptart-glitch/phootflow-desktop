"""El trabajo de IMPRESIÓN 3D de un encargo de la IA, sin ventana (D-381): revisar las piezas, ponerlas en su postura, ahorrar material y
colocarlas en la bandeja.

Como `vector_host.Host`, sobre un `.pfprint` y con las herramientas de `print3d/ai_core.py`.

- Las mallas van en la carpeta del encargo. Nada llega a los trabajos de la persona hasta «Me lo quedo»: uno nuevo, nunca encima de otro.
- **No imprime ni habla con ninguna máquina.** Al quedárselo, cada bandeja sale en un 3MF, que se vuelve a leer antes de darlo por bueno.
  Con un aviso grave no se escribe: el trabajo se guarda y se dice por qué.
- Todo lo que escribe pasa por `why_no_file`: los límites de la versión gratuita y el derecho al espacio.
"""
from __future__ import annotations

import copy
import os
import shutil
import tempfile

import free_export as FE
from ai_system import graphics_host as GH
from print3d import ai_core as PC
from print3d import job as J

NO_DOC = ("print3d.piece.sources", "print3d.printer.list", "print3d.printer.read", "print3d.material.list", "print3d.material.read")
OWN = ("print3d.doc.new",)
COLORS = ("#B7EE6A", "#6AB8EE", "#EEB66A", "#C79BF2", "#F28C9B", "#7FE0C4")


class Host(GH.Host):
    module = "ws:print3d"
    core = PC
    deliver, deliver_name, place_name = ".3mf", "3MF para tu programa", "Impresión 3D"

    def __init__(self, cfg_dir: str, d: dict | None = None, brand: dict | None = None, uploads: str = "", real_cache=None, photo=None, fonts=None, journal: str = ""):
        super().__init__(cfg_dir, None, {}, uploads, real_cache, photo, fonts, journal)          # sin marca: aquí no se usa
        g = self.ctx
        self.ctx = PC.Ctx(**{k: getattr(g, k) for k in g.__dataclass_fields__})
        self._own = None if journal else tempfile.TemporaryDirectory(prefix="pf_print3d_", ignore_cleanup_errors=True)
        self.ctx.work = os.path.join(os.path.dirname(journal), "trabajo") if journal else self._own.name
        self.trays: list[str] = []
        self._why = (None, "")                                       # lo último que dijo `why_no_file` y de qué trabajo
        if d is not None:
            if self.order and self.snaps.get(self.order[-1][0]) == GH._canon(self._prep(copy.deepcopy(d))):
                self.d = self._prep(d)
            else:
                self.load_design(d)

    # ------------------------------------------------------------------ ganchos del módulo
    def _prep(self, d: dict) -> dict:
        return J.normalize(d)

    def _sync(self) -> None:
        self.d = J.normalize(self.d)

    def load_design(self, d: dict, label: str = "Abrir") -> None:
        d = self._prep(d)
        self._meshes(self.cfg_dir, self.ctx.work, d, d["id"])       # lo que haya añadido la persona al retocarlo a mano
        self.d = d
        self.commit(label)

    @staticmethod
    def _meshes(src: str, dst: str, d: dict, was: str) -> None:
        """Copia las mallas que usa `d` de una carpeta a otra; las que ya están, no. `was`: el id que tenía en `src`."""
        a, b = os.path.join(src, J.STORE.root_name, "proyectos", was, "mallas"), os.path.join(J.folder(dst, d), "mallas")
        for key in {k for x in d["pieces"] for k in (x["src"], x.get("fix"), (x["hollow"] or {}).get("key")) if k}:
            one, two = os.path.join(a, key + ".npz"), os.path.join(b, key + ".npz")
            if os.path.isfile(one) and not os.path.isfile(two):
                os.makedirs(b, exist_ok=True)
                shutil.copyfile(one, two + ".part")
                os.replace(two + ".part", two)

    def size_label(self) -> str:
        if not self.d:
            return ""
        n, k = sum(x["qty"] for x in self.d["pieces"]), len(self.d["trays"])
        return f"{n} pieza{'' if n == 1 else 's'}" + (f" en {k} bandeja{'' if k == 1 else 's'}" if k else "")

    def pages(self) -> int:
        return max(1, len((self.d or {}).get("trays") or ()))

    def handlers(self) -> dict:
        return {t: None for t in (*PC.TOOLS, *OWN)}

    def call(self, action_id: str, params: dict | None = None):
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
        if action_id in OWN:
            self.load_design(PC.new_job(self.ctx, **args), name)
            return AB.Result(True, "done", PC.read(self.d, self.ctx))
        if self.d is None and action_id not in NO_DOC:
            raise PC.ToolError("Aún no hay ningún trabajo: créalo con print3d.doc.new.")
        value = PC.apply(action_id, self.d, self.ctx, **args)
        if action_id not in PC.READ:
            self.commit(name)
        elif action_id == "print3d.doc.check":
            self.why_no_file()                                       # se calcula aquí, en el hilo del encargo: la ventana solo lo lee
        return AB.Result(True, "done", value)

    # ------------------------------------------------------------------ la batería
    def prepare(self, case: dict) -> None:
        """Las piezas y las fichas inventadas de un encargo de prueba, solo en memoria: nada de la persona."""
        from print3d import cards as K
        self.ctx.given = PC.samples(case.get("pieces") or ())
        self.ctx.printers = [K.printer(m) for m in case.get("printers") or ()]
        self.ctx.materials = [K.material(m) for m in case.get("materials") or ()]

    def judge_view(self) -> dict:
        if not self.d:
            return {}
        pages = [{"elements": [{"type": "shape", "id": o["id"], "fill": ""} for o in tr]} for tr in self.d["trays"]] or [{"elements": []}]
        return {"unit": "mm", "pages": pages, "job": self.d}

    # ------------------------------------------------------------------ imágenes
    def _png(self, d: dict, _cache, page: int, side: int) -> bytes:
        import cv2
        import numpy as np

        from print3d import picture as PI
        if not d.get("pieces"):
            return b""
        desk, w, h = PC.Desk(d, self.ctx), int(side), max(64, int(side) * 3 // 4)
        if d["trays"]:
            pr, k = desk.printer(), max(0, min(page, len(d["trays"]) - 1))
            bodies = J.bodies(d, k, desk.solid_of)
            bed = (pr.get("x_mm") or 200.0, pr.get("y_mm") or 200.0)
            img = PI.tray(bodies, bed, w, h, {x["id"]: COLORS[i % len(COLORS)] for i, x in enumerate(d["pieces"])})
        else:
            img = PI.draw(*desk.mesh_of(d["pieces"][-1]), w, h, color=COLORS[0])
        a = img[..., 3:] / 255.0
        rgb = (img[..., :3] * a + np.array([24, 28, 40]) * (1 - a)).astype(np.uint8)
        return cv2.imencode(".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))[1].tobytes()

    def private_names(self) -> list[tuple[str, str]]:
        for x in (self.d or {}).get("pieces") or ():
            PC.known_as(self.ctx, x)
        return [(real, alias) for real, alias in self.ctx.alias.items() if len(real) > 2]

    def outgoing(self) -> dict:
        d = self.snapshot()
        for x in d.get("pieces", ()):
            x["name"] = PC.known_as(self.ctx, x)                     # antes de quitarle de dónde vino: de eso depende
            x.pop("from", None)
        return d

    def uses(self, d: dict) -> list[tuple]:
        n, why = len(d.get("trays") or ()), self._why[1] if self._why[0] == self.token() else ""
        file = ("Para tu programa de impresión", "No habrá 3MF: " + why) if why else \
            ("Para tu programa de impresión", ("Un 3MF en milímetros" if n == 1 else f"{n} archivos 3MF, uno por bandeja") + ". Los soportes y los ajustes los pones allí: PhootFlow no imprime.")
        return [file, ("Para cambiarlo cuando quieras", "El trabajo, con cada pieza, su postura y su sitio en la bandeja", "layers")]

    # ------------------------------------------------------------------ guardar («Me lo quedo»)
    def why_no_file(self) -> str:
        """Por qué no se prepara el 3MF; '' si se puede. Mira todas las bandejas: puede tardar."""
        why = self._look()
        self._why = (self.token(), why)
        return why

    def _look(self) -> str:
        why = FE.blocked_path(self.module, "bandeja" + self.deliver)
        ent = FE._ent()
        if not why and ent is not None:                              # los espacios no entran en la versión gratuita
            from workspaces import gate as WG
            from workspaces import registry as WR
            WR.load_builtin()
            acc = WG.target_access(self.module, ent)
            why = "" if acc.ok else (acc.message or WG.short_offer(acc))
        if why or not self.d:
            return why
        if not self.d["trays"]:
            return "todavía no hay piezas colocadas en una bandeja."
        desk = PC.Desk(self.snapshot(), self.ctx)
        for k in range(len(desk.doc["trays"])):
            if stops := desk.stops(k):
                return stops[0]
        return ""

    def export_pdf(self, path: str) -> None:
        """Cada bandeja en su 3MF: la primera en `path` y las demás al lado, sin pisar ninguno."""
        from print3d import save as SV
        if why := self.why_no_file():
            raise PermissionError(why)
        d, (stem, ext) = self.snapshot(), os.path.splitext(path)
        self.trays = []
        for k in range(len(d["trays"])):
            to, n = path if not k else f"{stem} - bandeja {k + 1}{ext}", 2
            while k and os.path.exists(to):
                to, n = f"{stem} - bandeja {k + 1}-{n}{ext}", n + 1
            SV.save(to, J.output(self.ctx.work, d, k), d["name"])
            if k:
                self.trays.append(to)

    def save_outputs(self) -> list:
        out, self.trays = self.trays, []
        return out

    def save_to(self, ddir: str = "", base: str = "", replace: str = "", expect: str = "") -> str:
        """Un trabajo más de IMPRESIÓN 3D. Nuevo por defecto; con `replace`, solo si ese archivo sigue como se escribió (`expect`)."""
        d = self.snapshot()
        was = d["id"]
        path = J.STORE.path_of(self.cfg_dir, was)
        same = bool(replace and expect) and os.path.normcase(replace) == os.path.normcase(path) and GH.file_sig(replace) == expect
        if os.path.exists(path) and not same:
            d["id"] = J.new_id()
        self._meshes(self.ctx.work, self.cfg_dir, d, was)
        out = J.STORE.save(self.cfg_dir, d)
        if d["id"] != was:
            self._meshes(self.ctx.work, self.ctx.work, d, was)
        self.d = self._prep(d)
        return out

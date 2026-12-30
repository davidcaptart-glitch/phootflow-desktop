"""«Exportar lo que ves» (sin Qt): un archivo por panel visible de las vistas del Shell (`shell_views`).

La ventana (sesión de diseño) da el estado de las vistas y, por entorno, su **exportador**: un objeto con

    describe(pane: dict, opts: dict) -> dict | str
        lo que exportaría ese panel: {"format": "png", "name": "logo", "label": "…"} (sin carpeta ni ruta: las
        pone este motor), o un texto con el motivo si no puede («Sin documento abierto»…);
    export(task: Task, progress: callable(0..1), cancelled: callable() -> bool) -> list[str]
        escribe en `task.path` (o junto a él si el formato da varios archivos) y devuelve lo escrito.

`plan` → las tareas (qué exporta cada panel, formato, nombre y carpeta, o por qué no); `run` las ejecuta en orden
con progreso total y cancelación entre tareas y dentro de ellas. Nunca pisa un archivo: si el nombre está cogido
(en disco o por otra tarea) añade « (2)», « (3)»… Un documento abierto en dos paneles se exporta una vez.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import shell_views as SV
from textos import claro

ENV_LABEL = {"events": "EVENTS", "studio": "STUDIO", "edits": "EDITS", "graphics": "GRAPHICS", "vector": "VECTOR",
             "fashion": "FASHION", "flow": "FLOW", "render": "RENDER", "forms": "FORMS",
             "sculpt": "SCULPT", "video": "VIDEO", "music": "COMPOSE"}


@dataclass
class Task:
    pane: int
    env: str
    target: str
    doc: str | None
    ok: bool
    reason: str = ""
    format: str = ""
    name: str = ""
    folder: str = ""
    path: str = ""
    label: str = ""
    extra: dict = field(default_factory=dict)   # lo que el exportador devolvió de más (lo recibe tal cual)


@dataclass
class Result:
    done: list = field(default_factory=list)      # (Task, [rutas])
    failed: list = field(default_factory=list)    # (Task, mensaje)
    skipped: list = field(default_factory=list)   # Task (no exportables o sin hacer por cancelar)
    cancelled: bool = False

    @property
    def files(self) -> list[str]:
        return [f for _t, fs in self.done for f in fs]


class Cancelled(Exception):
    """Un exportador puede lanzarla al ver `cancelled()`."""


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str) -> str:
    s = _BAD.sub("_", (name or "").strip()).strip(" .")
    return s[:120] or "exportado"


def _unique(folder: str, name: str, ext: str, taken: set) -> str:
    base = os.path.join(folder, f"{name}.{ext}" if ext else name)
    k = 2
    path = base
    while os.path.normcase(path) in taken or os.path.exists(path):
        path = os.path.join(folder, f"{name} ({k}).{ext}" if ext else f"{name} ({k})")
        k += 1
    taken.add(os.path.normcase(path))
    return path


def plan(state: dict, exporters: dict, folder: str, opts: dict | None = None) -> list[Task]:
    """Una tarea por panel visible, en orden de pantalla. `exporters`: {entorno o «ws:id»: exportador} (el del
    workspace manda sobre el de su entorno). `opts` pasa al exportador (formato pedido, tamaño…)."""
    opts = dict(opts or {})
    tasks, taken, seen = [], set(), {}
    for i, p in SV.visible(state):
        env, target, doc = p["env"], SV.target_of(p), p.get("doc")
        t = Task(pane=i, env=env, target=target, doc=doc, ok=False, folder=folder)
        ex = exporters.get(target) or exporters.get(env)
        d = SV._norm_doc(doc)
        if d is not None and d in seen:
            t.reason = f"Es el mismo documento del panel {seen[d] + 1}: se exporta una vez"
        elif ex is None:
            t.reason = f"{ENV_LABEL.get(env, env)} aún no sabe exportar desde aquí"
        else:
            try:
                got = ex.describe(dict(p), opts)
            except Exception as e:  # noqa: BLE001  (un exportador roto no tumba el plan)
                got = f"No se pudo preparar: {claro(e)}"
            if isinstance(got, str) or not got:
                t.reason = got or "No hay nada que exportar"
            elif fmt_blocked(env, got):
                t.reason = fmt_blocked(env, got)           # versión gratuita (D-274): con su motivo
            else:
                fmt = str(got.get("format") or "").lower().lstrip(".")
                t.ok, t.format = True, fmt
                t.name = safe_name(got.get("name") or os.path.splitext(os.path.basename(doc or ""))[0]
                                   or f"panel {i + 1}")
                t.label = got.get("label") or f"{ENV_LABEL.get(env, env)} · {t.name}.{fmt}"
                t.extra = {k: v for k, v in got.items() if k not in ("format", "name", "label")}
                t.path = _unique(folder, t.name, fmt, taken)
        if d is not None and t.ok:
            seen[d] = i
        tasks.append(t)
    return tasks


def fmt_blocked(env: str, got: dict) -> str:
    """El motivo si el formato que propone un exportador no sale en la versión gratuita de `env` ("" si sale)."""
    import free_export as FE
    fmt = str(got.get("format") or "").lower().lstrip(".")
    return FE.blocked_path(env, "x." + fmt) if fmt else ""


def note_exports(files, derived_from=None, module: str = "") -> None:
    """Cuenta a LIBRARY lo exportado (`library.exports.record_export`, P6): por referencia, «derivada de» su origen.
    Nunca bloquea ni falla; lo que ya lee LIBRARY da el mismo id.

    Es también el «después de exportar» común: antes de contarlo, `free_export.finish` aplica la versión gratuita
    (D-274, D-289: 2048 px, sin marca) si `module` va en gratuita; en «completo» no toca nada."""
    if module:
        import free_export as FE
        FE.finish(module, [f for f in files or () if isinstance(f, str)], quiet=True)    # lo que falle, se dice
    try:
        from library import exports as LX
        src = derived_from if isinstance(derived_from, str) and os.path.isfile(derived_from) else None
        for f in files or ():
            if isinstance(f, str) and os.path.isfile(f):
                LX.record_export(f, derived_from=src, module=module or "")
    except Exception:  # noqa: BLE001
        pass
    try:   # modo híbrido elegido por el usuario: lo exportado sube a la nube en segundo plano (STORAGE S4)
        import storage.hooks as SH
        SH.after_files(files)
    except Exception:  # noqa: BLE001
        pass


def run(tasks: list[Task], exporters: dict, progress=None, cancelled=None) -> Result:
    """Ejecuta las tareas `ok` en orden. `progress(hechas, total, tarea, fracción_total)`; `cancelled()` → True
    para parar (entre tareas y, si el exportador la consulta, dentro de una). Lo que falla no para lo demás."""
    res = Result()
    todo = [t for t in tasks if t.ok]
    res.skipped = [t for t in tasks if not t.ok]
    total = len(todo)
    stop = cancelled or (lambda: False)
    for k, t in enumerate(todo):
        if stop():
            res.cancelled = True
            res.skipped += todo[k:]
            break
        ex = exporters.get(t.target) or exporters.get(t.env)

        def sub(f, k=k, t=t):
            if progress is not None:
                f = max(0.0, min(1.0, float(f)))
                progress(k, total, t, (k + f) / total if total else 1.0)
        sub(0.0)
        try:
            if t.folder:
                os.makedirs(t.folder, exist_ok=True)
            files = list(ex.export(t, sub, stop) or [])
        except Cancelled:
            res.cancelled = True
            res.skipped += todo[k:]
            break
        except Exception as e:  # noqa: BLE001
            res.failed.append((t, str(e) or type(e).__name__))
            continue
        if stop():   # cancelado durante esta: lo escrito cuenta, lo demás no
            res.done.append((t, files))
            res.cancelled = True
            res.skipped += todo[k + 1:]
            break
        res.done.append((t, files))
        note_exports(files, t.doc, t.env)
        sub(1.0)
    if progress is not None and not res.cancelled:
        progress(total, total, None, 1.0)
    return res


def summary(res: Result) -> str:
    parts = [f"{len(res.files)} archivo{'s' if len(res.files) != 1 else ''}"]
    if res.failed:
        parts.append(f"{len(res.failed)} con error")
    if res.skipped:
        parts.append(f"{len(res.skipped)} sin exportar")
    if res.cancelled:
        parts.append("cancelado")
    return ", ".join(parts)


def export_summary(total: int, fails: list, where: str) -> str:
    """El aviso al acabar de exportar: cuántas salieron y, si alguna no, cuáles."""
    done = total - len(fails)
    if not fails:
        return f"Exportadas {done} en «{where}»."
    names = ", ".join(fails[:3]) + (f" y {len(fails) - 3} más" if len(fails) > 3 else "")
    verb = "No se pudo exportar" if len(fails) == 1 else "No se pudieron exportar"
    return f"Exportadas {done} de {total} en «{where}». {verb}: {names}."


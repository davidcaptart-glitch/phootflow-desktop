"""«Compartir…» desde cualquier módulo (C6, D-256): la ventana de dos pasos ya aprobada (`share_ui.ShareDialog`) sobre
la pieza común `collab.transport.module_share`. Sin pantallas nuevas.

Qué se comparte desde cada módulo (`WHAT`; Events y Flow tienen el suyo: la entrega y las galerías y revisiones):

| Módulo   | Qué                                         | Formato                                   |
|----------|---------------------------------------------|-------------------------------------------|
| Studio   | la foto a la vista, con su revelado         | JPG revelado (`studio_engine.export`)     |
| Edits    | la foto a la vista, con sus capas           | JPG compuesto (`edits_engine.export`)     |
| Graphics | el diseño a la vista                        | JPG del diseño (`graphics_engine.export_raster`) |
| Vector   | cada mesa de trabajo                        | PNG por mesa (`vector_render.export_png`) |
| Fashion  | la prenda como se ve en el visor            | imagen del visor 3D                       |
| Render   | la vista del visor                          | imagen; el archivo 3D, solo a propósito   |
| Forms    | la vista del visor                          | imagen; el archivo 3D, solo a propósito   |
| Sculpt   | la vista del visor                          | imagen; el archivo 3D, solo a propósito   |

Todo sube como copia reducida con marca (la pieza común). El archivo 3D editable de Render, Forms y Sculpt solo si se
elige «También el archivo 3D…», con el aviso de que sale sin marca y se puede abrir y cambiar. Render puede dar además
un vídeo de la escena (`RenderView.video_to_share`: el último si la escena no ha cambiado, si no lo hace en su cola y
Compartir sigue al acabar), que sube con la marca quemada en cada fotograma (`protection.video`). Forms y Sculpt: sin
vídeo (su visor no graba). Un módulo sin nada abierto, o que no puede hacer la imagen, lo dice con el motivo
(`NotYet`).

`share_current(shell)` = Archivo › «Compartir…» y la acción `shell.share` (Ctrl+K): el módulo a la vista.
`share(view, module, cfg, parent)` = lo mismo con una vista dada (pruebas: `drive_factory`, `ask`, `sync`)."""
from __future__ import annotations

import os
import threading

import temporales
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QMessageBox

import settings_link as SL

tr = SL.tr

WHAT = {"studio": "la foto con su revelado", "edits": "la foto con sus capas", "graphics": "el diseño",
        "vector": "las mesas de trabajo", "fashion": "la prenda como se ve", "render": "la vista del visor",
        "forms": "la vista del visor", "sculpt": "la vista del visor", "jewelry": "la ficha del cliente"}
THREE_D = ("render", "forms", "sculpt")
SPACE_PAGES = ("gallery", "delivery", "portal")   # «Compartir…» en un espacio: su página para compartir, por este orden

# Sustituibles en pruebas
drive_factory = None
ask = None                 # fn(título, texto, botones) -> índice del botón o -1
sync = False


class NotYet(Exception):
    """Este módulo aún no puede compartir lo que hay a la vista: el texto dice por qué."""


# ------------------------------------------------------------------ qué sale de cada módulo
def _studio(view, tmp):
    import studio_engine as SE
    cur = getattr(view, "cur", None)
    if cur is None or not getattr(cur, "path", ""):
        raise NotYet(tr("Abre una foto en Studio para compartirla."))
    out = os.path.join(tmp, os.path.splitext(os.path.basename(cur.path))[0] + ".jpg")
    SE.export(cur.path, dict(getattr(cur, "settings", None) or {}), out, quality=92, long_side=2048)
    return os.path.splitext(os.path.basename(cur.path))[0], cur.path, [(out, os.path.basename(out), cur.path, "")]


def _edits(view, tmp):
    import edits_engine as EE
    cur = getattr(view, "cur", None)
    if cur is None or getattr(view, "doc", None) is None:
        raise NotYet(tr("Abre una foto en Edits para compartirla."))
    out = os.path.join(tmp, os.path.splitext(os.path.basename(cur.path))[0] + ".jpg")
    EE.export(view.folder, cur.path, view.doc, out, "jpg", 92, long_side=2048)
    return os.path.splitext(os.path.basename(cur.path))[0], cur.path, [(out, os.path.basename(out), cur.path, "")]


def _graphics(view, tmp):
    import graphics_engine as G
    d = getattr(view, "d", None)
    if not d:
        raise NotYet(tr("Abre un diseño en Graphics para compartirlo."))
    name = d.get("name") or tr("Diseño")
    out = os.path.join(tmp, "diseño.jpg")
    G.export_raster(d, out, view.canvas.cache)
    src = os.path.join(getattr(view, "ddir", ""), f"{d.get('id', '')}.json")
    return name, src, [(out, f"{name}.jpg", src, "")]


def _vector(view, tmp):
    import vector_render as VR
    doc = getattr(view, "doc", None)
    boards = (doc or {}).get("artboards") or []
    if not doc or not boards:
        raise NotYet(tr("Este dibujo no tiene mesas de trabajo que compartir."))
    src = getattr(view, "path", "") or ""
    name = os.path.splitext(os.path.basename(src))[0] if src else tr("Dibujo")
    items = []
    for i, b in enumerate(boards):
        out = os.path.join(tmp, f"mesa{i}.png")
        VR.export_png(doc, out, i)
        items.append((out, f"{b.get('name') or tr('Mesa {n}').format(n=i + 1)}.png", src, str(i)))
    return name, src, items


def _grab(widget, tmp, name):
    """La imagen de un visor (OpenGL o no), tal cual se ve."""
    if widget is None:
        raise NotYet(tr("No hay visor del que sacar la imagen."))
    img = widget.grabFramebuffer() if hasattr(widget, "grabFramebuffer") else widget.grab().toImage()
    if img.isNull() or img.width() < 8:
        raise NotYet(tr("El visor no da imagen ahora mismo (¿está oculto?)."))
    out = os.path.join(tmp, name)
    img.save(out)
    return out


def _fashion(view, tmp):
    doc = getattr(view, "doc", None)
    if not doc:
        raise NotYet(tr("Abre un proyecto en Fashion para compartirlo."))
    src = ""
    try:
        import fashion_doc as FD
        src = FD.path_of(view.cfg, doc["id"])
    except Exception:  # noqa: BLE001 - sin guardar aún: solo la imagen
        pass
    out = _grab(getattr(view, "viewer", None), tmp, "prenda.png")
    name = doc.get("name") or tr("Prenda")
    return name, src or "", [(out, f"{name}.png", src or out, "")]


def _three_d(view, tmp):
    if getattr(view, "fresh", False):
        raise NotYet(tr("Guarda el modelo antes de compartirlo."))
    src = view.path() if hasattr(view, "path") else ""
    viewer = getattr(view, "viewer", None) or getattr(view, "v", None)
    out = _grab(viewer, tmp, "vista.png")
    name = os.path.splitext(os.path.basename(src))[0] if src else tr("Modelo")
    return name, src, [(out, f"{name}.png", src or out, "vista")]


def _jewelry(view, tmp):
    """Joyería: la ficha del cliente, sin costes ni avisos."""
    if not getattr(view, "doc", None) or not view.solid_ok():
        raise NotYet(tr("La joya aún se está calculando."))
    name, src = view.doc["name"], view.current_path() or ""
    return name, src, [(p, f"{name} {i + 1}.png", src or p, f"ficha-{i + 1}") for i, p in enumerate(view.deliver.client_images(tmp))]


ADAPTERS = {"studio": _studio, "edits": _edits, "graphics": _graphics, "vector": _vector, "fashion": _fashion,
            "render": _three_d, "forms": _three_d, "sculpt": _three_d, "jewelry": _jewelry}


def unsaved(view) -> bool:
    """Si el módulo tiene cambios sin guardar (lo que se comparte es lo que se ve; se avisa)."""
    for a in ("dirty", "modified", "_dirty", "unsaved"):
        v = getattr(view, a, None)
        if callable(v):
            try:
                v = v()
            except Exception:  # noqa: BLE001
                continue
        if isinstance(v, bool) and v:
            return True
    hist = getattr(view, "hist", None)             # Render, Forms, Sculpt: el historial sabe si se guardó
    try:
        if hist is not None and callable(getattr(hist, "dirty", None)) and hist.dirty():
            return True
    except Exception:  # noqa: BLE001
        pass
    return bool(getattr(view, "isWindowModified", lambda: False)())


# ------------------------------------------------------------------ la ventana
def _ask(parent, title, text, buttons) -> int:
    if ask is not None:
        return ask(title, text, buttons)
    m = QMessageBox(parent)
    m.setWindowTitle(title)
    m.setText(text)
    bs = [m.addButton(b, QMessageBox.AcceptRole if i == 0 else QMessageBox.ActionRole) for i, b in enumerate(buttons)]
    m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
    m.exec()
    return bs.index(m.clickedButton()) if m.clickedButton() in bs else -1


def _drive(cfg):
    if drive_factory is not None:
        return drive_factory()
    try:
        import drive as D
        d = D.Drive(cfg)
        return d if not hasattr(d, "connected") or d.connected() else None
    except Exception:  # noqa: BLE001
        return None


class _Bridge(QObject):
    done = Signal(object)


_running: list = []


def share(view, module: str, cfg: str, parent=None, on_done=None) -> dict | None:
    """Prepara, pregunta y publica. Devuelve el resultado (síncrono) o None (cancelado, en un hilo o no se puede)."""
    from collab.transport import module_share as MS
    import share_ui as SU
    fn = ADAPTERS.get(module)
    if fn is None:
        _ask(parent, tr("Compartir"), tr("Desde aquí aún no se comparte: usa Exportar."), [tr("Entendido")])
        return None
    tmp = temporales.carpeta("pf_compartir_")
    try:
        title, ref, raw = fn(view, tmp)
    except NotYet as e:
        _ask(parent, tr("Compartir"), str(e), [tr("Entendido")])
        return None
    except Exception as e:  # noqa: BLE001 - no se pudo hacer la imagen: se dice
        _ask(parent, tr("Compartir"), tr("No se ha podido preparar la imagen: {e}").format(e=e), [tr("Entendido")])
        return None
    items = [MS.Item(p, n, key=k, source=s) for p, n, s, k in raw]
    video = module == "render" and callable(getattr(view, "video_to_share", None))
    if module in THREE_D and (video or ref and os.path.isfile(ref)):
        opts = [tr("La imagen de la vista")] + ([tr("La vista y un vídeo de la escena")] if video else [])
        opts += [tr("También el archivo 3D…")] if ref and os.path.isfile(ref) else []
        c = _ask(parent, tr("¿Qué compartes?"),
                 tr("Por defecto, la imagen de la vista, con marca. El vídeo también lleva la marca en cada fotograma. "
                    "El archivo 3D editable solo si hace falta.") if video else
                 tr("Por defecto, la imagen de la vista, con marca. El archivo 3D editable solo si hace falta."), opts)
        if c < 0:
            return None
        if opts[c] == tr("También el archivo 3D…"):
            import free_export as FE
            import free_export_ui as FEU
            if FEU.deny(parent, module, FE.VECTOR, tr("Compartir el archivo 3D")):    # versión gratuita (D-281)
                return None
            if _ask(parent, tr("El archivo 3D sale sin protección"), MS.EDITABLE_WARN,
                    [tr("Compartirlo igualmente")]) != 0:
                return None
            items.append(MS.Item(ref, os.path.basename(ref), key="editable", source=ref, editable=True))
        elif opts[c] == tr("La vista y un vídeo de la escena"):
            return _with_video(view, module, cfg, parent, on_done, title, ref, items)
    return _go(view, module, cfg, parent, on_done, title, ref, items)


def _with_video(view, module, cfg, parent, on_done, title, ref, items):
    """Pide el vídeo a Render y sigue al tenerlo: al momento si ya estaba hecho, si no cuando acaba en su cola."""
    from collab.transport import module_share as MS
    state = {"out": None, "wait": None}

    def got(path, why):
        if state["wait"] is not None:
            state["wait"].close()
        if not path:
            _ask(parent, tr("Compartir"), tr("No hay vídeo que compartir: {e}").format(e=why or tr("no se ha hecho.")),
                 [tr("Entendido")])
            return
        name = os.path.splitext(items[0].name)[0] if items else title
        state["out"] = _go(view, module, cfg, parent, on_done, title, ref,
                           items + [MS.Item(path, f"{name}.mp4", key="video", source=ref or path, video=True)])
    jid = view.video_to_share(got)
    if jid and ask is None:                       # se está haciendo: se dice, sin bloquear la ventana
        m = QMessageBox(QMessageBox.Information, tr("Compartir"),
                        tr("Haciendo el vídeo de la escena: lo ves avanzar en Resultado. Al acabar sigue Compartir."),
                        QMessageBox.Ok, parent)
        m.setModal(False)
        m.show()
        state["wait"] = m
    return state["out"]


def _go(view, module, cfg, parent, on_done, title, ref, items):
    from collab.transport import module_share as MS
    import share_ui as SU
    if unsaved(view):
        if _ask(parent, tr("Hay cambios sin guardar"),
                tr("Se comparte lo que ves ahora, aunque no esté guardado."), [tr("Seguir")]) != 0:
            return None
    plan = MS.plan(cfg, items)
    if not plan["ok"]:
        text = "\n".join(f"· {n}: {w}" for n, w in plan["out"])
        left = MS.shared_blocked(cfg, module, ref or title, plan["blocked"])
        if left:                                   # ya estaba en el enlace y ahora no puede salir: se saca
            drive = _drive(cfg)
            try:
                if drive is None:
                    raise RuntimeError(tr("Google Drive no está conectado"))
                n = MS.withdraw_blocked(drive, cfg, module, ref or title, plan["blocked"])
                text += "\n\n" + tr("{n} ya estaba en el enlace compartido: se ha sacado y ya no se ve.").format(n=n)
            except Exception as e:  # noqa: BLE001 - se dice: sigue a la vista hasta que se quite
                text += "\n\n" + tr("{n} ya estaba en el enlace compartido y sigue a la vista ({e}). Quita el acceso "
                                    "en «Enlaces compartidos».").format(n=len(left), e=e)
        _ask(parent, tr("No queda nada que compartir"), text, [tr("Entendido")])
        return None
    images = []
    for it in plan["ok"][:7]:
        if not it.editable and not it.video:
            from PySide6.QtGui import QImage
            im = SU.qimage_rgb(QImage(it.path))
            if im is not None:
                images.append(im)
    dlg = SU.ShareDialog(parent, "review", title, len(plan["ok"]), images, cfg,
                         title=tr("Compartir desde {m}").format(m=MS.MODULES[module]))
    if ask is None:
        if dlg.exec() != QDialog.Accepted or not dlg.result:
            return None
        res = dlg.result
    else:
        res = {"name": title, "profile": dlg.profile, "days": dlg.days, "comments": True, "mark_scope": ""}
    from collab.transport import protection_prefs as PPF
    scope = res.get("mark_scope", "")              # «Quitar la marca»: «once» o «always»; '' = con su perfil
    says = tr("Sale: {w} de {m} ({n}), en copias reducidas y sin marca de agua.") if scope else tr(
        "Sale: {w} de {m} ({n}), en copias reducidas con marca.")
    k = len([i for i in plan["ok"] if not i.editable and not i.video])
    lines = [says.format(n=tr("1 imagen") if k == 1 else tr("{k} imágenes").format(k=k), w=WHAT[module],
                         m=MS.MODULES[module])]
    if any(i.video for i in plan["ok"]):
        lines.append(tr("Y el vídeo de la escena, reducido y sin marca de agua, sin sonido.") if scope else
                     tr("Y el vídeo de la escena, reducido y con la marca en cada fotograma, sin sonido."))
    lines += [f"· {n}: {w}" for n, w in plan["out"]] + plan["notes"]
    import free_export as FE
    if FE.notice(module):                          # versión gratuita (D-274): también al compartir
        lines.append(FE.notice(module))
    if _ask(parent, tr("Compartir"), "\n".join(lines) + "\n\n" + tr("¿Subir a tu Drive y crear el enlace?"),
            [tr("Compartir")]) != 0:
        return None
    drive = _drive(cfg)
    if drive is None:
        _ask(parent, tr("Compartir"), tr("Conecta Google Drive en Ajustes › Almacenamiento y nube para compartir."),
             [tr("Entendido")])
        return None
    profile = PPF.NO_MARK if scope else res.get("profile", "")

    def run():
        try:
            out = MS.publish(drive, cfg, module, ref or title, res.get("name") or title, plan["ok"],
                             profile=profile, days=res.get("days", "default"),
                             comments=res.get("comments", True))
            if scope:
                PPF.mark_off(cfg, "review", scope, str(out.get("link", "")), res.get("name") or title)
            return out
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)}

    def done(out):
        if out.get("url"):
            QGuiApplication.clipboard().setText(out["url"])
        if on_done:
            on_done(out)
        else:
            _ask(parent, tr("Compartir"), tr("No se ha compartido: {e}").format(e=out["error"]) if out.get("error")
                 else tr("Compartido. El enlace está copiado y en «Enlaces compartidos»; los comentarios llegarán "
                         "a «Te toca»."), [tr("Entendido")])
    if sync:
        out = run()
        done(out)
        return out
    br = _Bridge()
    br.done.connect(lambda out: (done(out), _running.remove(br)))
    _running.append(br)
    threading.Thread(target=lambda: br.done.emit(run()), daemon=True).start()
    return None


def share_current(shell) -> None:
    """Archivo › «Compartir…» y Ctrl+K: lo del módulo a la vista. Events y Flow, con lo suyo."""
    import library_ui as LU
    import shell_open as SO
    env = SO.current(shell)
    if env == "events":
        _ask(shell, tr("Compartir"), tr("En Events se comparte la entrega al exportar (Sesión › Exportar)."),
             [tr("Entendido")])
        return
    if env == "flow":
        _ask(shell, tr("Compartir"), tr("En Flow, la pestaña «Compartir» crea la galería o la revisión."),
             [tr("Entendido")])
        return
    if env.startswith("ws:"):                      # un espacio con galería, entrega o portal propios: allí
        try:
            frame = getattr(shell._ws_views().get(env), "frame", None)
            key = next((k for k in SPACE_PAGES if k in frame.keys() and not frame.is_locked(k)), None)
        except Exception:  # noqa: BLE001 - sin vista o sin páginas: se dice abajo
            key = None
        if key:
            frame.go(key)
            return
    view = getattr(shell, env, None)
    if view is None or env not in ADAPTERS:
        _ask(shell, tr("Compartir"), tr("Desde aquí aún no se comparte."), [tr("Entendido")])
        return
    share(view, env, LU._cfg_dir(shell), shell)

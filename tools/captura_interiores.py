"""Inventario de interiores con el marco nuevo encendido: abre de verdad las pantallas y los diálogos de un módulo y los fotografía.
Un diálogo que se abre se fotografía y se cancela: no exporta, no envía ni borra nada (las acciones que no se deshacen no se pulsan).

    python tools/captura_interiores.py <carpeta> events|studio|edits|graphics|flow|vector|fashion|library|shell|ws:<id> [1366x768]
"""
import faulthandler
import json
import os
import re
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.environ.get("QT_QPA_PLATFORM", "offscreen") == "offscreen":                     # la pantalla de mentira mide lo que se pide, no 800 × 800
    _s = next((x for x in sys.argv[3:] if x[0].isdigit()), "1366x768").split("x")
    _f = os.path.join(tempfile.mkdtemp(), "pantalla.json")
    json.dump({"screens": [{"name": "una", "x": 0, "y": 0, "width": int(_s[0]), "height": int(_s[1]), "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}, open(_f, "w"))
    os.chdir(os.path.dirname(_f))                                                     # el nombre no admite los dos puntos de «C:»
    os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=pantalla.json"
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QDesktopServices  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QLineEdit, QMenu, QMessageBox  # noqa: E402

LIMIT = 50          # segundos en total: lo que falte se dice
SKIP = ("quit", "close_window", "revoke", "sign", "publish", "upload", "demo", "restart", "update_check", "fullscreen", "to_garment", ".place_", "edit_in_")


def pump(s: float = .15) -> None:
    t = time.time() + s
    while time.time() < t:
        QCoreApplication.processEvents()
        time.sleep(.004)


class Shots(QObject):
    """Fotografía cada diálogo y lo cancela."""

    def __init__(self, dest: str, tag: str, size=(1366, 768)):
        super().__init__()
        self.dest, self.tag, self.rows, self.now, self.seen, self.size = dest, tag, [], "", set(), size

    def take(self, w, kind: str = "diálogo") -> None:
        name = type(w).__name__
        key = (kind, name, w.windowTitle() if kind == "diálogo" else self.now)
        if key in self.seen:
            return
        self.seen.add(key)
        if w.windowState() & Qt.WindowMaximized:
            w.setWindowState(Qt.WindowNoState)
            w.resize(*self.size)
        if type(w).__name__ == "SideSheet":
            w.resize(w._w, self.size[1] - 48)
        pump(.35)
        pump(.1)
        file = f"{self.tag.replace(':', '_')}_{len(self.rows):02d}_{re.sub('[^0-9A-Za-z]+', '_', name)}.png"
        w.grab().save(os.path.join(self.dest, file))
        self.rows.append({"kind": kind, "class": f"{type(w).__module__}.{name}", "title": w.windowTitle(), "from": self.now, "size": [w.width(), w.height()],
                          "dressed": bool(w.property("inTone")), "file": file})

    def eventFilter(self, o, e):     # noqa: N802
        if e.type() == QEvent.Show and isinstance(o, QDialog) and o.isWindow() and not o.property("shot"):
            o.setProperty("shot", True)
            QTimer.singleShot(0, lambda: self.later(o))
        elif e.type() == QEvent.Show and isinstance(o, QMenu):       # un menú espera un clic: se cierra solo
            QTimer.singleShot(40, o.close)
        return False

    def later(self, o) -> None:
        try:
            if o.isVisible():
                self.take(o)
                o.reject()
        except RuntimeError:
            pass


def academy_extra(sh, shots) -> None:
    """Academy entera: sus tres páginas, una ficha, buscar sin resultados, los editores y la receta guiada."""
    from academy.ui.analyze_ui import AnalyzeDialog
    from academy.ui.builder import RecipeEditor
    from academy.ui.editor import TutorialEditor
    sh.switch("studio", quiet=True)
    w = sh.open_academy()
    w.setProperty("shot", True)
    w.resize(*shots.size)
    pump(.5)

    def page(name):
        shots.now = name
        shots.take(w, "pantalla")
    ts = w.store.tutorials()
    for i, t in enumerate(ts[:3]):
        w.store.set_progress(t["id"], (.4, .7, 1.0)[i]) if hasattr(w.store, "set_progress") else None
    for k in ("discover", "tutorials", "learning"):
        w.go(k)
        pump(.4)
        page("Academy: " + k)
    w.go("tutorials")
    w.open_tutorial(ts[0]["id"])
    pump(.5)
    page("Academy: ficha")
    w.side.hide()
    for f in w.findChildren(QLineEdit):
        if f.isVisible():
            f.setText("zzzz nada así")
    pump(.5)
    page("Academy: sin resultados")
    st = w.store
    rec = next(iter(st.recipes()), None)
    for make in (lambda: TutorialEditor(st, ts[0], w), lambda: RecipeEditor(st, rec, w), lambda: AnalyzeDialog(w)):
        try:
            d = make()
            d.show()
            pump(.5)
        except Exception:
            traceback.print_exc()
    w.hide()
    try:
        sh.run_recipe(rec["id"])
        pump(.6)
    except Exception:
        traceback.print_exc()


def more_extra(sh, shots, shot, tmp: str) -> None:
    """Lo común que la vuelta de siempre no abre: Inicio en lista y en diario, Colaboración y Referencias desplegadas."""
    import shell_welcome as WL
    import shell_welcome_host as WH
    for k in WL.STYLES if isinstance(WL.STYLES, dict) else [s[0] if isinstance(s, tuple) else s for s in WL.STYLES]:
        sh.s.setValue(WL.STYLE_KEY, k)
        WH.show(sh)
        pump(.6)
        shot("Inicio: " + str(k))
    sh.switch("graphics", quiet=True)
    pump(.6)
    v = sh.view("graphics")
    if hasattr(v, "refs_fold"):
        import graphics_engine as G
        v.load_design(G.new_design(1080, 1350, name="Prueba"))
        v.open_editor()
        v.refs_fold.set_open(True) if hasattr(v.refs_fold, "set_open") else v.refs_fold.open()
        pump(.6)
        shot("Referencias abiertas")
    host = getattr(sh, "history_host", None)
    if host is not None:
        host.show_collab(True)
        pump(.8)
        shot("Colaboración abierta")


def quiet(shots: Shots) -> None:
    def run(self, *_a):
        self.setProperty("shot", True)
        self.show()
        shots.take(self)
        self.hide()
        return 0
    QDialog.exec = run
    QMessageBox.exec = run
    for n in ("question", "warning", "information", "critical", "about"):
        setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (shots.rows.append({"kind": "mensaje", "class": "QMessageBox", "title": str(a[2] if len(a) > 2 else "")[:90], "from": shots.now}),
                                                                 QMessageBox.Cancel)[1]))
    for n in ("getOpenFileName", "getSaveFileName"):
        setattr(QFileDialog, n, staticmethod(lambda *a, **k: ("", "")))
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    for n, v in (("getText", ("", False)), ("getItem", ("", False)), ("getInt", (0, False)), ("getDouble", (0.0, False)), ("getMultiLineText", ("", False))):
        setattr(QInputDialog, n, staticmethod(lambda *a, v=v, **k: v))
    QDesktopServices.openUrl = staticmethod(lambda *a: False)
    os.startfile = lambda *a, **k: None
    import webbrowser
    webbrowser.open = lambda *a, **k: False


def events_extra(m, shots: Shots, folder: str) -> None:
    """Lo que en Events solo se abre con una sesión analizada o a mitad de un trabajo."""
    import app as A
    import people_ui as PU
    import progress_panel as PP
    import share_core as SC
    import share_ui as SU

    def do(name, fn):
        shots.now = name
        try:
            fn()
        except Exception:
            traceback.print_exc()
        pump(.1)

    m.worker = None
    for ph in m.photos:
        ph.thumb = ph.thumb or open(ph.path, "rb").read()
    do("revisar", m.open_review)
    do("¿cómo quieres editar?", lambda: m.open_setup(True))
    do("abrir carpeta", lambda: A.ModeDialog(m, folder, None, None).exec())
    pk = A.ModeDialog(m, folder, None, None)
    for name in ("manage_profiles", "manage_rules", "manage_memory"):
        do(name, getattr(pk.picker, name))
    pid = m.people_bar.people.groups()[0]
    do("caras de una persona", lambda: PU.FacesDialog(m.people_bar, pid).exec())
    do("exportar unas personas", lambda: PU.ExportPeopleDialog(m.people_bar, [pid]).exec())
    do("compartir la entrega", lambda: SU.ShareDialog(m, SC.DELIVERY, "Torneo", len(m.photos), SU.events_images(m), A.CFG_DIR).exec())
    do("compartir una galería", lambda: SU.ShareDialog(m, "gallery", "Torneo", len(m.photos), SU.events_images(m), A.CFG_DIR).exec())
    do("conectar Drive", lambda: A.DriveSetupDialog(m).exec())
    pp = PP.ExportProgress(m, "Exportando la sesión")
    pp.set_plan([("edit", "Revelar y guardar", len(m.photos)), ("zip", "Originales en un ZIP", None), ("drive", "Subir a la nube", None)])
    pp.set_step("edit", "active", "")
    pp.set_progress(7, len(m.photos), "7 de 24 · quedan ~3 min")
    for ph in m.photos[:8]:
        pp.on_item("edit", "start", ph.path)
    for ph in m.photos[:6]:
        pp.on_item("edit", "done", ph.path)
    pp.setProperty("shot", True)
    pp.show()
    do("progreso", lambda: shots.take(pp))


def studio_extra(v, shots: Shots) -> None:
    """Lo de Studio que pide una elección o una sesión de Events, y los avisos y preguntas que abre."""
    from types import SimpleNamespace as NS

    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QColorDialog, QProgressDialog

    import studio_layout as STL
    import studio_merge as STM
    long = "Entrega de premios y foto de familia del torneo de primavera_00123"

    def do(name, w):
        shots.now = name
        if w is not None:
            w.exec()
        pump(.1)

    do("propagar", STL.PropagateDialog(v, long, [NS(path=f"C:/x/{i}.jpg", keep=i % 3 != 0) for i in range(24)], "C:/x/4.jpg"))
    for k in ("hdr", "pano"):
        shots.now = k
        STM.ask_options(v, k, 5)
    ask = QMessageBox(QMessageBox.Question, "Borrar preset", f"¿Borrar el preset «{long}»?\nLas fotos a las que ya lo aplicaste no cambian.",
                      QMessageBox.Yes | QMessageBox.No, v)
    do("pregunta", ask)
    do("aviso", QMessageBox(QMessageBox.Warning, "Prueba de color", "Ese archivo no es un perfil de salida que se pueda usar.", QMessageBox.Ok, v))
    name = QInputDialog(v)
    name.setWindowTitle("Guardar preset")
    name.setLabelText("Nombre del preset:")
    name.setTextValue(long)
    do("un nombre", name)
    pd = QProgressDialog("Descargando los modelos de IA…", "Cancelar", 0, 1000, v)
    pd.setWindowTitle("Mejorar con IA")
    pd.setValue(420)
    do("progreso corto", pd)
    cd = QColorDialog(QColor("#3B82C4"), v)
    cd.setOption(QColorDialog.DontUseNativeDialog)
    do("un color", cd)


def flow_extra(v, shots: Shots, folder: str) -> None:
    """Las ventanas de Flow que piden un documento, un texto o una foto elegida."""
    import flow as F
    import flow_albums_ui as FAU
    import flow_extras as FX
    import flow_panels_ui as FPU
    import flow_story_ui as FSU

    def do(name, fn):
        shots.now = name
        try:
            fn()
        except Exception:
            traceback.print_exc()
        pump(.1)

    v.no_doc("Exportar")
    do("exportar", v.export_dialog)
    do("entrega para web", lambda: v.delivery_dialog([0]))
    do("revisión para imprenta", v.preflight_dialog if hasattr(v, "preflight_dialog") else lambda: None)
    do("fabricantes", lambda: F.ProfilesDialog(v).exec())
    do("estilos de texto", lambda: F.TextStylesDialog(v).exec())
    do("combinar datos", lambda: F.MergeDialog(v).exec())
    story = {"id": "s1", "name": "Crónica del torneo de primavera", "text": "El equipo ganó en el último minuto. " * 12, "frames": []}
    do("artículo", lambda: F.StoryEditor(v, story).exec())
    do("carpeta inteligente", v.new_smart)
    do("álbum", lambda: FAU.AlbumDialog(None, parent=v).exec())
    do("tabla", lambda: FX.table_dialog(v))
    do("índice", lambda: FX.toc_dialog(v) if hasattr(FX, "toc_dialog") else None)
    do("paños", lambda: FPU.ask(v, {"name": "Genérico"}))
    do("otras medidas", lambda: FPU._choose_sizes(v))
    do("maquetar con fotos", lambda: FSU.StoryDialog(v, [{"path": os.path.join(folder, f"{i}.jpg"), "kind": "photo", "name": f"{i}"} for i in range(12)]).exec())
    do("informe de la revisión", lambda: FSU.ReviewPdfDialog(v, {"name": "Galería", "items": [], "id": "x"}).exec())


def vector_extra(v, shots: Shots) -> None:
    """Las opciones que piden algo elegido en el dibujo."""
    import vector_model as VM
    import vector_offset_ui as VOU
    import vector_technical_dxf_ui as VTD
    import vector_textpath_ui as VTU

    def do(name, fn):
        shots.now = name
        try:
            fn()
        except Exception:
            traceback.print_exc()
        pump(.1)

    v.set_selection([]) if hasattr(v, "set_selection") else None
    do("unidades de un DXF", lambda: VTD.UnitsDialog(v, "pieza_con_un_nombre_muy_largo_v12.dxf", {}).exec())
    do("desplazar trazado", lambda: VOU.OffsetDialog(v).exec())
    del VM, VTU


def fashion_extra(v, shots: Shots) -> None:
    import fashion_dtf_ui as FDU
    import fashion_kit_ui as FKU

    def do(name, fn):
        shots.now = name
        try:
            fn()
        except Exception:
            traceback.print_exc()
        pump(.1)

    do("nombre y número", lambda: FKU.JerseyDialog(v).exec())
    g = v.garment() if callable(getattr(v, "garment", None)) else None
    if g:
        do("enviar a DTF", lambda: FDU.SendDialog(v.cfg_dir, v.doc, g, v.defn(), v).exec())


def library_extra(sh, shots: Shots, tmp: str) -> None:
    """Library con algo dentro: un cliente con su campaña, fotos dibujadas y un archivo elegido."""
    import library_ui as LU
    from tools.captura_antes import draw
    v = sh.library_screen
    v.sync_refresh = True
    draw(os.path.join(tmp, "Boda en la ermita"))
    v.cat.index_folder(os.path.join(tmp, "Boda en la ermita"))
    who = v.cat.create_entity("client", "Marta y Hugo, la boda de primavera en la ermita", "Segunda sesión en junio")["ref"]
    v.cat.create_entity("company", "Pan de la Plaza", "")
    camp = v.cat.create_entity("campaign", "Boda de primavera", "")["ref"]
    for aid in [a["id"] for a in v.cat.find()][:6]:
        v.cat.relate("asset:" + aid, "belongs_to", camp)
    v.cat.relate(who, "owns", camp)
    v.reload_workspaces()
    pump(1)

    def shot(name, fn):
        shots.now = name
        try:
            fn()
        except Exception:
            traceback.print_exc()
        pump(.8)
        shots.take(sh, "pantalla")

    shot("una entidad", lambda: v.show_entity(who))
    for p in ("explore", "pending", "models"):
        shot(p, lambda p=p: v.go(p))
    v.go("explore")
    shot("un archivo elegido", lambda: v.results.setCurrentRow(1))
    for name, make in (("elegir entidad", lambda: LU.EntityPicker(v.cat, parent=v)), ("relacionar", lambda: LU.RelateDialog(v.cat, who, v)),
                       ("miembro", lambda: LU.MemberDialog(v.hub, who, v))):
        shots.now = name
        try:
            make().exec()
        except Exception:
            traceback.print_exc()


LONG = "La boda de primavera de Marta y Hugo en la ermita de San Bartolomé"


def space_new(v, shots: Shots, tmp: str) -> None:
    """Un espacio con algo abierto: su propio «Nuevo…», contestando a lo que pregunte con un nombre largo."""
    old_exec, asks = QDialog.exec, {n: getattr(QInputDialog, n) for n in ("getText", "getItem")}

    def fill(self, *_a):
        for e in self.findChildren(QLineEdit):
            if not e.text() and e.objectName() != "qt_spinbox_lineedit":
                e.setText(tmp if e is getattr(self, "folder", None) else LONG)
        old_exec(self)
        return QDialog.Accepted
    QDialog.exec = fill
    QInputDialog.getText = staticmethod(lambda *a, **k: (LONG, True))
    QInputDialog.getItem = staticmethod(lambda p, t, q, items, current=0, *a, **k: (items[current], True))
    try:
        for name in ("new_brand", "new_project", "new_job", "new_club", "new_event", "new_property", "start"):
            fn = getattr(v, name, None)
            if callable(fn):
                shots.now = name
                fn()
                pump(.5)
                if hasattr(v, "new_product"):
                    v.new_product()
                break
    except Exception:
        traceback.print_exc()
    QDialog.exec = old_exec
    for n, f in asks.items():
        setattr(QInputDialog, n, staticmethod(f))


def main(dest: str, what: str, size=(1366, 768)) -> None:
    import app as A
    import entitlements as EN
    import settings_link as SL
    SL.notices = lambda *a, **k: []
    os.makedirs(dest, exist_ok=True)
    tmp = tempfile.mkdtemp()
    A.CFG_DIR = os.path.join(tmp, "cfg")
    A.Main.load_models = lambda self: None
    A.Main.check_update = lambda self, manual: None
    app = A.make_app()
    A.Shell.remember_start = False
    shots = Shots(dest, what, size)
    quiet(shots)
    faulthandler.dump_traceback_later(LIMIT + 15, exit=True)       # una ventana de otra parte que se quede esperando: dice dónde
    sh = A.Shell()
    sh._ent = EN.Entitlements(None)
    sh.apply_rights()
    sh.resize(*size)
    sh.show()
    sh.frame_c.set_on(True)
    if os.environ.get("CAPTURA_MODO", "mouse") != "mouse":
        sh.menus.input.set_mode(os.environ["CAPTURA_MODO"], emit=True)
    app.installEventFilter(shots)
    pump(.4)
    end = time.time() + LIMIT
    from tools.captura_antes import draw
    from actions import bind as AB
    from actions import registry as R
    env = "shell" if what in ("shell", "library") else what

    def shot(name):
        shots.now = name
        shots.take(sh, "pantalla")

    if what == "events":
        import tests.pick_session as PS
        sh.switch("events", quiet=True)
        PS.open_in(sh.events, os.path.join(tmp, "Torneo"), 24)
        sh.events.grid.setCurrentRow(1)
        events_extra(sh.events, shots, os.path.join(tmp, "Torneo"))
    elif what in ("studio", "edits"):
        draw(os.path.join(tmp, "Paseo"))
        sh.switch(what, quiet=True)
        v = sh.view(what)
        v.open_folder(os.path.join(tmp, "Paseo"))
        t = time.time() + 12
        while v.canvas.pm is None and time.time() < t:
            pump(.1)
            if what == "edits" and v.cur is None:
                v.film.setCurrentRow(0)
    elif what == "library":
        import shell_wiring as SW
        SW.show_library(sh)
        pump(1.5)
        shot("Library")
        library_extra(sh, shots, tmp)
    elif what == "academy":
        academy_extra(sh, shots)
    elif what == "mas":
        more_extra(sh, shots, shot, tmp)
    elif what != "shell":
        sh.switch(what, quiet=True)
        pump(.6)
        v = sh.view(what) if not what.startswith("ws:") else sh.stack.currentWidget()
        shot("al entrar")
        if what == "graphics":
            import graphics_engine as G
            d = G.new_design(1080, 1350, name="Prueba")
            G.apply_template(d, "Post de evento")
            v.load_design(d)
            v.open_editor()
        elif what == "flow":
            import flow_model as FM
            v.load_doc(FM.new_document("Prueba", FM.PRESETS[0][1], FM.PRESETS[0][0]), "")
        if what.startswith("ws:"):
            space_new(v, shots, tmp)
        frame = getattr(v, "frame", None)
        for key in list(getattr(frame, "_index", {})):
            try:
                frame.go(key)
                pump(.2)
                shot("página " + str(key))
            except Exception:
                traceback.print_exc()
    if what == "studio":
        studio_extra(v, shots)
    elif what == "flow":
        flow_extra(v, shots, tmp)
    elif what in ("vector", "fashion"):
        globals()[what + "_extra"](v, shots)
    pump(.6)
    R.load_builtin()
    left = []
    acts = [a for a in R.actions(env) if a.id in AB._HANDLERS and a.effect != "destructive" and not a.external and a.cost == "local" and not any(s in a.id for s in SKIP)]
    if what == "library":
        acts = [a for a in acts if a.id.startswith("library.")]
    elif what == "shell":
        acts = [a for a in acts if not a.id.startswith(("library.", "shell.open_in", "shell.send"))]
    for a in acts:
        if time.time() > end:
            left.append(a.id)
            continue
        shots.now = a.id
        n = len(shots.rows)
        try:
            AB.run(a.id)
        except Exception as e:
            traceback.print_exc()
            shots.rows.append({"kind": "error", "class": type(e).__name__, "title": str(e)[:120], "from": a.id})
        pump(.05)
        if what == "shell" and len(shots.rows) == n and a.kind in ("navigate", "panel", "command") and a.effect in ("view", "none"):
            shots.take(sh, "pantalla")
    json.dump({"rows": shots.rows, "left": left, "tried": len(acts)}, open(os.path.join(dest, what.replace(":", "_") + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(what, "vistos", len(shots.rows), "de", len(acts), "acciones; sin tiempo", len(left))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    s = next((x for x in sys.argv[3:] if x[0].isdigit()), "1366x768")
    os.environ["CAPTURA_MODO"] = next((x for x in sys.argv[3:] if x in ("touch", "pen")), "mouse")
    main(sys.argv[1], sys.argv[2], tuple(int(n) for n in s.split("x")))

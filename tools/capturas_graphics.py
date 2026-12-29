"""Todas las pantallas de GRAPHICS para verlas de una vez, de noche y de día, con la ventana entera y contenido inventado.

    python tools/capturas_graphics.py <carpeta> graphics [1920x1080] [noche|dia] [solo=13,35]

Deja `NN_pantalla_<aspecto>.png` (a 1366, solo las principales, con `_1366`) y apunta cada una en `indice.csv`. El diseño sale del catálogo de
plantillas, con sus figuras dibujadas; los datos van a una carpeta de usar y tirar y nada sale a internet."""
import csv
import faulthandler
import os
import sys
import tempfile
import time
import traceback

THEME = "dia" if "dia" in sys.argv else "noche"
os.environ["PHOOTFLOW_TEMA"] = THEME
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_graphics as RG  # noqa: E402
from tools.recorrido_botones import SIZE, H, W, pump  # noqa: E402
import theme as T  # noqa: E402
from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox, QPushButton  # noqa: E402

SMALL = W < 1900
ONLY = {int(n) for a in sys.argv if a.startswith("solo=") for n in a[5:].split(",")}      # solo=13,35: solo esas (el recorrido es el mismo)
TEMPLATE = "retrato-sesion-arco"


class Shots:
    def __init__(self, dest: str):
        self.dest, self.n, self.rows, self.want = dest, 0, [], None
        self.over = []

    def save(self, name: str, what: str, main: bool = False) -> None:
        self.n += 1
        if SMALL and not main or ONLY and self.n not in ONLY:
            return
        pump(.35)
        pm = self.sh.grab()
        if self.over:
            p = QPainter(pm)
            for w, at in self.over:
                if not isinstance(w, QMenu):
                    p.fillRect(pm.rect(), QColor(0, 0, 0, 70))
                p.drawPixmap(at, w.grab())
                if not isinstance(w, QMenu):                        # la barra de título la pone Windows: aquí se dibuja para que se lea
                    p.fillRect(QRect(at.x(), at.y() - 30, w.rect().width(), 30), QColor(T.SURFACE_3))
                    p.setPen(QColor(T.TEXT))
                    p.drawText(QRect(at.x() + 12, at.y() - 30, w.rect().width() - 60, 30), Qt.AlignVCenter, w.windowTitle())
                    p.drawText(QRect(at.x(), at.y() - 30, w.rect().width() - 14, 30), Qt.AlignVCenter | Qt.AlignRight, "✕")
                p.setPen(QPen(QColor(128, 128, 140, 120)))
                p.drawRect(QRect(at, w.rect().size()))
            p.end()
        f = f"{self.n:02d}_{name}_{THEME}{'_1366' if SMALL else ''}.png"
        pm.save(os.path.join(self.dest, f))
        self.rows.append([f, "Graphic Design", "Graphics", name.replace("_", " "), THEME, SIZE, what, "cerrada"])
        print(f, flush=True)

    # ------------------------------------------------ lo que se abre encima
    def install(self) -> None:
        me = self

        def dlg(d, *_a):
            if d.width() > W or d.height() > H:
                print("  NO CABE", d.windowTitle(), d.width(), d.height())
            d.show()
            pump(me.wait)
            me.over = [(d, QPoint((W - d.width()) // 2, max(30, (H - d.height() + 30) // 2)))]
            if me.want:
                (me.inside or (lambda _d: None))(d)
                me.save(*me.want)
            me.over, me.want = [], None
            d.reject()
            d.hide()
            return 0

        def menu(m, at=None, *_a):
            m.aboutToShow.emit()
            m.ensurePolished()
            m.adjustSize()
            q = me.sh.mapFromGlobal(at) if isinstance(at, QPoint) else QPoint(W // 2, H // 2)
            q = QPoint(max(8, min(q.x(), W - m.width() - 8)), max(8, min(q.y(), H - m.height() - 8)))
            me.over = [(m, q)]
            if me.want:
                me.save(*me.want)
            me.over, me.want = [], None
        QDialog.exec, QMessageBox.exec, QMenu.exec, QMenu.popup = dlg, dlg, menu, menu
        for n in ("information", "warning", "question", "critical"):
            def say(parent, title, text, *_a, n=n, **_k):
                b = QMessageBox(QMessageBox.Warning if n in ("warning", "critical") else QMessageBox.Information, title, text, QMessageBox.Ok, me.sh)
                dlg(b)
                return QMessageBox.Cancel
            setattr(QMessageBox, n, staticmethod(say))

    wait, inside = .6, None

    def dialog(self, name: str, what: str, aid: str, main: bool = False, wait: float = .6, inside=None, sel=None) -> None:
        from actions import bind as AB
        self.want, self.wait, self.inside = (name, what, main), wait, inside
        if sel is not None:
            self.pick(sel)
        try:
            AB.run(aid)
        except Exception:
            traceback.print_exc()
        pump(.1)
        if self.want is not None:
            print("  NO SE ABRIÓ", name)
            self.want = None
            self.n += 1
        if self.sh.stack.currentWidget() is not self.v:
            self.sh.switch("graphics", quiet=True)

    def pick(self, kind: str) -> None:
        els = self.v.d["elements"]
        ids = {"": [], "foto": [e["id"] for e in els if e["type"] == "image"][:1], "varios": [e["id"] for e in els if e["type"] == "text"][:3],
               "texto": [max((e for e in els if e["type"] == "text"), key=lambda e: e.get("size", 0))["id"]]}[kind]
        self.v.rebuild(select=ids)
        pump(.15)

    def panel(self, key: str, name: str, what: str, sel: str = "", part: str = "", main: bool = False, wait: float = .3) -> None:
        if part:
            self.v.mc.choose(part)
        self.pick(sel)
        self.v.mc.open(key)
        pump(wait)
        self.save(name, what, main)

    # ------------------------------------------------ el recorrido
    def run(self) -> None:
        import app as A
        import entitlements as EN
        import graphics_engine as G
        import graphics_fonts
        import graphics_mytemplates as GT
        import settings_link as SL
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = cfg = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        A.make_app()
        graphics_fonts.load()
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh.apply_rights()
        sh.resize(W, H)
        sh.show()
        sh.frame_c.set_on(True)
        sh.frame_c.set_environment("PF-CRV")
        sh.switch("graphics", quiet=True)
        pump(1)
        v = self.v = sh.made("graphics")
        ddir = v.ddir
        made = []
        for tid, name in ((TEMPLATE, "Sesiones de otoño"), ("celebracion-bodas-oro", "Bodas de oro"), ("deporte-partido-derbi", "Partido del sábado"), ("comida-paella-encargo", "Paella por encargo")):
            t = next(x for x in GT.catalog() if x["id"] == tid)
            ex = t.get("examples") or {}
            d = GT.fill(t, {"photo": ex.get("photo")} | {"photos": dict(ex.get("photos") or {})})
            if tid != "celebracion-bodas-oro":
                d["versions"] = []
            GT.own_examples(d, ddir)
            d["id"], d["name"] = G.new_id(), name
            G.save(d, ddir)
            made.append(d)
        self.made = made
        v.load_design(made[1])
        v.save_now()
        pump(.8)
        v.load_design(made[0])
        v.save_now()
        pump(.8)
        mc, fc = v.mc, sh.frame_c
        v.open_home()
        pump(4)                                                   # las miniaturas se dibujan de una en una
        self.save("inicio", "Empezar un diseño, seguir con uno o buscar una plantilla", True)
        self.dialog("crear_diseno", "Elegir para qué es el diseño y su medida", "graphics.file.new", True)
        v.open_editor()
        mc.close()
        self.pick("")
        self.save("principal", "El diseño abierto, con las tareas abajo", True)
        self.panel("templates", "plantillas", "Partir de un diseño hecho", main=True, part="design", wait=1.5)
        self.panel("elements", "elementos_sin_conexion", "Gráficos, pegatinas y fotos de internet; aquí, sin conexión", wait=3)
        self.panel("text", "texto", "Añadir títulos, textos y parejas de letras", wait=.8)
        self.panel("photos", "fotos", "Las fotos de la carpeta abierta y las subidas")
        self.panel("draw", "dibujar", "Pluma, formas y combinar formas")
        v.set_tool("select")
        self.panel("brand", "marca_vacia", "Poner los colores, las letras y el logotipo de una marca; aquí, sin marca", part="style")
        self.panel("styles", "estilos", "Probar otras combinaciones de color y letra", wait=2)
        self.panel("bg", "fondo", "Cambiar el color de la página")
        self.panel("fx", "efectos_foto", "Efectos para la foto elegida", "foto")
        self.panel("fx", "efectos_texto", "Efectos para el texto elegido", "texto", main=True)
        self.panel("size", "medida", "Cambiar la medida o hacer una copia con otra", part="adapt")
        self.panel("versions", "versiones", "El mismo diseño en otras medidas; aquí, todavía ninguna")
        self.panel("series", "serie", "Un cartel por equipo, todos con el mismo estilo; aquí, sin serie")
        self.panel("anim", "animar", "Cómo entra lo elegido y cuánto dura la página", "texto")
        self.panel("pages", "paginas", "Añadir, ordenar y anotar las páginas", part="design")
        self.panel("layers", "capas_y_propiedades", "Todo lo que hay en la página y los valores de lo elegido", "texto", main=True)
        self.panel("layers", "foto_elegida", "Recortar, voltear, quitar el fondo y ajustar una foto", "foto")
        self.panel("layers", "varios_elegidos", "Alinear, agrupar y combinar varios a la vez", "varios")
        mc.b_wide.click()
        self.save("barra_entera", "Todo lo que se puede hacer con lo elegido")
        self.panel("refs", "referencias_vacio", "Imágenes de apoyo para mirar mientras diseñas; aquí, sin ninguna")
        self.panel("mine", "mis_disenos", "Abrir, duplicar o borrar un diseño tuyo", wait=.8)
        mc.close()
        self.pick("")
        for name, what, b in (("menu_principal", "Archivo, Edición, Ver y lo demás", "p"), ("menu_del_diseno", "Lo que tienes abierto y tus últimos trabajos", "name"),
                              ("vista", "Zoom, una o varias pantallas y el imán", "view")):
            self.pop(name, what, b)
        self.want = ("mas", "Lo que no está en la barra", False)
        mc.more_menu(mc.bt["more"])
        A_ = "graphics.file."
        O_ = "graphics.object."
        self.dialog("mis_plantillas", "Las plantillas del catálogo, por oficio y uso, y las tuyas", A_ + "my_templates", True, 2.5)
        import graphics_mytemplates_ui as GTU
        self.want, self.wait = ("usar_plantilla", "Poner tus textos y tus fotos en una plantilla", False), 1.2
        GTU.UseDialog(v, next(x for x in GT.catalog() if x["id"] == TEMPLATE)).exec()
        self.dialog("guardar_como_plantilla", "Qué se podrá cambiar y qué queda bloqueado", A_ + "save_template", wait=1)
        self.dialog("otra_version", "Ver cómo quedaría en otras medidas antes de crearlas", A_ + "version_new", True, 2)
        self.dialog("un_cartel_por_equipo_vacio", "Preparar los carteles de todos los equipos; aquí, sin equipos", A_ + "team_series")
        for part in (self.series, self.packs, self.brand, self.flat):
            try:
                part(cfg)
            except Exception:
                traceback.print_exc()
        self.dialog("exportar", "Elegir el formato y guardar el diseño", A_ + "export", True, 1)
        self.dialog("paginas_en_cuadricula", "Ordenar las páginas arrastrándolas", "graphics.view.page_grid")
        self.dialog("quitar_fondo", "Dejar la foto sin fondo", O_ + "remove_bg", wait=2.5, sel="foto")
        self.dialog("convertir_en_vector", "Pasar una imagen a trazados editables", O_ + "vectorize", True, wait=5, sel="foto")
        self.dialog("ampliar_con_ia", "Hacer más grande una foto pequeña", O_ + "upscale", wait=1, sel="foto")
        self.dialog("texturas_y_efectos", "Crear una textura, partículas o un efecto", O_ + "generator", wait=1.2)
        self.dialog("reticula_y_guias", "Columnas, márgenes y guías de la página", "graphics.view.grid")
        self.dialog("atajos", "Buscar una tecla", "graphics.help.shortcuts")
        self.dialog("aviso_nada_que_hacer", "Dice por qué no se puede y cómo seguir", A_ + "version_main")
        bad = os.path.join(tempfile.mkdtemp(), "cartel roto.jpg")
        with open(bad, "wb") as f:
            f.write(b"no es una imagen")
        for part in (self.menus, self.session, self.changed, self.lost_font):
            try:
                part(cfg)
            except Exception:
                traceback.print_exc()
        self.want, self.wait = ("error_imagen_danada", "Una imagen que no se puede abrir", False), .3
        self.error(bad)
        self.index()

    def window(self, w, name: str, what: str, main: bool = False) -> None:
        pump(1.5)
        if w.width() > W or w.height() > H - 30:
            print("  NO CABE", name, w.width(), w.height())
            w.resize(min(w.width(), W), min(w.height(), H - 30))
            pump(.3)
        self.over = [(w, QPoint((W - w.width()) // 2, max(30, (H - w.height() + 30) // 2)))]
        self.save(name, what, main)
        self.over = []
        w.hide()

    def menus(self, cfg: str) -> None:
        v = self.v
        v.load_design(self.made[0])
        v.open_editor()
        v.mc.close()
        pump(.6)
        self.pick("texto")
        self.want = ("menu_de_un_elemento", "El botón derecho sobre un texto, una foto o una forma", False)
        v.element_menu(v.selected()[0]).exec(self.sh.mapToGlobal(QPoint(W // 2, H // 2 - 100)))
        self.pick("")
        self.want = ("menu_de_la_pagina", "El botón derecho sobre la página vacía", False)
        v._page_menu().exec(self.sh.mapToGlobal(QPoint(W // 2, H // 2 - 100)))
        self.pick("texto")
        self.want, self.wait = ("vista_previa_de_la_animacion", "Ver cómo se mueve antes de exportar el vídeo", False), 2
        v.preview_animation()

    def session(self, cfg: str) -> None:
        """Una sesión de juguete: las figuras de ejemplo del catálogo, con el análisis que habría dejado EVENTS."""
        import json
        import shutil
        import graphics_magic_ui as GMU
        src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "graphics", "plantillas", "ejemplos")
        root = os.path.join(cfg, "Retratos de otoño")
        os.makedirs(os.path.join(root, "Editadas", ".phootflow"))
        rows = {}
        for i, n in enumerate(sorted(x for x in os.listdir(src) if x.startswith(("retrato", "fotomaton")) and x.endswith(".jpg"))):
            f = f"Retrato {i + 1:02d}.jpg"
            shutil.copyfile(os.path.join(src, n), os.path.join(root, f))
            rows[f] = {"sig": "x", "data": {"keep": True, "sharp": 100. - i, "faces": 1, "eyes_open": 1.0, "dhash": (i + 1) * 0x0F0F0F0F1357, "crops": {}, "best": "Original"}}
        with open(os.path.join(root, "Editadas", ".phootflow", "analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        self.want, self.wait = ("disenar_con_las_fotos_de_la_sesion", "Un carrusel, un álbum o plantillas ya rellenas con tus mejores fotos", True), 6
        GMU.SessionDialog(self.v, root).exec()

    def changed(self, cfg: str) -> None:
        """Lo que se pregunta al cambiar el diseño que tiene versiones, y al volver a guardar una plantilla."""
        import graphics_engine as G
        import graphics_mytemplates as GT
        import graphics_mytemplates_ui as GTU
        import graphics_versions as GV
        import graphics_versions_ui as GVU
        v = self.v
        v.load_design(self.made[1])                                 # el que tiene versiones
        v.open_editor()
        el = G.text_el(v.d, "Aparcamiento gratuito", "body", color="#D9B45F")
        v._add(el)
        late = GV.behind(v.d)
        if late:
            self.want, self.wait = ("version_atrasada", "Una versión se ha quedado atrás: qué falta y cómo ponerla al día", False), 2
            GVU.BehindDialog(v, late[0]["id"]).exec()
        v.undo()
        v.load_design(self.made[0])
        t = GT.to_mine(cfg, TEMPLATE)
        ex = t.get("examples") or {}
        for name in ("Sesión de invierno", "Sesión de primavera", "Bono regalo"):
            d = GT.fill(t, {"photo": ex.get("photo")})
            GT.own_examples(d, v.ddir)
            d["id"], d["name"] = G.new_id(), name
            GT.note_made(t, d, G.save(d, v.ddir))
        GT.save(cfg, t)
        big = max((e for e in v.d["elements"] if e["type"] == "text"), key=lambda e: e.get("size", 0))
        big["color"] = "#A63C2C"
        v.d["editing_template"] = t["id"]
        self.want, self.wait = ("has_cambiado_la_plantilla", "Qué hacer con los diseños hechos con la plantilla anterior", False), 1.5
        GTU.ReviseDialog(v, t).exec()
        v.d.pop("editing_template", None)

    def lost_font(self, cfg: str) -> None:
        import copy
        d = copy.deepcopy(self.made[1])
        for pg in d.get("pages") or [d]:
            for e in pg["elements"]:
                if e["type"] == "text":
                    e["font"] = "Letra Lejana Serif"
        self.v.load_design(d)
        self.v.open_editor()
        self.v.mc.close()
        pump(1)
        self.save("falta_una_letra", "El diseño pide una letra que no está: se usa una parecida y se dice")

    def packs(self, cfg: str) -> None:
        from packs import view as PV
        w = self.v.open_packs()
        self.window(w, "packs_elegir", "Elegir el estilo de los diseños de una jornada y de dónde salen los datos")
        w = PV.open_window(cfg, self.v, style="grada")
        for k, x in PV._sample_data().items():
            if k in ("club", "rival", "date", "time", "place", "competition_line", "score"):
                w.set_manual(k, x)
        w.set_manual("scorers_us", "Vega 12', Vega 58', Soler 77'")
        w.set_manual("lineup", "1 Nora, 2 Bruno, 3 Aitana, 4 Leo, 5 Gael, 6 Irene, 7 Soler, 8 Marco, 9 Lucía, 10 Vega, 11 Hugo")
        pics = [e["path"] for d in self.made for e in d["elements"] if e["type"] == "image" and e.get("path")]
        for k, p in zip(("previa", "resultado", "mvp", "resumen"), pics * 4):
            PV.PE.set_photos(w.pack, k, [p])
        w.set_manual("mvp", "10 Vega")
        w.pack["folder"] = os.path.join("D:" + os.sep, "Trabajos", "Ribera", "Jornada 24")
        pics = sorted(set(pics), key=pics.index)
        w.rows = [{"path": p, "name": os.path.basename(p), "ok": True, "why": "", "names": []} for p in pics]
        for i, (key, name, what) in enumerate((("data", "datos", "Escribir los datos una vez"), ("photos", "fotos", "Elegir la foto de cada pieza"),
                                               ("pieces", "piezas", "Ver las cinco piezas en las tres medidas"), ("export", "exportar", "Elegir qué sale y dónde se guarda"))):
            self.n -= i > 0                                                # los cuatro pasos, con el mismo número
            w.go(key)
            w.show()
            self.window(w, f"packs_preparar_{i + 1}_{name}", what, True)

    def series(self, cfg: str) -> None:
        """La misma serie inventada de las pruebas: cuatro equipos de monigotes."""
        import team_series as TS
        import team_series_ui as TSU
        from tests.test_graphics_series_versions import _series
        s = _series(cfg)
        self.want, self.wait = ("un_cartel_por_equipo", "Los carteles de todos los equipos, con un estilo común", True), 2.5
        d = TSU.SeriesDialog(self.v, cfg, s)
        d.exec()

    def brand(self, cfg: str) -> None:
        from brand_core import kit as BK, model as BM, store as BS
        b = BM.new_brand("Panadería La Ribera")
        b["colors"] = [BM.new_color(h, n) for n, h in (("Corteza", "#B5651D"), ("Harina", "#F6EFE3"), ("Horno", "#3A2418"))]
        b = BS.save(cfg, b)
        BK.set_active(cfg, b["id"])
        self.v.brand_reload() if hasattr(self.v, "brand_reload") else None
        self.panel("brand", "marca", "Poner los colores, las letras y el logotipo de tu marca", part="style", wait=.8)
        from PySide6.QtWidgets import QApplication
        was = set(QApplication.topLevelWidgets())
        self.v.check_brand()
        w = next((x for x in QApplication.topLevelWidgets() if x not in was and isinstance(x, QDialog)), None)
        if w is not None:
            self.window(w, "comprobar_marca", "Lo que no sigue la marca, con su arreglo")

    def flat(self, cfg: str) -> None:
        import cv2
        import flat_poster_ui as U
        import flat_reader as R
        from tests.test_flat_poster import poster
        from tests.test_flat_poster_ui import Same
        f = os.path.join(cfg, "Sol de tarde.png")
        cv2.imencode(".png", poster())[1].tofile(f)
        R.use(Same((), (("tarde", "tardo"), ("€", "e"))))
        U._sure = lambda *_a: True
        U.open_flat(self.v, f)
        t = time.time() + 30
        while self.v.flat_page.state == "wait" and time.time() < t:
            pump(.1)
        pump(1.5)
        self.save("cartel_en_diseno", "Repasar los textos leídos en un cartel plano antes de hacerlo editable", True)
        self.v.flat_page.leave()
        pump(.5)
        R.use(None)

    def error(self, path: str) -> None:
        from PySide6.QtWidgets import QFileDialog
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (path, ""))
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([path], ""))
        self.v.open_home()
        self.v.upload_new()
        if self.want is not None:
            print("  NO SALIÓ el error")
            self.want = None

    def pop(self, name: str, what: str, which: str) -> None:
        fc = self.sh.frame_c
        fc.open_pop(which)
        pump(.6)
        self.save(name, what)
        fc.close_pop()

    def index(self) -> None:
        p = os.path.join(self.dest, "indice.csv")
        head = ["archivo", "entorno", "modulo", "pantalla", "aspecto", "tamaño", "qué se hace aquí", "estado"]
        old = []
        if os.path.exists(p):
            with open(p, encoding="utf-8-sig", newline="") as f:
                old = list(csv.reader(f, delimiter=";"))[1:]
        new = {r[0] for r in self.rows}
        rows = sorted([r for r in old if r and r[0] not in new and os.path.exists(os.path.join(self.dest, r[0]))] + self.rows)
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=";").writerows([head, *rows])


def main() -> None:
    dest = os.path.abspath(os.path.join(RG.aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1]))
    os.makedirs(dest, exist_ok=True)
    faulthandler.dump_traceback_later(580, exit=True)
    s, t = Shots(dest), time.time()
    try:
        s.run()
    except BaseException:
        traceback.print_exc()
    print(f"{len(s.rows)} capturas en {time.time() - t:.0f} s")
    sys.stdout.flush()
    RG.aislar._finish()                                   # `os._exit` no pasa por atexit: si no, la carpeta temporal se queda
    os._exit(0)


if __name__ == "__main__":
    main()

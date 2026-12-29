"""Todas las pantallas de FLOW para verlas de una vez, de noche y de día, con la ventana entera y contenido inventado.

    python tools/capturas_flow.py <carpeta> flow [1920x1080] [noche|dia]

Deja `NN_pantalla_<aspecto>.png` (a 1366, solo las principales, con `_1366`) y apunta cada una en `indice.csv`. El documento es un álbum de
4 páginas con paisajes y bodegones dibujados y su portada (el de `recorrido_flow`); los datos van a una carpeta de usar y tirar, Drive es el
simulado de las pruebas y nada sale a internet."""
import faulthandler
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.capturas_graphics as CG  # noqa: E402  (pone el tema antes de importar nada de la ventana)
import tools.recorrido_graphics as RG  # noqa: E402
from tools.recorrido_botones import SIZE, W, H, pump  # noqa: E402
from tools.recorrido_flow import Flow  # noqa: E402

THEME = CG.THEME
ESTADO = "en cierre"                                          # «cerrada» cuando FLOW pase el cierre (cierre/flow.md)


class Shots(CG.Shots):
    design, doc = Flow.design, Flow.doc                            # el álbum inventado, el mismo del recorrido

    def save(self, name: str, what: str, main: bool = False) -> None:
        n = len(self.rows)
        super().save(name, what, main)
        for r in self.rows[n:]:
            r[1], r[2], r[7] = "Photography", "Flow", ESTADO

    def install(self) -> None:
        super().install()
        from PySide6.QtWidgets import QFileDialog, QInputDialog
        for n in ("getItem", "getText", "getMultiLineText"):                 # las preguntas pequeñas se cancelan: aquí no se escribe nada
            setattr(QInputDialog, n, staticmethod(lambda *a, **k: ("", False)))
        QInputDialog.getInt = staticmethod(lambda *a, **k: (0, False))
        QInputDialog.getDouble = staticmethod(lambda *a, **k: (0.0, False))
        for n in ("getOpenFileName", "getSaveFileName"):
            setattr(QFileDialog, n, staticmethod(lambda *a, **k: ("", "")))
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")

    def pick(self, kind: str) -> None:
        Flow.pick(self, {"": "", "foto": "image", "texto": "text", "varios": "many"}.get(kind, kind))

    def dialog(self, name, what, aid, main=False, wait=.6, inside=None, sel=None) -> None:
        super().dialog(name, what, aid, main, wait, inside, sel)
        if self.sh.stack.currentWidget() is not self.v:
            self.sh.switch("flow", quiet=True)
            pump(.3)

    def run(self) -> None:
        import app as A
        import entitlements as EN
        import graphics_fonts
        import settings_link as SL
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        d = tempfile.mkdtemp()
        import tools.fotos_inventadas as FI
        self.phs = [FI.scene(os.path.join(d, f"sierra_{i}.jpg"), i) for i in range(9)]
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
        sh.frame_c.set_environment("PF-PHO")
        sh.switch("flow", quiet=True)
        pump(1)
        v = self.v = sh.made("flow")
        try:
            from tests.test_flow_share import FakeDrive
            v.drive_factory = lambda: FakeDrive()
        except Exception:
            traceback.print_exc()
        Flow.fresh(self)                                           # deja el álbum guardado: sale en «Seguir con»
        v.save_now()
        v.go_home()
        t = time.time() + 30
        while v.home_page._timer.isActive() and time.time() < t:     # las portadas se dibujan de una en una
            pump(.1)
        pump(.5)
        self.save("inicio", "Empezar un álbum, un catálogo o un cartel, o seguir con uno", True)
        self.dialog("desde_plantilla", "Partir de un documento hecho", "flow.file.template", True, 1.2)
        Flow.fresh(self)
        mc = v.mc
        mc.close()
        self.pick("")
        self.save("principal", "El documento abierto, con las tareas abajo", True)
        for key, name, what, sel, main, wait in (
                ("pages", "paginas", "Las páginas del documento, sus maestras y añadir, ordenar o borrar", "", True, .6),
                ("photos", "fotos", "Tu biblioteca y tus colecciones: arrastra las fotos a la página", "", True, 1),
                ("text", "texto", "Títulos, textos, artículos, índice, tablas y notas al pie", "", False, .6),
                ("design", "diseno", "Formas, marca, diagrama, distribuciones, línea temporal y vídeo", "", False, .6),
                ("check", "revisar", "Lo que hay que mirar antes de imprimir, y las letras del documento", "", True, 1),
                ("tech", "tecnicas", "Corte, plegado, taladros, ojales y cubierta", "", False, .6),
                ("sizes", "medidas", "La distancia de lectura y el mismo cartel en otras medidas", "", False, .6),
                ("gallery", "galeria", "Fotos para que el cliente elija; aquí, sin publicar", "", False, .6),
                ("review", "revision", "Las páginas para que el cliente las apruebe o pida cambios; aquí, sin publicar", "", False, .6),
                ("notes", "comentarios_vacio", "Lo que ha dicho el cliente; aquí, todavía nada", "", False, .6),
                ("refs", "referencias_vacio", "Imágenes de apoyo para mirar mientras maquetas; aquí, sin ninguna", "", False, .6)):
            try:
                self.panel(key, name, what, sel, main=main, wait=wait)
            except Exception:
                traceback.print_exc()
        mc.close()
        mc.choose("lay")
        for sel, name, what, main in (("foto", "foto_elegida", "La foto elegida: recortar, ajustar, sustituir", True),
                                      ("texto", "texto_elegido", "El texto elegido: letra, tamaño, color y estilo de párrafo", True),
                                      ("varios", "varios_elegidos", "Alinear, repartir y agrupar varios a la vez", False)):
            self.pick(sel)
            pump(.4)
            self.save(name, what, main)
        self.pick("")
        self.want = ("mas", "Lo que no está en la barra", False)
        mc.more_menu(mc.bt["more"])
        F = "flow.file."
        for name, what, aid, main, wait, sel in (
                ("nuevo_album", "Elegir el laboratorio, la medida y las páginas del álbum", F + "new_album", True, 1, None),
                ("nuevo_de_imprenta", "Cartel, folleto o lona con la medida del taller", F + "new_print", False, 1, None),
                ("presupuesto", "Lo que cuesta por páginas y tirada con tus precios", F + "quote", False, 1, None),
                ("versiones", "Volver a una versión guardada del documento", F + "versions", False, .8, None),
                ("exportar", "PDF de imprenta, imágenes, web o paños de gran formato", F + "export", True, 1, None),
                ("revision_previa", "Lo que hay que arreglar antes de imprimir", F + "preflight", False, 1, None),
                ("margenes_y_columnas", "Márgenes, columnas y medianil", "flow.page.layout", False, .8, None),
                ("estilos_de_texto", "Estilos de párrafo y de carácter del documento", "flow.text.styles", False, .8, None),
                ("tabla", "Una tabla con sus filas y columnas", "flow.add.table", False, .8, None),
                ("maquetar_con_fotos", "Repartir las fotos por capítulos y plantillas", "flow.design.auto_layout", True, 1, None),
                ("linea_temporal", "Las fotos por la hora en que se hicieron", "flow.design.timeline", False, 1, None),
                ("combinar_datos", "Una página por fila de un CSV o una hoja de cálculo", "flow.design.merge", False, .8, None),
                ("tipografias", "Las letras que usa el documento y las que faltan", "flow.design.fonts", False, .8, None),
                ("convertir_en_vector", "Pasar la foto elegida a trazados editables", "flow.add.vectorize", False, 4, "foto")):
            try:
                self.dialog(name, what, aid, main, wait, sel=sel)
            except Exception:
                traceback.print_exc()
        self.want, self.wait = ("taller", "Medidas, sangrado, papel y precios de quien lo imprime", True), 1
        mc.press("maker")
        if self.want is not None:
            print("  NO SE ABRIÓ taller")
            self.want = None
        self.index()


def main() -> None:
    dest = os.path.abspath(os.path.join(RG.aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1]))
    os.makedirs(dest, exist_ok=True)
    faulthandler.dump_traceback_later(600, exit=True)
    s, t = Shots(dest), time.time()
    try:
        s.run()
    except BaseException:
        traceback.print_exc()
    print(f"{len(s.rows)} capturas en {time.time() - t:.0f} s")
    sys.stdout.flush()
    import aislar
    aislar._finish()                                   # sin esto queda la carpeta con los enlaces a los modelos
    os._exit(0)


if __name__ == "__main__":
    main()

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
        horas = ["10:05", "10:12", "10:31", "13:40", "13:52", "14:10", "19:05", "19:22", "19:48"]   # tres momentos del día
        self.phs = [FI.scene(os.path.join(d, f"sierra_{i}.jpg"), i, f"2026:07:18 {h}:00") for i, h in enumerate(horas)]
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
        self.prepare_extras()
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
            photos = name in ("maquetar_con_fotos", "linea_temporal")
            if photos:                                         # las dos parten de las fotos elegidas en la biblioteca
                self.v.lib_list.selectAll()
            try:
                self.dialog(name, what, aid, main, wait, sel=sel)
            except Exception:
                traceback.print_exc()
            if photos:
                self.v.lib_list.clearSelection()
        self.story_result()
        self.want, self.wait = ("taller", "Medidas, sangrado, papel y precios de quien lo imprime", True), 1
        mc.press("maker")
        if self.want is not None:
            print("  NO SE ABRIÓ taller")
            self.want = None
        self.index()


LAB = {"id": "lab_sierra", "name": "Laboratorio Sierra Azul (inventado)", "bleed_mm": 5, "safe_mm": 10}


def _lab() -> dict:
    """Un laboratorio inventado con dos álbumes, extras y precios: para que el álbum nuevo y el presupuesto se vean."""
    import flow_albums as FAL
    import production as PR
    p = PR.normalize_profile(dict(LAB))
    FAL.set_album(p, {"id": "a30", "name": "30×30 tapa dura", "w_mm": 300, "h_mm": 300, "min_pages": 20,
                      "max_pages": 100, "step": 2, "leaf_mm": 0.8, "price": {"base": 90, "base_pages": 20, "per_step": 4}})
    FAL.set_album(p, {"id": "a25", "name": "25×25 tapa de lino", "w_mm": 250, "h_mm": 250, "min_pages": 20,
                      "max_pages": 80, "step": 2, "leaf_mm": 0.7, "price": {"base": 70, "base_pages": 20, "per_step": 3}})
    p["album_extras"] = [{"id": "caja", "name": "Caja de madera", "price": 25, "per": "album"},
                         {"id": "env", "name": "Preparación del pedido", "price": 10, "per": "order"},
                         {"id": "lam", "name": "Laminado mate", "price": 0.5, "per": "page"}]
    p["quote"] = {"currency": "€", "tax_pct": 21, "tax_name": "IVA", "breaks": [[10, 5], [25, 10]], "shipping": 8}
    return p


def _prepare_extras(self) -> None:
    """El laboratorio inventado y una letra que viaja con el documento (libre, de assets): así el álbum nuevo, el
    presupuesto y las tipografías enseñan lo que hacen y no un aviso de que falta algo."""
    import flow_media as FMD
    v = self.v
    try:
        v.profiles.save(_lab())
        font = os.path.join(RG.aislar.__file__.rsplit(os.sep, 1)[0], "assets", "graphics", "fuentes", "young-serif.ttf")
        v.lib.import_files(list(self.phs))                    # las fotos del álbum, también en la biblioteca
        recs = [r for r in v.lib.import_files([font]) if r.get("kind") == "font"]
        if recs and FMD.attach_fonts(v.doc, recs):
            for el in v.doc["pages"][0]["elements"]:
                if el.get("type") == "text" and el.get("size", 0) >= 30:
                    el["font"] = next(iter(v.doc["fonts"]))   # el título de la portada, con ella
            v.commit("Letra del documento") if hasattr(v, "commit") else None
        v.refresh_library() if hasattr(v, "refresh_library") else None
    except Exception:
        traceback.print_exc()


def _story_result(self) -> None:
    """Lo que hace «Maquetar con fotos»: las nueve fotos por la hora de toma, con una página de título por capítulo."""
    import flow_story as ST
    v, mc = self.v, self.v.mc
    try:
        recs = [r for r in v.lib.assets.values() if r.get("kind") in ("photo", "image")]
        start = len(v.doc["pages"])
        info = ST.build(v.doc, recs, at=start - 1, density="normal", chapter_pages=True)
        v.commit("Maquetar con fotos")                     # como lo hace la ventana (FlowView.auto_layout)
        v.refresh_pages()
        v.set_page(info["pages"][0] if info.get("pages") else start)
        mc.open("pages")
        pump(1)
        self.save("capitulos", "Las fotos repartidas por capítulos según la hora en que se hicieron", True)
        mc.close()
    except Exception:
        traceback.print_exc()


Shots.prepare_extras = _prepare_extras
Shots.story_result = _story_result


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

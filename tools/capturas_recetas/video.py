"""VIDEO con su sonido: montar, los paneles, elegir de una sesión y de Library, el sonido por pistas, y lo que avisa. Todo dibujado aquí."""
import os
import sys

ENVIRONMENT, MODULE, LIMIT = "Video", "Video", 900
os.environ["PHOOTFLOW_VIDEO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def library(cfg: str, paths: list[str]) -> None:
    from library.catalog import Catalog
    cat = Catalog.for_cfg(cfg, False)
    for p in paths:
        cat.add_asset(p)
    cat.db.close()


def run(c) -> None:
    import free_export_ui as FEU
    import sound_core.mic_qt as MIC
    MIC.devices = lambda: [("1", "Micrófono de mesa")]    # nunca el del equipo
    import video.model as M
    from captura_video_conjunto import material
    from tools.capturas import pump
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor
    def color(first, parent=None, title="", *_a, **_k):   # la ventana de color de verdad, sin quedarse esperando
        d = QColorDialog(first, parent)
        d.setWindowTitle(title)
        d.exec()
        return QColor()
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QColorDialog
    QColorDialog.getColor = staticmethod(color)
    ses = os.path.join(c.tmp, "Paseo por la costa")
    os.makedirs(ses)
    clips, song = material(ses)
    sh = c.start("PF-VID")
    sh.switch("video")
    v = sh.made("video")
    pump(1)
    c.save("inicio", "Entrar en Video: hacer un vídeo con una sesión, con Library, o empezar vacío", True)
    c.over("menu_anadir_vacio", "De dónde se trae el material", lambda: v.mc.press("add"))
    QCursor.setPos(c.sh.mapToGlobal(QPoint(960, 515)))        # el menú sale donde se pincha
    c.over("sesiones", "Las sesiones de Events que conoce Library", v.session_menu)
    c.over("hacer_un_video", "Marcar fotos y vídeos en orden, cuánto dura y qué forma", lambda: v.make_from_session(ses), True, wait=2)
    c.over("library_vacia", "Library aún sin nada", v.make_from_library)
    library(v.cfg, clips)
    c.over("library", "Elegir fotos y vídeos de Library", v.make_from_library, True, wait=2)
    v.add_files([*clips, song])
    v.doc["name"] = "Un día en la costa"
    pump(2.5)
    row = M.main_track(v.doc)["clips"]
    v.tl.choose(row[1]["id"])
    v.show_page("")
    pump(1)
    c.save("montar", "El vídeo, la línea de tiempo y las tareas", True)

    def page(key, name, what, main=False):
        v.show_page(key)
        pump(.8)
        c.save(name, what, main)
    page("clip", "panel_trozo", "Duración, entrada y salida, encuadre y acercar", True)
    v.b_frame.click()
    pump(.4)
    c.save("panel_trozo_posicion", "La posición, desplegada")
    v.b_frame.click()
    page("step", "panel_paso", "El paso de un trozo a otro")
    page("color", "panel_color", "Estilo, luz, temperatura, contraste y color", True)
    v.look.showPopup()
    c.save("lista_estilos", "Los estilos de color")
    v.look.hidePopup()
    v.press("text")
    v.text.setPlainText("Un día en la costa")
    pump(.8)
    page("text", "panel_texto", "Texto, letra, color y tamaño", True)
    c.over("color_letra", "Elegir el color de la letra", v._ink_color)
    c.over("menu_formato", "Horizontal, vertical o cuadrado", lambda: v.mc.press("format"))
    c.over("menu_mas", "Lo que se usa menos", lambda: v.mc.press("more"))
    v.set_part("sound")
    pump(.8)
    c.save("sonido", "La parte de Sonido, con sus tareas", True)
    v.tl.choose(M.tracks(v.doc, "audio")[0]["clips"][0]["id"])
    page("sound", "panel_volumen", "El volumen del trozo y sus puntos")
    page("mix", "panel_pistas", "Cada pista: volumen, panorama, mudo y solo", True)
    page("clean", "panel_limpiar", "Arreglar la voz: ruido, volumen parejo y claridad", True)
    page("level", "panel_nivel_final", "Con qué volumen sale el vídeo")
    page("record", "panel_grabar", "Grabar la voz mientras se ve el vídeo", True)
    v.show_page("")
    v.set_part("cut")

    class Job:
        stage, progress, state, error = "Sacando el vídeo", .4, "running", ""
    v.job = Job()
    c.over("cerrar_guardando", "Cerrar mientras se está sacando el vídeo", v.may_drop_job)
    v.job = None
    c.over("version_gratuita", "Lo que cambia en la versión gratuita", lambda: FEU._show(
        v, "Versión gratuita", "Versión gratuita de Video: lo exportado sale en imagen o vídeo como mucho a 1280 px, sin imprenta, taller ni formatos de producción.", ["Exportar"]))
    # lo que faltaba: se pone detrás para que los números de antes no cambien
    import motion.ops as MO
    import motion.store as MST
    import motion.model as MM
    art = MM.new_project("Rótulo de la costa")
    MO.add_text(art, "Cala Azul")
    MST.STORE.save(v.cfg, art)
    v.player.seek(3)
    v.add_motion(MST.STORE.path_of(v.cfg, art["id"]))
    page("clip", "panel_animacion", "Una animación de Motion encima: duración, sitio y tamaño", True)
    MO.add_shape(art, "rect")
    MST.STORE.save(v.cfg, art)
    v.look_motions()
    v.show_page("")
    pump(.6)
    c.save("animacion_cambiada", "Ha cambiado en Motion: actualizar o dejarla", True)
    v.later.update(v.motions)
    v._sync()

    class Going:
        stage, progress, state, error = "Sacando el vídeo", .4, "running", ""

        def cancel(self):
            pass
    v.job = Going()
    v._sync()
    pump(.4)
    c.save("exportando", "Mientras se saca, con Cancelar", True)
    v.job = None
    v._sync()
    pump(.6)
    v.rename()
    pump(.4)
    c.save("nombre", "Cambiar el nombre, en su sitio")
    v.setFocus()
    pump(.3)
    v.player.seek(5)
    v.full_screen()
    v.full.setFixedSize(c.sh.size())
    pump(.6)
    c.save("pantalla_completa", "A pantalla completa, con sus mandos", True)
    v.full_screen(False)
    os.rename(clips[1], clips[1] + ".fuera")
    v.open_doc(v.doc)
    pump(1.5)
    c.save("falta_un_archivo", "Una foto que ya no está en su sitio, y cómo volver a encontrarla", True)

"""MOTION: un rótulo dibujado aquí, con sus paneles, sus menús, exportar y el aviso de un original que falta."""
import os
import sys
import time

ENVIRONMENT, MODULE, LIMIT = "Video", "Motion", 700
os.environ["PHOOTFLOW_VIDEO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(c) -> None:
    from captura_video_conjunto import material
    from tools.capturas import pump
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor
    ses = os.path.join(c.tmp, "Paseo por la costa")
    os.makedirs(ses)
    clips, _song = material(ses)
    sh = c.start("PF-VID")
    sh.switch("motion")
    m = sh.made("motion")
    pump(1)
    c.save("inicio", "Entrar en Motion: texto, forma, fotos o un dibujo", True)
    c.over("menu_anadir", "Lo que se puede traer", lambda: m.mc.press("add"))
    c.over("menu_forma", "Las formas", lambda: m.mc.press("shape"))
    m.bring([clips[1]])
    pump(1.5)
    import motion.model as MM
    m.act("Tamaño", lambda d: MM.find(d, m.tl.sel[0])["base"].update(size=2.1) or True)
    m.new_text("Un día en la costa")
    pump(1)
    m.doc["name"] = "Rótulo de la costa"
    c.save("lienzo", "El dibujo, las capas en el tiempo y las tareas", True)
    ids = [x["id"] for x in m.doc["layers"]]

    def page(key, name, what, main=False):
        m.show_page(key)
        pump(.7)
        c.save(name, what, main)
    m.tl.choose([ids[-1]])
    page("text", "panel_texto", "Texto, letra, tamaño y color", True)
    page("move", "panel_movimiento", "Cómo entra, qué hace y cómo sale", True)
    m.set_move("slide")
    page("move", "panel_movimiento_puesto", "Un movimiento puesto, con su duración y su curva", True)
    page("keys", "panel_puntos", "Los puntos: posición, tamaño, giro y opacidad", True)
    m.toggle_key("size")
    pump(.3)
    page("ease", "panel_curva", "Cómo acelera entre dos puntos")
    page("time", "panel_duracion", "Duración, medidas y fondo")
    page("editor", "panel_al_editor", "Llevarla a Video")
    m.new_shape("rect")
    pump(.5)
    page("shape", "panel_forma", "Color, borde y esquinas de una forma")
    m.show_page("")
    c.over("menu_fondo", "El fondo", lambda: m.mc.press("bg"))
    c.over("menu_mas", "Lo que se usa menos", lambda: m.mc.press("more"))
    c.over("menu_capa", "Lo que se hace con una capa", lambda: m.layer_menu(m.mapToGlobal(m.rect().center())))
    b = c.sh.frame_c.b_export if hasattr(c.sh.frame_c, "b_export") else None
    QCursor.setPos(b.mapToGlobal(QPoint(8, b.height() + 6)) if b else c.sh.mapToGlobal(QPoint(1600, 60)))
    c.over("exportar", "MP4, MOV con transparencia o imágenes", m.export_menu if hasattr(m, "export_menu") else m.export, True)
    # lo que faltaba
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QColorDialog, QInputDialog
    import vector_model as VM
    from tests.test_motion_link import logo

    def ask(cls, first):
        def go(*a, **_k):
            d = cls(c.sh)
            d.setWindowTitle(next((x for x in a if isinstance(x, str)), ""))
            first(d)
            d.exec()
            return QColor() if cls is QColorDialog else ("", False)
        return staticmethod(go)
    QColorDialog.getColor = ask(QColorDialog, lambda d: d.setCurrentColor(QColor("#3FA7E8")))
    QInputDialog.getText = ask(QInputDialog, lambda d: (d.setLabelText("Nombre:"), d.setTextValue("Rectángulo")))
    c.over("nombre_capa", "Cambiar el nombre de una capa", lambda: m.rename_layer(m.tl.sel[0]))
    c.over("color", "Elegir un color", lambda: m._color("fill", "Color"))
    d = logo()
    d["artboards"].append(dict(d["artboards"][0], id="otra", name="Reverso", x=600))
    draw = VM.save(d, os.path.join(ses, "Logo.pfvector"))
    c.over("elegir_mesa", "Un dibujo con varias mesas: cuál se trae", lambda: m.bring([draw]))
    d["artboards"].pop()
    VM.save(d, draw)
    m.bring([draw])
    pump(1.5)
    d["root"]["children"][0]["children"][0]["style"]["fill"] = "#AA3355"
    VM.save(d, draw)
    os.utime(draw, (time.time() + 5,) * 2)
    m.look()
    pump(1.2)
    c.save("original_cambiado", "El dibujo ha cambiado en Vector: actualizar o dejarlo", True)

    class Going:
        stage, progress, state, error = "Sacando el vídeo", .4, "running", ""

        def cancel(self):
            pass
    m.job = Going()
    m._sync()
    pump(.4)
    c.save("exportando", "Mientras se saca, con Cancelar", True)
    m.job = None
    m._sync()
    os.rename(clips[1], clips[1] + ".fuera")
    m.look()
    pump(1)
    c.save("falta_un_archivo", "Una foto que ya no está en su sitio", True)

"""MOTION: un rótulo dibujado aquí, con sus paneles, sus menús, exportar y el aviso de un original que falta."""
import os
import sys

ENVIRONMENT, MODULE, LIMIT = "Video", "Motion", 700
os.environ["PHOOTFLOW_VIDEO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(c) -> None:
    from captura_video_conjunto import material
    from tools.capturas import pump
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
    c.over("exportar", "MP4, MOV con transparencia o imágenes", m.export_menu if hasattr(m, "export_menu") else m.export, True)
    os.rename(clips[1], clips[1] + ".fuera")
    m.look()
    pump(1)
    c.save("falta_un_archivo", "Una foto que ya no está en su sitio", True)

"""PODCAST dentro de VIDEO: elegir archivos, ponerlos a la vez, quién habla, planos, silencios y al Editor. Todo dibujado aquí: ni personas ni voces reales."""
import os
import sys
import time

ENVIRONMENT, MODULE, LIMIT = "Video", "Podcast", 700
os.environ["PHOOTFLOW_VIDEO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(c) -> None:
    import video.media as MD
    import video.podcast_teams as PT
    import video.podcast_ui as PU
    from tests import podcast_media as PM
    from tools.capturas import pump
    folder = os.path.join(c.tmp, "Charla")
    os.makedirs(folder)
    got, probe = PM.make(folder), MD.probe
    MD.probe = lambda p: (lambda r: dict(r, sound=True) if r["kind"] == "video" else r)(probe(p))      # las dibujadas no llevan sonido: está en la caché
    rows = [(k, who, p) for (k, who), p in zip((("cam", "Ana"), ("cam", "Leo"), ("cam", ""), ("mic", "Ana"), ("mic", "Leo")), got["cams"] + got["mics"])]
    sh = c.start("PF-VID")
    sh.switch("ws:podcast")
    v = sh._ws_views()["ws:podcast"].film
    PM.cached(v.cfg, got)
    pump(1)
    c.save("inicio", "Podcast sin nada: elegir cámaras y micrófonos", True)
    c.over("elegir_vacio", "La ventana de elegir, vacía", v.pod.setup)
    PT.save(v.cfg, "Los jueves", rows)

    def choose():
        d = PU.Setup(v, rows)
        d._teams("Los jueves")
        d.exec()
    c.over("elegir", "Qué es cada archivo y de quién, y los equipos guardados", choose, True)
    v.pod.start(rows)
    while v.pod.work is not None and v.pod.work.progress < .4:
        pump(.01)
    c.save("preparando", "Mientras se ponen a la vez, con Cancelar")
    end = time.time() + 90
    while v.pod.work is not None and time.time() < end:
        pump(.05)
    v.doc["name"] = "Charla con Leo"
    v.renamed.emit()
    pump(1)
    c.save("listo", "Todo a la vez y los planos propuestos")
    v._said = None
    v.pod.accept(0)
    v.pod.accept(1)
    v.player.seek(6)
    pump(1.5)
    c.save("montar", "Las cámaras, el plano de ese momento, la propuesta y la charla", True)
    for k, name, what in (("pcams", "panel_camaras", "Cada cámara y cuándo empezó"), ("pmics", "panel_voces", "Cada micrófono y cuándo empezó"),
                          ("ptalk", "panel_quien_habla", "Cuánto habla cada uno"), ("pquiet", "panel_silencios", "Quitar los silencios largos"), ("pshots", "panel_planos", "Aceptar o cambiar planos")):
        v.show_page(k)
        pump(.8)
        c.save(name, what, k in ("pcams", "pshots"))
    v.show_page("pquiet")
    v.pod.strike(None)
    v.player.seek(20)
    pump(1)
    c.save("silencio_quitado", "Un silencio quitado: se ve tachado y se recupera")
    v.show_page("pmics")
    v.pod.slots["pmics" + v.doc["podcast"]["mics"][0]["media"]]["spin"].setValue(1.0)
    pump(.6)
    c.save("a_mano", "Movido a mano: ofrece escuchar otra vez")
    v.undo()
    v.show_page("")
    c.over("menu_mas", "Lo que se usa menos", lambda: v.mc.press("more"))
    c.over("otro_programa", "Llevar el montaje a otro programa: qué va y qué no", v.export_edit)
    v.to_montar()
    pump(1.5)
    c.save("en_montar", "La charla en Montar, en Video, como trozos normales", True)
    c.over("volver", "En Montar, Más: volver a la charla en Podcast", lambda: sh.made("video").mc.press("more"))

"""BROADCAST dentro de VIDEO: empezar, Mi plató, la mesa sencilla y avanzada, grabar y lo grabado. Cámaras y voces simuladas: no se abre ningún aparato."""
import os
import sys
import time

ENVIRONMENT, MODULE, LIMIT = "Video", "Broadcast", 700
os.environ["PHOOTFLOW_VIDEO"] = os.environ["PHOOTFLOW_BROADCAST"] = "1"
os.environ["PHOOTFLOW_BROADCAST_SIM"] = "3"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(c) -> None:
    from tools.capturas import pump
    sh = c.start("PF-VID")
    sh.switch("ws:broadcast")
    v = sh._ws_views()["ws:broadcast"].film
    k = v.cast

    def until(f, s=40):
        end = time.time() + s
        while not f() and time.time() < end:
            pump(.05)
    pump(1)
    c.save("empezar", "Una pantalla: tu cámara y tu micrófono, ya elegidos y apagados", True)
    k.new_set()
    p = k.p
    p["name"] = "Los jueves"
    for x, who in zip(p["cams"], ("", "Ana", "Leo")):
        x["person"] = who
    for x, who in zip(p["mics"], ("Ana", "Leo")):
        x["person"] = who
    k._put_two({"kind": "two", "name": "", "cams": [p["cams"][1]["id"], p["cams"][2]["id"]]})
    k.p["titles"] = [{"id": "t1", "a": "Ana Ribera", "b": "Fotógrafa"}, {"id": "t2", "a": "Leo Sanz", "b": "Montador"}]
    k.p["folder"] = os.path.join(c.tmp, "Vídeos")
    k.change()
    pump(.6)
    c.save("plato_apagado", "El plató, antes de encender nada")
    k.on()
    until(lambda: k.desk.state.get("cams") and all(x["ok"] for x in k.desk.state["cams"].values()))
    pump(9)
    c.save("mi_plato", "Mi plató encendido, con la comprobación", True)
    k.go("desk")
    pump(1)
    c.save("sencillo", "La mesa sencilla", True)
    k.p["simple"], k.p["mode"] = False, "hand"
    k.change()
    k.desk.send(scene=k.p["scenes"][1]["id"])
    pump(.5)
    k.pick(k.p["scenes"][2]["id"])
    pump(1.2)
    c.save("avanzado", "La mesa avanzada: lo siguiente y lo que sale", True)
    k.record()
    until(lambda: k.desk.state.get("seconds", 0) > 2)
    k.title("t1")
    k.cut()
    until(lambda: k.desk.state.get("seconds", 0) > 7)
    k.pick(k.p["scenes"][3]["id"])
    k.cut()
    k._mode("offer")
    until(lambda: k.desk.state.get("offer") or k.desk.state.get("seconds", 0) > 22, 30)
    pump(.4)
    c.save("grabando", "Grabando: propone la cámara de quien habla", True)
    k.stop()
    until(lambda: k.where == "done" and k.job is None and not k.desk.recording)
    pump(.6)
    c.save("grabado", "Lo grabado: verlo o llevarlo a Montar", True)
    v.bring_recording(k.rec)
    pump(3)
    c.save("en_montar", "En Montar, con los cambios puestos", True)
    if (sh.env, sh.video.part) != ("video", "cut") or not sh.go_back() or (sh.env, k.where) != ("ws:broadcast", "done"):
        raise RuntimeError("Llevar a Montar, o volver, no ha ido donde debía")
    k.one_screen()
    k.p["simple"] = True
    k.change()
    k.on()
    until(lambda: k.desk.state.get("cams") and all(x["ok"] for x in k.desk.state["cams"].values()))
    pump(1.5)
    c.save("una_pantalla", "Una pantalla: tu cámara y a grabar", True)
    k.off()

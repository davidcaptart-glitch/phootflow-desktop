"""PhootFlow en directo entero, con una boda dibujada que va llegando a una carpeta. Google Drive es simulado y nada sale de este equipo."""
import os
import shutil
import time

ENVIRONMENT, MODULE, LIMIT = "Photography", "Directo", 1500
PLACE = "192.168.1.20"                                   # lo que se lee en pantalla; de verdad se escucha solo en 127.0.0.1


def run(c) -> None:
    from live import close_view as CV
    from live import deliver as DL
    from live import events as EV
    from live import receive as RC
    from live import session as L
    from tools.capturas_recetas import torneo
    from tools.escena_directo import Directo, pump
    was = RC.Desk.state

    def state(desk) -> dict:
        d = was(desk)
        if d["address"]:
            d.update(address=PLACE, port=2121, password="48213076",
                     cameras=[{"ip": "192.168.1.34", "photos": 5, "at": time.time() - 40, "online": 1, "n": 1, "quiet": False}])
        return d
    RC.Desk.state = state
    sh = c.start("PF-PHO")
    d = Directo(sh, os.path.join(c.tmp, "Fotos"), 1600)
    v = d.v
    torneo.last_works(sh, "ws:live")

    def go(page: str) -> None:
        v.frame.go(page)
        pump(.4)
    go("panel")
    c.save("vacio", "La primera vez: qué va a pasar en un directo", True)
    go("event")
    c.save("empezar_un_evento", "Elegir la carpeta, el estilo y qué pasa con cada foto", True)
    d.begin()
    go("now")
    c.save("esperando_la_primera", "En marcha, antes de que llegue ninguna foto")
    d.photos(9)
    d.decide()
    # ---- unos eventos de otros días, dibujados
    other = []
    for i, (name, days) in enumerate((("Bautizo de Vega", 6), ("Cena de verano", 19))):
        f = os.path.join(c.tmp, "Fotos", name)
        os.makedirs(os.path.join(f, "Editadas", L.DIR))
        shutil.copy2(d.files[4 + i * 3], os.path.join(f, "Editadas", L.DIR, "DSC0001.jpg"))
        other.append(dict(v.info, name=name, folder=f, at=time.time() - days * 86400))
    recent = EV.recent
    EV.recent = lambda cfg: [*recent(cfg), *other]
    go("panel")
    v._refresh_panel()
    c.save("panel", "El evento en marcha y los últimos", True)
    go("event")
    c.save("evento_en_marcha", "Cambiar el estilo o la carpeta sin parar", True)
    c.over("como_editar", "Todo lo que se aplica a las fotos del evento", v.open_setup)
    # ---- en directo
    go("now")
    v.now.go_last()
    pump(.4)
    c.save("en_directo", "La última foto, revelada sola, y qué hacer con ella", True)
    v.now.show_key(d.keys()[3])
    pump(.4)
    c.save("en_directo_una_anterior", "Mirar otra sin perder las que llegan")
    v.s.pause()
    v.now.refresh()
    c.save("en_pausa", "Parar un rato: las fotos esperan en la carpeta")
    v.s.resume()
    d.notice("damaged", "La foto ha llegado a medias", file="DSC01041.jpg")
    c.save("aviso", "Un aviso: una foto ha llegado a medias")
    for n in [n for n in v.s.notices if not n["seen"]]:
        v.s.ack(n["id"])
    v._changed()
    # ---- recibir
    go("receive")
    v.receive.show_tab("camera")
    v.desk.camera(True)
    v.receive.refresh()
    c.save("recibir_de_la_camara", "Lo que hay que escribir en la cámara para que mande las fotos", True)
    c.over("pasos_en_la_camara", "Dónde está en el menú de la cámara", lambda: v.receive._tell("Pasos en la cámara", __import__("live.receive_view", fromlist=["STEPS"]).STEPS))
    c.over("cambiar_la_contrasena", "Una contraseña nueva para la cámara", v.receive.new_password)
    v.receive.show_tab("phone")
    v.desk.phone(True)
    v.receive.refresh()
    c.save("recibir_del_movil", "El código para mandar fotos desde el móvil", True)
    v.desk.camera(False)
    v.desk.phone(False)
    # ---- revisar
    go("review")
    v.review.show_key(d.keys()[7])
    pump(.4)
    c.save("revisar", "Conservar, descartar o marcar, también con el dedo", True)
    # ---- la pantalla de la sala
    go("wall")
    c.save("pantalla_del_evento", "Qué se ve en la sala y cómo", True)
    v.wall.turn_on()
    pump(4)
    v.wall.win.resize(1920, 1080)
    c.save("la_sala", "Lo que ven los invitados en la sala")
    v.wall.win.hide()
    c.save("pantalla_encendida", "La sala encendida: congelar, poner en negro o quitar una foto")
    v.wall.turn_off()
    # ---- los invitados
    p = v.share
    go("guests")
    d.linked = False
    p.choose_way("cloud")
    p.studio.setText("Estudio Luz")
    p._go("setup")
    p.refresh()
    c.save("invitados_sin_conectar", "Falta conectar tu nube")
    d.linked = True
    p.refresh()
    pump(4)
    c.save("invitados_por_internet", "Con qué aspecto, cuáles y hasta cuándo", True)
    c.over("elegir_preset", "Los presets sobre una foto del evento", p.all_presets, wait=6)
    p._go("setup")
    p.open_it()
    d.until(lambda: p.e.state()["waiting"] == 0, 60)
    pump(.6)
    c.save("invitados_abierta", "El código, las que han subido y cuánto ocupan", True)
    p.list.setCurrentRow(0) if hasattr(p.list, "setCurrentRow") else p.list.setCurrentIndex(p.model.index(0))
    c.over("quitar_una", "Quitar una foto de la vista de los invitados", p._off)
    c.over("otra_fecha", "Hasta qué día se puede ver", p.other_date)
    p.choose_way("wifi")
    p._go("setup")
    p.studio.setText("Estudio Luz")
    p.ssid.setText("Finca Los Olivos")
    p.password.setText("aceituna26")
    p.refresh()
    pump(3)
    c.save("invitados_por_la_wifi", "Sin internet: la red del local", True)
    p.open_it()
    d.until(lambda: p.e.state()["waiting"] == 0, 60)
    pump(.6)
    c.save("invitados_wifi_abierta", "Los dos códigos, en orden", True)
    p.noreach, p.net = True, dict(d.net, wall="no", public=True)
    p.refresh()
    c.save("invitados_no_les_abre", "Qué mirar si a los móviles no les abre")
    p.e.close()
    # ---- cerrar y entregar
    d.close_plan()
    c.save("cerrar", "Lo que cambiaría al cerrar, antes de aceptarlo", True)
    v.close_page.open_each(CV.EVERY)
    pump(1)
    c.save("cerrar_foto_a_foto", "Mirar una a una qué cambia", True)
    v.close_page.show_summary()
    v.close_page.late[L.ASK].setChecked(True)
    v.close_page.b_accept.click()
    d.until(lambda: v._delivering() and v.out_bar.value() > 0, 60)
    c.save("entregando", "Revelando a tamaño completo; se puede parar")
    d.until(lambda: not v._delivering(), 300)
    d.photos(1)
    go("panel")
    v._refresh_panel()
    c.save("entrega_lista", "La entrega y una foto que llegó tarde", True)
    assert DL.state(v.s)
    c.over("seguir_en_directo", "Seguir en directo después de cerrar", v.stay_live)
    EV.recent = recent
    d.stop()

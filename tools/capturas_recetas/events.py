"""EVENTS entero, con un torneo dibujado."""
import os
from unittest import mock

ENVIRONMENT, MODULE, LIMIT = "Photography", "Events", 900


def run(c) -> None:
    import app as A
    import engine as E
    import events_adelanto as AD
    import events_pick as P
    import events_pick_ui as EPK
    import eyes
    import people_ui as PU
    import progress_panel as PP
    import share_core as SC
    import share_ui as SU
    import tests.pick_session as S
    from tools.capturas import pump
    from tools.capturas_recetas import torneo
    detector, expressions = torneo.install(S)
    sh = c.start("PF-PHO")
    sh.switch("events", quiet=True)
    m = sh.events
    mc = m.mc
    pump(.8)
    torneo.last_works(sh, "events")
    pump(.4)
    c.save("vacio", "Empezar: abrir la carpeta de una sesión", True)
    folder = os.path.join(c.tmp, "Torneo de primavera")
    E.EYES["ready"] = True
    teams = P.teams_of
    P.teams_of = lambda *a: (teams(*a)[0], {t: n for t, (n, _c) in S.TEAMS.items()})
    ps = [mock.patch.object(E, "faces_raw_shared", detector), mock.patch.object(eyes, "face_expressions", expressions),
          mock.patch.object(E, "faces_enabled", lambda: True)]
    for p in ps:
        p.start()
    S.open_in(m, folder, 240)
    m.worker = None
    for ph in m.photos:
        ph.thumb = ph.thumb or open(ph.path, "rb").read()
    m.grid.setCurrentRow(1)
    pump(1)
    # ---- abrir una carpeta
    ask = A.ModeDialog(m, folder, None, None)
    c.over("abrir_carpeta", "Dónde trabajar con la carpeta y con qué perfil", ask.exec, True)
    for fn, name, what in (("manage_profiles", "perfiles_de_trabajo", "Guardar y cambiar perfiles"), ("manage_rules", "reglas_de_carpetas", "Decidir solo por el nombre de la carpeta"),
                           ("manage_memory", "lo_aprendido", "Lo que PhootFlow recuerda de tus elecciones; aquí, nada")):
        c.over(name, what, getattr(ask.picker, fn))
    c.over("como_editar_la_sesion", "Todo lo que se aplica a la sesión entera", lambda: m.open_setup(True), True)
    # ---- revisar
    mc.choose("review")
    c.save("principal", "La sesión analizada: mirar cada foto y decidir", True)
    mc.press("grid")
    c.save("rejilla", "Todas las fotos de la sesión de un vistazo", True)
    m.seg_btn[next(k for k in m.seg_btn if k not in ("all",))].click()
    pump(.3)
    c.save("rejilla_filtrada", "Solo una parte de las fotos")
    next(iter(m.seg_btn.values())).click()
    mc.press("compare")
    m.grid.setCurrentRow(4)
    c.save("comparar", "Dos fotos lado a lado para quedarse con una")
    mc.press("loupe")
    # ---- la ventana de revisión
    c.over("revision", "Aprobar, descartar y retocar una a una", lambda: m.open_review(4), True, wait=2.5)
    c.over("revision_recorte", "Recortar a mano y enderezar", lambda: m.open_review(4), inside=lambda d: (d.set_crop_mode(True), pump(1)), wait=2)
    c.over("revision_comparada", "El antes y el después con una cortina", lambda: m.open_review(4), inside=lambda d: (d.set_compare("v"), pump(1.5)), wait=2)
    # ---- ajustar
    mc.choose("adjust")
    for key, what, main in (("photo", "Exposición, look y color de esta foto y de la sesión", True), ("crop", "El formato con el que se entrega esta foto", False),
                            ("level", "Enderezar la foto", False), ("bw", "Blanco y negro de esta foto", False), ("ai", "Mejorar una foto blanda, oscura o con ruido", False)):
        mc.open(key)
        pump(.4)
        c.save("panel_" + key, what, main)
    mc.close()
    mc.press("presets")
    page = m.presets_page
    page.nav["boda"].click() if "boda" in page.nav else list(page.nav.values())[4].click()
    pump(1)
    page.pick(next(iter(page.cards)))
    pump(6)
    c.save("presets", "Elegir cómo se ven las fotos de la sesión", True)
    m.presets_page.back()
    pump(.3)
    # ---- entregar
    mc.choose("deliver")
    c.save("entregar", "Escoger, exportar y compartir", True)
    EPK.open_pick(m)
    v = m.pick_view
    pump(1)
    c.save("entregame_pedir", "Decir cuántas fotos quieres entregar", True)
    v._set_n(60)
    v._ask(person=2)
    v.propose()
    pump(1)
    c.save("entregame_propuesta", "Las fotos propuestas, para cambiar la que quieras", True)
    p = v.pick
    v.show_faces(max((x for x in p.sel if p.by_key[x]["faces"] < 3), key=lambda x: len(p.burst(x))))
    pump(2)
    c.save("entregame_rafaga", "Elegir otra de la misma ráfaga")
    v.go("people")
    v._person("p1")
    pump(.5)
    c.save("entregame_personas", "Cuántas fotos lleva cada persona")
    v.show_swap(p.sel[5])
    pump(.5)
    c.save("entregame_cambiar", "Cambiar una foto por otra")
    v.after_proposal(p.set_request(n=14, person=9))
    pump(.5)
    c.save("entregame_no_cuadra", "Lo pedido no se puede cumplir: qué ceder")
    v.after_proposal(p.set_request(n=60, person=2, team=0))
    v.go("accept")
    pump(.5)
    c.save("entregame_aceptar", "Ponerle nombre y aceptarla")
    v.c_export.setChecked(False)
    v.accept()
    pump(.5)
    c.save("entregame_hecho", "La entrega, lista")
    v.back() if hasattr(v, "back") else EPK.close_pick(m)
    pump(.4)
    if EPK.open_pick(m, adelanto=True):
        v = m.pick_view
        for _ in range(100):
            if v.page != "wait":
                break
            pump(.1)
        v.ck = AD.Check(blocked={}, asking={}, sure=set())
        v.choose(v.pick.sel[4])
        pump(.5)
        c.save("adelanto_elegir", "Unas pocas fotos, hoy mismo", True)
        v.go("accept")
        pump(.4)
        c.save("adelanto_como", "En una carpeta o con un enlace")
        EPK.close_pick(m)
    else:
        c.skip()
        c.skip()
    # ---- exportar y compartir
    prog = PP.ExportProgress(m, "Exportando la sesión")
    prog.set_plan([("edit", "Revelar y guardar", len(m.photos)), ("zip", "Originales en un ZIP", None), ("drive", "Subir a la nube", None)])
    prog.set_step("edit", "active", "")
    prog.set_progress(70, len(m.photos), "70 de 240 · quedan ~3 min")
    for i, ph in enumerate(m.photos[:8]):
        prog.on_item("edit", "start", ph.path)
        if i < 6:
            prog.on_item("edit", "done", ph.path)
    c.over("exportando", "Por dónde va, con cancelar y seguir en segundo plano", prog.exec, True)
    imgs = SU.events_images(m)
    c.over("compartir_entrega", "Enviar la entrega con un enlace", SU.ShareDialog(m, SC.DELIVERY, "Torneo de primavera", len(m.photos), imgs, A.CFG_DIR).exec, True, wait=3)
    c.over("compartir_galeria", "Una galería para que elija el cliente", SU.ShareDialog(m, "gallery", "Torneo de primavera", len(m.photos), imgs, A.CFG_DIR).exec, wait=3)
    c.over("conectar_drive", "Conectar tu Google Drive", A.DriveSetupDialog(m).exec)
    # ---- personas
    pb = m.people_bar
    pb._index = pb.people.index()                        # la ventana real lo hace al leer las caras
    pid = pb.people.groups()[0]
    c.over("caras_de_una_persona", "Corregir las caras de una persona", PU.FacesDialog(pb, pid).exec, wait=1)
    c.over("exportar_personas", "Solo las fotos de unas personas", PU.ExportPeopleDialog(pb, [pid]).exec)
    # ---- lo de alrededor
    c.over("aprender_un_estilo", "Aprender cómo editas a partir de tus fotos", A.LearnDialog(m).exec)
    m.sheet.open()
    m.sheet.resize(m.sheet._w, sh.height() - 60)
    m.sheet.move(sh.mapToGlobal(sh.rect().topRight()).x() - m.sheet.width() - 12, sh.mapToGlobal(sh.rect().topLeft()).y() + 48)
    pump(.6)
    c.save("ajustes_de_la_sesion", "Lo que se puede cambiar de la sesión")
    m.sheet.close()
    c.over("mas", "Lo demás de Events", lambda: mc.press("more"))
    for name, what, which in (("menu_principal", "Archivo, Ver, Espacios y Ayuda", "p"), ("menu_de_la_sesion", "Lo que tienes abierto y los últimos trabajos", "name"),
                              ("vista", "Zoom, una o varias pantallas", "view")):
        c.pop(name, what, which)
    mc.open("refs")
    pump(.5)
    c.save("referencias", "Imágenes de apoyo; aquí, sin ninguna")
    mc.close()
    # ---- errores
    empty = os.path.join(c.tmp, "Carpeta sin fotos")
    os.makedirs(empty, exist_ok=True)

    def no_photos():
        m.src.setText(empty)
        m.b_an.click()
    c.over("error_sin_fotos", "Una carpeta en la que no hay fotos", no_photos)

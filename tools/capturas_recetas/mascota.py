"""La mascota y su bocadillo (D-538) en la ventana de verdad: saluda, contesta, propone, trabaja, deshace, enseña y dice cuándo no lo sabe.
Un cartel del catálogo de plantillas, con sus figuras dibujadas."""
import time

ENVIRONMENT, MODULE, LIMIT = "Comun", "Mascota", 600


def run(c) -> None:
    import assistant_state as AS
    import graphics_engine as G
    import graphics_mytemplates as GT
    from tools.capturas import pump
    from PySide6.QtWidgets import QPushButton
    sh = c.start("PF-DES")
    sh.s.setValue("ai/mode", "hybrid")
    sh.s.setValue("ai/motion", "full")
    sh.switch("graphics")
    v = sh.graphics
    pump(.8)
    t = next(x for x in GT.catalog() if x["id"] == "retrato-sesion-arco")
    d = GT.fill(t, {"photo": (t.get("examples") or {}).get("photo")})
    GT.own_examples(d, v.ddir)
    d["id"], d["name"] = G.new_id(), "Sesiones de otoño"
    G.save(d, v.ddir)
    v.load_design(d)
    pump(1)
    v.canvas.fit()
    import assistant_ui as AU
    AU.refresh(sh)
    a = sh.assistant
    b = a.bubble
    pump(1)

    def write(text, wait=.6, send=True):
        b.write.setText(text)
        if send:
            b.b_send.click()
        pump(wait)

    def press(label, wait=.6):
        for w in b.findChildren(QPushButton):
            if w.isVisible() and w.text() == label:
                w.click()
                pump(wait)
                return
        print("  NO ESTÁ el botón", label, [w.text() for w in b.findChildren(QPushButton) if w.isVisible()])

    a.toggle_bubble()
    pump(5.5)                                   # se levanta para saludar
    c.save("saluda", "Pulsas la mascota: saluda por el nombre de tu diseño y propone", True)
    write("Añade un título", send=False)
    c.save("escribes", "Le escribes; Intro para enviar")
    write("Añade un título")
    c.save("propone", "Dice qué va a cambiar y pregunta antes de tocarlo", True)
    press("Dime cómo")
    c.save("dime_como", "Los pasos, contados")
    press("Hazlo", 0)
    a.chat._next.stop()                         # se para el reloj hasta que saca el ordenador: aquí el trabajo dura un instante
    pump(11)
    c.save("trabajando", "Los tres puntos mientras trabaja, y «Parar»", True)
    a.chat._step()
    pump(11)
    c.save("hecho", "Hecho, y se puede deshacer", True)
    press("Deshacer")
    c.save("deshecho", "Está como antes")
    write("¿Dónde están los atajos?")
    press("Enséñame")
    c.save("ensename", "Lo señala en la pantalla")
    pump(4.2)
    write("¿Cómo quito el fondo de una foto?")
    c.save("como_hago", "A una pregunta contesta con los pasos y ofrece hacerlo", True)
    write("Título con sombra")
    c.save("receta", "Una receta de Academy")
    write("Pon el precio más grande")
    c.save("no_lo_tiene_claro", "Si no lo tiene claro, lo dice y propone lo más parecido")
    write("Hazme un café")
    c.save("no_lo_sabe", "Lo que no sabe, lo dice", True)
    write("Mándalo por correo al cliente")
    c.save("no_lo_hace", "Lo que PhootFlow no hace")
    a.chat.close()
    pump(.5)
    a.last_suggestion = 0
    a.suggest("texto", "Hay un texto de ejemplo sin cambiar. ¿Lo miramos?")
    pump(.5)
    c.save("sugerencia", "Lo que propone ella sola, como mucho una vez cada diez minutos")
    a._later()
    a.show_state(AS.AssistantState("error", time.time(), message="No he podido guardar: el disco está lleno."))
    pump(.5)
    c.save("aviso", "Un aviso de que algo ha fallado")
    a._seen()
    sh.switch("vector")
    pump(1)
    a.toggle_bubble()
    pump(.6)
    c.save("en_vector", "En otro módulo propone otras cosas", True)
    write("¿Cómo escribo un texto en un círculo?")
    c.save("guia", "Contesta con la guía de Academy")
    write("Exportar EPS")

    def ask():
        press("Hazlo", 0)
        a.chat._next.stop()
        a.chat._step()
    c.over("pregunta_antes", "Lo que escribe en el disco se aprueba con la tarjeta de siempre", ask, True)

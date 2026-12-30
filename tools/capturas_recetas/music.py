"""COMPOSE: una canción hecha aquí con lo que trae el módulo (nada grabado por otros): empezar, notas, acordes, ritmos, tocar, mezcla y exportar."""
import os
import wave

ENVIRONMENT, MODULE, LIMIT = "Music", "Compose", 700
os.environ["PHOOTFLOW_MUSIC"] = "1"


def voice(path: str) -> str:
    """Una melodía tarareada, calculada: ocho notas que suben y bajan."""
    import numpy as np
    t = np.arange(48000 * 2) / 48000
    out = []
    for f in (440, 494, 523, 587, 523, 494, 440, 392):
        env = np.minimum(1, t * 8) * np.clip((2 - t) * 1.4, 0, 1)
        out.append(sum(np.sin(2 * np.pi * f * k * t + .35 * np.sin(2 * np.pi * 5 * t)) / k ** 1.8 for k in range(1, 7)) * env * (.55 + .45 * np.sin(np.pi * t / 2)))
    x = np.concatenate(out)
    x = (x / np.abs(x).max() * 24000).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setparams((2, 2, 48000, 0, "NONE", ""))
        w.writeframes(np.repeat(x[:, None], 2, 1).tobytes())
    return path


def run(c) -> None:
    from tools.capturas import pump
    sh = c.start("PF-MUS")
    sh.switch("music")
    v = sh.made("music")
    import music.live as ML
    import music.model as M
    import music.view as MV
    MV.Live = lambda parent=None: ML.Live(parent, extra=["--mudo"])          # aquí no tiene que sonar nada
    v.play = lambda *a, **k: None
    pump(1)
    c.save("inicio", "Entrar en Compose: cinco canciones de partida, en blanco o con un sonido", True)
    import random
    import music.starts as MS                                               # siempre la misma, con piano y las cuatro partes de siempre
    v.first.cards["pop"].song = next(s for s in (MS.draw("pop", random.Random(k)) for k in range(999))
                                     if s["chords"][0] == "piano" and s["extra"][0] == "synth" and s["sections"] == MS.SHAPES[1])
    v.begin("pop")
    v.doc["name"] = "Canción de verano"
    v.renamed.emit()
    b = M.bar(v.doc)
    v.bring([voice(os.path.join(c.tmp, "Voz de prueba.wav"))], 4 * b)
    while v.reading is not None:
        pump(.1)
    v.show_page("")
    piano = next(t for t in v.doc["tracks"] if t.get("instrument") == "piano")
    v.choose(("part", piano["parts"][1]["id"], piano["id"]))
    v.seek(6 * b + b // 2)
    v.notes.scale = (v.notes.width() - v.notes.head) / (4 * b)
    v.notes.scroll(4 * b * v.notes.scale)
    v.notes.follow()
    v._said = None
    v._notices()
    pump(.7)
    c.save("cancion", "La canción arriba y las notas del piano debajo", True)

    def page(key, name, what, main=False):
        v.show_page(key)
        pump(.7)
        c.save(name, what, main)
    page("track", "pista", "Instrumento, volumen, lado y sala de una pista", True)
    page("loops", "ritmos", "Acompañamientos ya hechos, que siguen los acordes")
    page("chords", "acordes", "Los acordes del tono y cuatro de golpe", True)
    v.put_chord("La m7")
    pump(.6)
    c.save("acorde_cambiado", "Tras cambiar un acorde, un clic pone al día los acompañamientos", True)
    v.show_page("")
    pump(.6)
    c.save("acorde_cambiado_aviso", "El mismo aviso con el panel cerrado")
    v.undo()
    v.choose(("part", piano["parts"][1]["id"], piano["id"]))
    v.notes.pick([n["id"] for n in v.notes.items if not n["echo"]][:4])
    page("notes", "notas", "Fuerza, largo y altura de lo elegido")
    v.show_page("play")
    for _ in range(60):
        pump(.1)
        if v.live_on:
            break
    v.keys.hold("a", 60)
    v.keys.hold("b", 64)
    v.keys.hold("c", 67)
    pump(.4)
    c.save("tocar", "Tocar con el ratón, los dedos o las letras, y grabarlo", True)
    v.keys.release_all()
    page("tempo", "pulsos", "Pulsos, compás y metrónomo")
    page("key", "tono", "El tono de la canción")
    page("parts", "partes", "Intro, verso, estribillo…")
    v.tl.section = v.doc["sections"][2]["id"]
    v._sync()
    page("parts", "ordenar", "Cambiar de sitio, repetir o quitar una parte con su música", True)
    v.tl.section = ""
    v.show_page("")
    drums = v.doc["tracks"][0]
    v.choose(("head", drums["id"]))
    pump(.5)
    c.save("bateria", "La batería: una fila por pieza", True)
    v.go_part("mix")
    v.set_track(volume=.8)
    ids = [t["id"] for t in v.doc["tracks"]]
    v.desk.set_levels(dict(zip(ids, ((.5, .4), (.3, .3), (.42, .5), (.2, .2), (.33, .3)))) | {"": (.62, .7)})
    pump(.5)
    c.save("mezcla", "La mesa: volumen, lado y sala de cada pista", True)
    v.go_part("song")
    v.export()
    pump(.6)
    c.save("exportar", "La canción a WAV", True)
    v.show_page("")
    c.over("menu_mas", "Lo que se usa menos y las canciones de antes", lambda: v.mc.press("more"))
    t = next(t for t in v.doc["tracks"] if t["kind"] == "audio")
    v.choose(("part", t["parts"][0]["id"], t["id"]))
    page("track", "trozo_de_sonido", "Un trozo de sonido: su volumen, y que entre o se apague poco a poco", True)
    v.show_page("")
    p = next(iter(v.doc["media"].values()))["path"]
    os.rename(p, p + ".fuera")
    v._sync()
    pump(.6)
    c.save("falta_un_sonido", "Un sonido que ya no está en su sitio")

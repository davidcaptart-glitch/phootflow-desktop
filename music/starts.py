"""Empezar una canción, sin Qt: cinco puntos de partida hechos con los ritmos y acompañamientos propios (`loops`) y las progresiones de siempre
(`harmony`). Cada vez sale otra (`draw`): dos personas que empiezan por el mismo estilo no se llevan la misma. Todo queda en pistas, trozos y notas normales. Y el color y el dibujo de cada instrumento, que son de la canción, no de la ventana."""
from __future__ import annotations

import random

import numpy as np

import music.harmony as H
import music.loops as LP
import music.model as M
import music.ops as O
import music.synth as Y

# clave → nombre, cómo es, pulsos (desde, hasta), tonos, acordes del verso, del estribillo, ritmos, bajos, (instrumento, cómo toca los acordes), los del estribillo
STYLES = {
    "pop": ("Pop", "Alegre y con ritmo", (104, 122), ("Do", "Re", "Sol", "La", "Fa"), ((1, 5, 6, 4), (1, 4, 6, 5), (1, 6, 2, 5), (6, 4, 1, 5), (1, 3, 4, 5)),
            ((6, 4, 1, 5), (4, 1, 5, 6), (4, 5, 6, 1), (1, 5, 6, 4)), ("pop", "rock"), ("bass_beat", "bass_root"),
            (("piano", "beats"), ("guitar", "arp_up"), ("epiano", "beats")), (("synth", "arp_up"), ("strings", "pad"), ("marimba", "arp_wave"), ("organ", "pad"))),
    "ballad": ("Balada", "Despacio, para emocionar", (62, 80), ("Sol", "Do", "Re", "La m", "Mi m", "Fa"), ((1, 6, 4, 5), (1, 4, 6, 5), (1, 3, 6, 4), (6, 4, 1, 5)),
               ((1, 5, 6, 4), (4, 5, 1, 6), (4, 1, 5, 6), (6, 5, 4, 5)), ("slow",), ("bass_root",),
               (("piano", "arp_up"), ("guitar", "arp_up"), ("piano", "beats"), ("epiano", "arp_up")), (("strings", "pad"), ("flute", "arp_up"), ("organ", "pad"))),
    "dance": ("Baile", "Para una fiesta", (118, 130), ("La m", "Sol m", "Fa# m", "Re m", "Mi m"), ((1, 6, 3, 7), (1, 7, 6, 7), (6, 7, 1, 3), (1, 3, 7, 4)),
              ((6, 7, 1, 1), (6, 3, 7, 1), (1, 6, 3, 7), (4, 6, 1, 7)), ("dance",), ("bass_jump", "bass_beat"),
              (("epiano", "offbeat"), ("organ", "offbeat"), ("synth", "offbeat"), ("piano", "beats")), (("synth", "arp_wave"), ("marimba", "arp_wave"), ("epiano", "arp_wave"))),
    "urban": ("Urbano", "Con el bajo delante", (84, 100), ("Mi m", "Re m", "Fa m", "Sol m", "Si m"), ((1, 7, 6, -5), (1, 6, 7, 1), (1, 4, 6, -5), (6, 7, 1, 1)),
              ((1, 6, 3, 7), (6, 3, 7, 1), (4, 6, 1, 7), (1, 7, 6, 7)), ("urban", "break"), ("bass_jump", "bass_root"),
              (("epiano", "pad"), ("guitar", "arp_up"), ("piano", "beats"), ("strings", "pad")), (("marimba", "arp_up"), ("flute", "arp_up"), ("synth", "arp_wave"))),
    "calm": ("Tranquila", "De fondo, sin batería", (70, 92), ("Re", "Sol", "Do", "La", "Mi m"), ((1, 4, 1, 5), (1, 6, 4, 1), (1, 3, 4, 1), (1, 5, 4, 1)),
             ((6, 4, 1, 5), (4, 1, 6, 5), (4, 5, 6, 4), (6, 3, 4, 5)), ("",), ("bass_root",),
             (("guitar", "arp_up"), ("piano", "arp_up"), ("marimba", "arp_up"), ("epiano", "arp_up")), (("strings", "pad"), ("flute", "arp_up"), ("organ", "pad")))}
SHAPES = ((("Intro", 4), ("Verso", 8), ("Estribillo", 8), ("Final", 4)), (("Intro", 4), ("Verso", 8), ("Estribillo", 8), ("Puente", 4), ("Estribillo", 8), ("Final", 4)),
          (("Verso", 8), ("Estribillo", 8), ("Verso", 8), ("Estribillo", 8), ("Final", 4)), (("Intro", 4), ("Verso", 8), ("Estribillo", 8), ("Verso", 8), ("Estribillo", 8), ("Final", 4)))
COLORS = {"drums": "#E86A8B", "bass": "#E8A33C", "piano": "#5AA8F0", "epiano": "#5FC4E8", "organ": "#C78BE8", "guitar": "#D98A5B", "synth": "#A98BF5", "strings": "#E07FB8",
          "flute": "#8FC96A", "marimba": "#D9BE55", "audio": "#46C08A"}
ICONS = {"drums": "canciones", "bass": "tono", "guitar": "tono", "piano": "piano", "epiano": "piano", "organ": "piano", "synth": "mandos", "audio": "voces"}


def color(t: dict) -> str:
    return COLORS["audio"] if t["kind"] == "audio" else COLORS.get(t.get("instrument"), COLORS["piano"])


def icon(t: dict) -> str:
    return ICONS["audio"] if t["kind"] == "audio" else ICONS.get(t.get("instrument"), "musica")


def draw(style: str, rng=None) -> dict:
    """Una canción de ese estilo, distinta cada vez: pulsos, tono, acordes, partes, instrumentos y la versión de cada ritmo. `begin` la escribe."""
    rng = rng or random.SystemRandom()
    _n, _w, (slow, fast), keys, verses, choruses, beats, basses, chords, extras = STYLES[style]
    chorus, (ins, how) = rng.choice(choruses), rng.choice(chords)
    beat, bass, extra = rng.choice(beats), rng.choice(basses), rng.choice([x for x in extras if x[0] != ins])
    return {"bpm": rng.randint(slow, fast), "key": rng.choice(keys), "sections": rng.choice(SHAPES), "verse": rng.choice([v for v in verses if v != chorus]), "chorus": chorus,
            "bridge": rng.choice([v for v in verses if v != chorus]), "drums": (beat, LP.vary(beat, rng)) if beat else None, "bass": (bass, LP.vary(bass, rng)),
            "chords": (ins, how, LP.vary(how, rng)), "extra": (extra[0], extra[1], LP.vary(extra[1], rng))}


TARGET = -18.0                                       # LUFS: todas empiezan igual de fuertes, y queda sitio para una voz
END = {"bass": [[[0, 16, 0, 104]]], "chords": [[[0, 16, "todas", 92]]]}


# con pocos instrumentos se toca más fuerte; el verso, más suave, para que el estribillo se note. Con batería y sin ella
FORCE = {True: {"Intro": 20, "Puente": 14, "Verso": -14}, False: {"Intro": -6, "Puente": -6, "Verso": -8}}


def _forced(made, by: int) -> list:
    return [[[s, n, w, min(127, max(1, v + by))] for s, n, w, v in bar] for bar in made]


START = {"drums": .9, "bass": .85}                     # el volumen con que entra una pista nueva; las demás, .7: varias juntas no llegan al tope


def level(doc: dict, pcm=None) -> bool:
    """Sube o baja todas las pistas a la vez hasta que el estribillo (sin él, la canción por cuatro sitios) suena a `TARGET`. Se mide de verdad:
    en torno a medio segundo. False = no suena nada."""
    from music.mix import Mixer
    from sound_core.levels import measure
    s = next((s for s in doc["sections"] if s["name"] == "Estribillo"), None)
    b, n = 4 * M.bar(doc), M.length(doc)
    spots = [(s["start"], s["start"] + min(s["len"], b))] if s else [(i, min(i + b, n)) for i in sorted({int(n * k / 4) // b * b for k in range(4)})]
    m, got = Mixer(doc, pcm), []
    for one, two in spots:
        a = M.at(doc, one)
        got.append(measure(lambda i, k, a=a: m.mix(a + i, k).astype(np.float32), M.at(doc, two) - a))
    lufs, peak = max((g[0] for g in got), default=-120), max((g[1] for g in got), default=-120)
    if lufs < -70:
        return False
    k = min(10 ** ((TARGET - lufs) / 20), 10 ** ((1.0 - peak) / 20), min(M.MAX_VOLUME / max(t["volume"], .01) for t in doc["tracks"]))
    for t in doc["tracks"]:
        t["volume"] = round(t["volume"] * k, 3)
    return True


def begin(doc: dict, song: dict | str) -> None:
    """Escribe en `doc`, que está vacía, una canción de `draw` (o una nueva de ese estilo)."""
    s = draw(song) if isinstance(song, str) else song
    O.set_song(doc, bpm=s["bpm"], key=s["key"])
    b, k, at, spans = M.bar(doc), H.key_of(s["key"]), 0, []
    for title, n in s["sections"]:
        O.set_section(doc, at * b, n * b, title)
        names = [H.name_of(c) for c in H.progression(k, s["chorus"] if title == "Estribillo" else s["bridge"] if title == "Puente" else s["verse"])]
        O.put_progression(doc, at * b, names * (n // 4))
        spans.append((title, at * b, n * b))
        at += n
    O.set_chord(doc, (at - 1) * b, b, H.name_of(k))                   # acaba en casa

    def track(instrument, loop, made, where, **kw):
        t = O.add_track(doc, instrument=instrument, name=Y.INSTRUMENTS[instrument].name, **kw)
        for title, a, ln in spans:
            if title in where:
                last = b if title == "Final" else 0
                by = FORCE[bool(s["drums"])].get(title, 0)
                p = O.add_loop(doc, t["id"], a, ln - last, loop, made=made if instrument == M.DRUMS else _forced(made, by))
                for n in p["notes"] if instrument == M.DRUMS else ():
                    n["vel"] = max(1, n["vel"] + by)
                if last and instrument == M.DRUMS:                    # y el último compás, un golpe y a dejarlo sonar
                    O.add_part(doc, t["id"], a + ln - b, b, [dict(at=0, len=LP.STEP, pitch=p, vel=v) for p, v in ((36, 112), (49, 88))])
                elif last:
                    O.add_loop(doc, t["id"], a + ln - b, b, "bass_root" if instrument == "bass" else "pad", made=END["bass" if instrument == "bass" else "chords"])
    if s["drums"]:
        track("drums", *s["drums"], ("Verso", "Estribillo", "Final"), volume=.9)
    track("bass", *s["bass"], ("Verso", "Estribillo", "Puente", "Final"), volume=.85)
    track(*s["chords"], [x for x, _n in s["sections"]], volume=.8, room=.15)
    track(*s["extra"], ("Estribillo",), volume=.7, pan=.2, room=.25)

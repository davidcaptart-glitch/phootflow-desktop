"""Empezar una canción, sin Qt: cinco puntos de partida hechos con los ritmos y acompañamientos propios (`loops`) y las progresiones de siempre
(`harmony`). Todo queda en pistas, trozos y notas normales. Y el color y el dibujo de cada instrumento, que son de la canción, no de la ventana."""
from __future__ import annotations

import music.harmony as H
import music.model as M
import music.ops as O

# clave → nombre, cómo es, pulsos, tono, acordes del verso y del estribillo, ritmo, bajo, (instrumento, cómo toca los acordes), (el del estribillo, cómo)
STYLES = {
    "pop": ("Pop", "Alegre y con ritmo", 116, "Do", (1, 5, 6, 4), (6, 4, 1, 5), "pop", "bass_beat", ("piano", "beats"), ("synth", "arp_up")),
    "ballad": ("Balada", "Despacio, para emocionar", 72, "Sol", (1, 6, 4, 5), (1, 5, 6, 4), "slow", "bass_root", ("piano", "arp_up"), ("strings", "pad")),
    "dance": ("Baile", "Para una fiesta", 124, "La m", (1, 6, 3, 7), (6, 7, 1, 1), "dance", "bass_jump", ("epiano", "offbeat"), ("synth", "arp_wave")),
    "urban": ("Urbano", "Con el bajo delante", 94, "Mi m", (1, 7, 6, -5), (1, 6, 3, 7), "urban", "bass_jump", ("epiano", "pad"), ("marimba", "arp_up")),
    "calm": ("Tranquila", "De fondo, sin batería", 84, "Re", (1, 4, 1, 5), (6, 4, 1, 5), "", "bass_root", ("guitar", "arp_up"), ("strings", "pad"))}
SECTIONS = (("Intro", 4), ("Verso", 8), ("Estribillo", 8), ("Final", 4))
COLORS = {"drums": "#E86A8B", "bass": "#E8A33C", "piano": "#5AA8F0", "epiano": "#5FC4E8", "organ": "#C78BE8", "guitar": "#D98A5B", "synth": "#A98BF5", "strings": "#E07FB8",
          "flute": "#8FC96A", "marimba": "#D9BE55", "audio": "#46C08A"}
ICONS = {"drums": "canciones", "bass": "tono", "guitar": "tono", "piano": "piano", "epiano": "piano", "organ": "piano", "synth": "mandos", "audio": "voces"}


def color(t: dict) -> str:
    return COLORS["audio"] if t["kind"] == "audio" else COLORS.get(t.get("instrument"), COLORS["piano"])


def icon(t: dict) -> str:
    return ICONS["audio"] if t["kind"] == "audio" else ICONS.get(t.get("instrument"), "musica")


def begin(doc: dict, style: str) -> None:
    """Una canción de 24 compases en `doc`, que está vacía."""
    name, _w, bpm, key, verse, chorus, beat, bass, (chords, how), (extra, how2) = STYLES[style]
    O.set_song(doc, bpm=bpm, key=key)
    b, k, at, spans = M.bar(doc), H.key_of(key), 0, []
    for title, n in SECTIONS:
        O.set_section(doc, at * b, n * b, title)
        names = [H.name_of(c) for c in H.progression(k, chorus if title == "Estribillo" else verse)]
        O.put_progression(doc, at * b, names * (n // 4))
        spans.append((title, at * b, n * b))
        at += n
    import music.synth as Y

    def track(instrument, loop, where, **kw):
        t = O.add_track(doc, instrument=instrument, name=Y.INSTRUMENTS[instrument].name, **kw)
        for title, a, ln in spans:
            if title in where:
                O.add_loop(doc, t["id"], a, ln, loop)
    if beat:
        track("drums", beat, ("Verso", "Estribillo", "Final"), volume=.9)
    track("bass", bass, ("Verso", "Estribillo", "Final"), volume=.85)
    track(chords, how, [s for s, _n in SECTIONS], volume=.8, room=.15)
    track(extra, how2, ("Estribillo",), volume=.55, pan=.2, room=.25)

"""COMPOSE: qué hace cada acción del registro común (`actions/music.py`) y su historial para la tira «Historial» y las recetas de Academy.

`attach(view)` (al final de `ComposeView.__init__`) solo enlaza si está encendido en el programa."""
from __future__ import annotations

import music.model as M
import music.ops as O
from actions import bind as AB
from actions import registry as R
from video_actions import RecipeHistory as _History

EMPTY = "Aún no hay canción: elige cómo empezar."


def handlers(v) -> dict:
    from actions import music as AM

    def need(fn):
        return lambda: fn() if v.has() else v.say(EMPTY)

    def page(key):
        return need(lambda: v.show_page(key) if v.bt[key].isEnabled() else v.say("Elige antes una pista de notas."))

    def fresh(style):
        def go():
            if v.has():
                v.new_doc()
            if not v.has():
                v.begin(style)
        return go
    h = {
        "file.new": v.new_doc, **{"start." + k: fresh(k) for k, _n in AM.STYLES}, "file.rename": v.rename, "file.add": v.from_disk, "file.save": v.save, "file.export": v.export,
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.duplicate": need(v.duplicate), "edit.split": need(v.split), "edit.remove": need(v.remove),
        **{"track." + k: (lambda k=k: v.new_track(k)) for k, _n in AM.INSTRUMENTS},
        "notes.all": need(v.all_notes), "notes.up": need(lambda: v.move_notes(0, 1)), "notes.down": need(lambda: v.move_notes(0, -1)),
        "notes.octave_up": need(lambda: v.move_notes(0, 12)), "notes.octave_down": need(lambda: v.move_notes(0, -12)), "notes.square": need(v.square),
        **{"grid." + k: (lambda k=k: v.set_grid(k)) for k, _n in AM.GRIDS}, "tool.pick": need(lambda: v.pick_tool("pick")), "tool.pencil": need(lambda: v.pick_tool("pencil")),
        **{"panel." + k: page(k) for k, _n, _w in AM.PANELS}, "part.song": need(lambda: v.go_part("song")), "part.mix": need(lambda: v.go_part("mix")),
        "part.before": need(lambda: v.move_section(-1)), "part.after": need(lambda: v.move_section(1)), "part.repeat": need(v.repeat_section), "part.cut": need(v.cut_section),
        "chords.follow": need(lambda: v.follow_chords() if O.behind(v.doc) else v.say("Los acompañamientos ya siguen los acordes de ahora.")),
        "song.up": need(lambda: v.act("Subir la canción", O.transpose, 1)), "song.down": need(lambda: v.act("Bajar la canción", O.transpose, -1)),
        "view.play": v.play_or_stop, "view.loop": v.toggle_loop, "view.click": v.toggle_click, "play.take": v.toggle_take,
        "view.previous": need(lambda: v.step(-1)), "view.next": need(lambda: v.step(1)), "view.start": lambda: v.seek(0), "view.end": lambda: v.seek(M.length(v.doc)), "view.fit": v.tl.fit,
    }
    return {"music." + k: f for k, f in h.items()}


class RecipeHistory(_History):
    """El de VIDEO, con las canciones."""
    M, WHAT = M, "la canción"

    def thumbnail(self):
        from history import thumbs as HT
        from music import cover
        im = cover.of_doc(self.view.doc, 360)
        return HT.png(im) if im is not None else None


def attach(view) -> None:
    import video_shell
    if video_shell.has("music"):
        R.load_builtin()
        AB.bind("music", handlers(view), history=RecipeHistory(view))

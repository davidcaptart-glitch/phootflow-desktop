"""MOTION: qué hace cada acción del registro común (`actions/motion.py`) y su historial para la tira «Historial» y las recetas de Academy.

`attach(view)` (al final de `MotionView.__init__`) solo enlaza si está encendido en el programa; `python -m motion` va sin nada de esto."""
from __future__ import annotations

import motion.model as M
import motion.ops as O
from actions import bind as AB
from actions import registry as R
from video_actions import RecipeHistory as _History

EMPTY = "Aún no hay nada: añade un texto, una forma o una foto."
PICK = "Elige antes una capa que no esté bloqueada."


def handlers(v) -> dict:
    from actions import motion as AM

    def need(fn):
        return lambda: fn() if v.has() else v.say(EMPTY)

    def page(key):
        return need(lambda: v.show_page(key) if v.bt[key].isEnabled() else v.say(PICK))

    def move(when, kind):
        def go():
            if not v.bt["move"].isEnabled():
                return v.say(PICK)
            if kind == "letters" and v._kind() != "text":
                return v.say("Letra a letra es solo para textos.")
            v.moment = when
            v.set_move(kind)
            return v.show_page("move")
        return need(go)

    def size(k):
        return lambda: v.act("Medida", O.set_size, *M.FORMATS[k])
    h = {
        "file.new": v.new_doc, "file.rename": v.rename, "file.add": v.from_disk, "file.save": v.save, "file.export": v.export, "file.to_editor": need(v.to_editor),
        **{"export." + k: need(lambda k=k: v.export_as(k)) for k, _n, _w in AM.EXPORTS},
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.duplicate": need(v.duplicate), "edit.group": need(v.group), "edit.ungroup": need(v.ungroup),
        "edit.remove": need(lambda: v.act("Quitar", O.remove, list(v.tl.sel)) if v.tl.sel else v.say(PICK)),
        "text.add": v.new_text, **{"shape." + k: (lambda k=k: v.new_shape(k)) for k, _n in AM.SHAPES},
        **{f"{w}.{k}": move(w, k) for w, _n, _b in AM.WHEN for k, _t, _a in AM.MOVES}, **{f"{w}.none": move(w, "") for w, _n, _b in AM.WHEN},
        "bg.clear": lambda: v.act("Fondo transparente", O.set_background, ""), **{"format." + k: size(x) for k, x, _n, _w in AM.FORMATS},
        **{"panel." + k: page(k) for k, _n, _w in AM.PANELS},
        "view.play": need(v.player.toggle), "view.previous": need(lambda: v.step(-1)), "view.next": need(lambda: v.step(1)),
        "view.start": lambda: v.player.seek(0), "view.end": lambda: v.player.seek(v.player.last()), "view.full": need(lambda: v.full_screen()), "view.fit": v.tl.fit,
    }
    return {"motion." + k: f for k, f in h.items()}


class RecipeHistory(_History):
    """El de VIDEO, con las animaciones."""
    M, WHAT = M, "la animación"

    def thumbnail(self):
        from history import thumbs as HT
        from motion import cover
        im = cover.of_doc(self.view.doc, 360, self.view.painter)
        return HT.png(im) if im is not None else None


def attach(view) -> None:
    import video_shell
    if video_shell.on():
        R.load_builtin()
        AB.bind("motion", handlers(view), history=RecipeHistory(view))

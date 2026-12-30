"""VIDEO: qué hace cada acción del registro común (`actions/video.py`) y el historial para la tira «Historial» y las recetas de Academy.

`attach(view)` (al final de `VideoView.__init__`) solo enlaza si VIDEO está encendido en el programa; `python -m video` va sin nada de esto."""
from __future__ import annotations

import json

import sound_core.clean as SC
import video.model as M
import video.ops as O
from actions import bind as AB
from actions import registry as R

EMPTY = "Aún no hay vídeo: añade fotos o vídeos."
NO_TALK = "Elige primero las cámaras y los micrófonos de la charla."
WHY = {"split": "Pon el cursor dentro de un trozo para partirlo.", "remove": "Elige antes lo que quieres quitar.",
       "clip": "Elige antes un trozo.", "step": "Elige un trozo que tenga otro delante.", "color": "Elige antes una foto o un vídeo.",
       "sound": "Elige antes un trozo con sonido o la música.", "clean": "Elige antes la voz o el sonido que quieres limpiar."}


def handlers(v) -> dict:
    from actions import video as AV

    def need(fn):
        return lambda: fn() if v.has() else v.say(NO_TALK if v.part == "pod" else EMPTY)

    def talk(fn):
        return lambda: (v.set_part("pod"), fn() if v.pod.has() and v.pod.work is None else v.say(NO_TALK))[1]

    def press(key):                                        # si ahora no se puede, se dice qué falta en vez de callar
        return need(lambda: v.press(key) if v.bt[key].isEnabled() else v.say(WHY[key]))

    def join():
        if v.can_join():
            v.press("join")
        else:
            v.say("Elige un trozo que se haya partido del siguiente.")

    def step(kind):
        if not v.bt["step"].isEnabled():
            return v.say(WHY["step"])
        return v.act("Paso", O.set_transition, v.tl.sel, kind)

    def page(key):
        return need(lambda: v.show_page(key) if v.bt[key].isEnabled() else v.say(WHY[key]))

    def clean(fn):
        def go():
            v.show_page("clean")
            fn()
        return need(lambda: go() if v.bt["clean"].isEnabled() else v.say(WHY["clean"]))
    h = {
        "file.new": v.new_doc, "file.rename": v.rename, "file.add": lambda: v.press("add"), "file.music": lambda: v.press("music"),
        "file.motion": lambda: motion(v), "clip.motion": need(lambda: v.edit_motion(v.tl.sel) if v.picked()[0] == "motion" else v.say("Elige antes una animación.")),
        "file.session": v.session_menu, "file.library": v.make_from_library, "file.save": v.save, "file.export": v.export, "file.export_edit": v.export_edit,
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.split": press("split"), "edit.join": need(join), "edit.remove": press("remove"),
        "text.add": lambda: (v.tl.choose(""), v.press("text")),
        "view.play": need(v.player.toggle), "view.previous": need(lambda: v.step(-1)), "view.next": need(lambda: v.step(1)),
        "view.start": lambda: v.player.seek(0), "view.end": lambda: v.player.seek(M.duration(v.seen)), "view.full": need(lambda: v.full_screen()),
        "view.zoom_in": lambda: v.line_now().zoom(1.4), "view.zoom_out": lambda: v.line_now().zoom(1 / 1.4), "view.fit": lambda: v.line_now().fit(),
        **{"step." + k: need(lambda x=x: step(x)) for k, x, _n, _w in AV.STEPS},
        **{"format." + k: (lambda x=x: v.act("Formato", O.set_format, x)) for k, x, _n, _w in AV.FORMATS},
        **{"panel." + k: page(k) for k, _n, _w in AV.PANELS}, "panel.record": lambda: v.show_page("record"),
        "sound.fix": clean(lambda: v.act("Arreglar la voz", O.set_clean, [v.tl.sel], **SC.FIX)),
        "sound.even": clean(lambda: v.sound.alike() if v.sound.b_alike.isEnabled() else v.say("Hace falta más de un trozo para igualarlos.")),
        **{"level." + k: need(lambda x=x: v.act("Nivel final", O.set_final, x)) for k, x, _n in AV.LEVELS},
        "podcast.setup": lambda: (v.set_part("pod"), v.pod.setup()), "podcast.accept": talk(lambda: v.pod.accept()), "podcast.accept_all": talk(lambda: v.pod.accept_all()),
        "podcast.propose": talk(lambda: v.pod.propose()), "podcast.quiet": talk(lambda: v.pod.strike(None)), "podcast.build": talk(lambda: v.pod.to_editor()),
    }
    return {"video." + k: f for k, f in h.items()}


def motion(v) -> None:
    """Las animaciones guardadas en MOTION, para poner una encima del vídeo."""
    from PySide6.QtWidgets import QMenu
    m = QMenu(v)
    v.fill_motion(m)
    m.exec(v.cursor().pos())


class RecipeHistory:
    """El historial de VIDEO para `actions.bind` y `history.live`: el montaje como JSON, sin la hora en que se guardó."""

    def __init__(self, view):
        self.view = view
        self.known: set = set()

    M, WHAT = M, "el vídeo"                                # MOTION usa este mismo con lo suyo (`motion_actions`)

    @classmethod
    def state_of_doc(cls, doc: dict) -> dict:
        return {k: x for k, x in M.to_json(cls.M.normalize(doc)).items() if k != "modified"}      # siempre escrito igual (100 y 100.0)

    def token(self):
        v = self.view
        d, h = v.doc, v.ed.history
        if v.fresh and d["id"] not in self.known and not (h.undo_stack or h.redo_stack):
            return None                                    # uno vacío que nadie ha tocado no es un trabajo
        self.known.add(d["id"])
        return d["id"], json.dumps(self.state_of_doc(d), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def _doc(self, state: dict) -> dict:
        return self.M.normalize({**json.loads(json.dumps(state)), "modified": self.view.doc["modified"]})

    def rollback(self, token) -> bool:
        v = self.view
        if not token or token[0] != v.doc["id"]:
            return False
        if token != self.token():
            new = self._doc(json.loads(token[1]))
            v.act("Deshacer la receta", lambda d: (d.clear(), d.update(new)))
        return True

    def describe(self) -> str:
        return f"{self.WHAT} «{self.view.doc['name']}»"

    def hist_before(self):
        st = self.view.ed.history.undo_stack
        return self.state_of_doc(json.loads(st[-1][1])) if st else None

    def hist_restore(self, state) -> bool:
        v = self.view
        if not isinstance(state, dict) or state.get("id") != v.doc["id"]:
            return False
        v.put_back(self._doc(state))
        return True

    def thumbnail(self):
        """La imagen que se ve, si ya es la del montaje de ahora: se pinta en otro hilo. Si no, `late_thumb` cuando llegue."""
        from history import thumbs as HT
        v = self.view
        if v.fresh or v.im is None or v.im_of is not v.seen:
            v.want_thumb = not v.fresh
            return None
        return HT.png(v.im)


def late_thumb(view) -> None:
    from history import live as HL
    from history import store as HS
    tr = HL.tracker("video")
    h = AB.history("video")
    if tr is None or getattr(h, "view", None) is not view:
        return
    fid, tok = tr.current()
    if fid is not None:
        tr._thumb_for(fid, HS.sha(HS.canon(json.loads(tok[-1]))))


def attach(view) -> None:
    import video_shell
    if video_shell.on():
        R.load_builtin()
        AB.bind("video", handlers(view), history=RecipeHistory(view))

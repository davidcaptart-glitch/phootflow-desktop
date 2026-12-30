"""CINEMATICS y ENGINEERING: qué hace cada acción del registro común (`actions/cinematics.py`) y su historial para la tira «Historial» y las recetas de Academy."""
from __future__ import annotations

import cinematics.model as M
import cinematics.ops as O
from actions import bind as AB
from actions import registry as R
import video_shell as VS
from video_actions import RecipeHistory as _History

NO_MECH = "Aquí no hay ningún mecanismo: trae un ensamblaje de Forms con sus uniones."
NO_MOTOR = "Pon antes un motor: los choques se buscan al moverse."
EMPTY = "Aún no hay nada: trae algo que rodar."


def handlers(v) -> dict:
    from actions import cinematics as AC

    def need(fn):
        return lambda: fn() if v.doc["shots"] else v.say(EMPTY)

    def size(k):
        return lambda: v.act("Medida", O.set_format, *M.FORMATS[k])
    h = {
        "file.new": v.new_doc, "file.rename": v.rename, "file.save": v.save, "file.export": v.export,
        **{"bring." + k: (lambda k=k: v.bring(k)) for k, _n, _w in AC.SOURCES}, "bring.file": v.from_disk,
        **({"file.to_video": need(lambda: v.show_page("video"))} if VS.has("video") else {}),
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.remove": v.remove, "shot.add": v.add_shot, "shot.duplicate": need(v.duplicate),
        **{"camera." + k: need(lambda k=k: v.set_move(k)) for k, _n, _w in AC.MOVES}, "camera.key": need(v.add_key),
        **{"anim." + k: need(lambda k=k: v.set_anim(k)) for k, _n, _w in AC.ANIMS}, "anim.point": need(v.add_point), "anim.none": need(v.remove_anim),
        "light.on": need(lambda: v.light_at(True)), "light.off": need(lambda: v.light_at(False)),
        **{"format." + k: size(x) for k, x, _n, _w in AC.FORMATS}, **{"panel." + k: need(lambda k=k: v.show_page(k)) for k, _n, _w in AC.PANELS},
        "view.through": need(lambda: v.set_through(not v.stage.through)), "view.frame_all": v.see_all, "view.play": need(v.player.toggle),
        "view.previous": need(lambda: v.step(-1)), "view.next": need(lambda: v.step(1)), "view.start": lambda: v.player.seek(0),
        "view.end": lambda: v.player.seek(v.player.last()), "view.full": need(lambda: v.full_screen()),
    }
    if v.MECH:
        def mech(k):
            return lambda: v.show_page(k) if v.doc["mechs"] else v.say(NO_MECH)
        h = {**h, "motor.add": need(v.add_motor), "motor.none": need(v.remove_motor), **{"panel." + k: need(mech(k)) for k, _n, _w in AC.MECH}, "panel.scene": need(lambda: v.show_page("scene")),
             "panel.clash": need(lambda: v.show_page("clash") if v.bt["clash"].isEnabled() else v.say(NO_MECH if not v.doc["mechs"] else NO_MOTOR))}
        mine = {a.id for a in AC.ENGINEERING}
        return {k: f for k, f in (("engineering." + k, f) for k, f in h.items()) if k in mine}
    def there(fn):
        """Lo de Animate, en Animate."""
        return need(lambda: (v.go_part("animate"), fn()))
    h.update({"part." + k: (lambda k=k: v.go_part(k)) for k in ("cinema", "animate")})
    h.update({"panel." + k: there(lambda k=k: v.show_page(k)) for k, _n, _w in AC.ANIMATE})
    h.update({p + k: there(lambda k=k: v.set_moves(k)) for p, ks in (("figure.", AC.FIGURES), ("loop.", AC.LOOPS)) for k, _n in ks})
    h.update({"rig.add": there(v.add_rig), "rig.none": there(v.drop_rig), "pose.flip": there(v.flip_pose), "pose.key": there(v.hold_pose), "pose.copy": there(v.copy_pose),
              "pose.paste": there(v.paste_pose), "pose.clear": there(v.clear_pose), "pose.previous": there(lambda: v.go_pose(-1)), "pose.next": there(lambda: v.go_pose(1))})
    return {"cinematics." + k: f for k, f in h.items()}


class RecipeHistory(_History):
    """El de VIDEO, con los rodajes."""
    M, WHAT = M, "el rodaje"

    def file_key(self) -> str:
        """La de cuando era un módulo, y la misma en los dos espacios: el historial de un proyecto es uno."""
        return "cinematics:" + self.view.doc["id"]

    def thumbnail(self):
        from history import thumbs as HT
        im = None if self.view.fresh else self.view.im
        return HT.png(im) if im is not None else None


def attach(view) -> None:
    import cinematics_shell
    if cinematics_shell.on():
        R.load_builtin()
        AB.bind("ws:" + view.MODULE, handlers(view), history=RecipeHistory(view))

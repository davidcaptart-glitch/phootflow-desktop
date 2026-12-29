"""FORMS: qué hace cada acción del registro común (`actions/forms.py`) y el historial para la tira «Historial» y las recetas de
Academy. Sin motor (`view.why`), ninguna hace nada en la pieza: la ventana enseña por qué."""
from __future__ import annotations

import json

from PySide6.QtWidgets import QMessageBox

import forms_colors_ui as CUI
import forms_prefs as FPR
import forms_sketch_card as SK
from actions import bind as AB
from actions import registry as R
from render3d import nav as NV


def handlers(v) -> dict:
    from actions import forms as AF
    from render_actions import nav_handlers
    ui = v.ui
    h = {
        "file.new": v.new_doc, "file.open": v.open_dialog, "file.rename": v.rename, "file.save_version": lambda: v.save_now(True), "file.save_as": v.save_as,
        "file.import": v.import_dialog, "file.vector": v.bring_vector, "file.export": v.export_dialog, "file.to_render": v.to_render, "file.to_sculpt": v.to_sculpt, "file.to_print": v.to_print,
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.delete": lambda: v.delete(v.sel or v.chosen_ops()), "piece.color": lambda: v.set_tool("bucket"), "piece.group": lambda: CUI.make_group(v), "piece.material": v.pick_material, "view.materials": lambda: v.show_materials(not v.materials_on),
        "piece.sizes": v.sizes_dialog,
        "sheet.to_vector": ui.sheet.send_vector, "sheet.save_dxf": ui.sheet.save_dxf,
    }
    for tool, (aid, *_rest) in AF.TOOLS.items():
        h[aid] = lambda t=tool: ui._press(t)
    for tool, (aid, *_rest) in AF.WELD.items():
        h[aid] = lambda t=tool: v.set_tool(t) if ui.weld.on else ui.say("Eso es de una pieza soldada: ábrela, o créala en el menú del nombre")
    for k, (aid, *_rest) in AF.SKETCH.items():
        h[aid] = (lambda k=k: v.set_tool(k)) if k in SK.TOUCH else getattr(v, k)
    for k, _n in AF.RULES:
        h["sketch.rule_" + k] = lambda k=k: v.sketch_constrain(k)
    for k, _n in AF.STYLES:
        h["view.style_" + k] = lambda k=k: ui.set_style(k)
    spin = h["edit.rotate"]
    h["edit.rotate"] = lambda: v.flip_lines() or spin()          # Q al dibujar o con un croquis elegido: de la pieza o auxiliar
    h["view.helpers"] = lambda: v.see_helpers(not FPR.helpers())
    h = {"forms." + k: f for k, f in h.items()}
    nav = nav_handlers("forms", v.v, v.set_tool, ui._views, ui.fit, ui.say)
    h.update({k: f for k, f in nav.items() if k.removeprefix("forms.") in AF.COMMON})
    h["forms.view.magnet"] = ui.flip_magnet
    straight = h["forms.views.normal"]
    h["forms.views.normal"] = lambda: v.sketch_front() or straight()          # con un croquis abierto, su plano

    h.update({"forms.asm.edit": lambda: ui.say("Eso es de un ensamblaje: abre uno, o créalo en el menú del nombre"),
              "forms.asm.project": lambda: v.set_tool("project"),
              "forms.asm.finish": lambda: v.inside.finish() if v.inside else ui.say("No estás editando ninguna pieza dentro de un ensamblaje"),
              "forms.asm.cancel_edit": lambda: v.inside.cancel() if v.inside else ui.say("No estás editando ninguna pieza dentro de un ensamblaje")})
    host = {"forms.file.new", "forms.file.new_weld", "forms.file.open", "forms.file.new_assembly", "forms.file.back_to_piece"}
    h.update({"forms.file.new_weld": v.new_weld, "forms.file.new_assembly": v.new_assembly, "forms.file.new_assembly_with": v.new_assembly_with, "forms.file.back_to_piece": v.leave_assembly})
    for aid, *_rest in AF.ASSEMBLY.values():
        h["forms." + aid] = lambda: ui.say("Eso es de un ensamblaje: abre uno, o créalo en el menú del nombre")

    def able(aid, fn):
        """Sin motor, la pantalla ya lo dice. Con un ensamblaje delante, lo mismo pero en él."""
        def go():
            if v.why:
                return None
            if v.inside is not None and (aid in host or aid in OUTSIDE):
                return v.inside.tell()
            if v.asm is None or aid in host:
                return fn()
            do = assembly_handlers(v.asm).get(aid)
            return do() if do else v.asm.ui.say("Eso es de una pieza: ábrela en FORMS para cambiarla")
        return go
    h = {k: able(k, f) for k, f in h.items()}
    h["forms.window.help"] = lambda: show_help(v)
    return h


OUTSIDE = {"forms.file.rename", "forms.file.save_as", "forms.file.to_render", "forms.file.to_print", "forms.file.to_sculpt"}      # lo que no va mientras se edita dentro


def assembly_handlers(a) -> dict:
    """Lo que hace cada acción en un ensamblaje abierto."""
    from actions import forms as AF
    from render_actions import nav_handlers
    ui = a.ui
    h = {k: f for k, f in nav_handlers("forms", a.v, a.set_tool, ui._views, ui.fit, ui.say).items() if k.removeprefix("forms.") in AF.COMMON}
    h.update({"forms." + k: f for k, f in {
        "file.rename": a.rename, "file.save_version": lambda: a.save_now(True), "file.save_as": a.save_as, "file.export": a.export_dialog, "file.to_render": a.to_render, "file.to_print": a.to_print, "file.to_sculpt": a.to_sculpt, "file.import": ui.adder.file, "edit.undo": a.undo, "edit.redo": a.redo,
        "edit.delete": a.remove, "edit.move": lambda: ui._press("move"), "edit.rotate": lambda: ui._press("rotate"), "view.magnet": ui.flip_magnet}.items()})
    h["forms.asm.edit"] = a.edit_here
    for k, (aid, *_rest) in AF.ASSEMBLY.items():
        h["forms." + aid] = lambda k=k: a.set_tool(k)
    for k, _n in AF.STYLES:
        h["forms.view.style_" + k] = lambda k=k: ui.set_style(k)
    return h


def show_help(v) -> None:
    rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td>{n}</td></tr>" for n, k in AB.help_rows(["forms"]))
    b = QMessageBox(QMessageBox.NoIcon, "Atajos de FORMS", "<p>Mientras dibujas o empujas, escribe la medida y pulsa Intro. " + NV.HELP + "</p><p>El "
                    f"botón izquierdo elige y dibuja.</p><table>{rows}</table>", QMessageBox.Ok, v)
    b.open()


def _entries(menu, ids) -> list:
    out = []
    for aid in ids:
        if not aid:
            out.append(menu.addSeparator())
            continue
        keys = AB.display_keys(AB.keys_for("forms." + aid)[:1])
        out.append(menu.addAction(R.get("forms." + aid).name + (f"\t{keys}" if keys else ""), lambda aid=aid: AB.run("forms." + aid, external=False)))
    return out


FILE = ("file.new", "file.new_weld", "file.new_assembly", "file.new_assembly_with", "file.open", "file.rename", None, "file.save_version", "file.save_as", "file.export", None, "file.import", "file.vector", "file.to_render", "file.to_print", "file.to_sculpt", None, "edit.undo", "edit.redo")


def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú del Shell en FORMS: la pieza, lo que se trae y lo que se saca. Sin motor no hay nada que ofrecer."""
    return [] if v.why else _entries(menu, FILE)


def fill_window_menu(v, menu) -> list:
    return _entries(menu, ("window.help",) if v.why else
                    ("views.grid4", None, "view.style_tech", "view.style_shaded", "view.style_wire", "view.style_xray", None, "window.help"))


class RecipeHistory:
    """El historial de FORMS para `actions.bind` y `history.live`: la receta entera. Volver a un estado cambia la receta al
    momento y rehace el sólido en su hilo."""

    def __init__(self, view):
        self.view = view

    def token(self):
        v = self.view.front
        if v.fresh or self.view.inside:
            return None                                       # una pieza sin tocar no deja rastro
        d = v.s.doc
        return d["id"], json.dumps(d, sort_keys=True, separators=(",", ":"), default=str)

    def rollback(self, token) -> bool:
        v = self.view.front
        if not token or token[0] != v.s.doc["id"]:
            return False
        return token == self.token() or v.put_doc(json.loads(token[1]), "Deshacer la receta")

    def describe(self) -> str:
        return f"{'el ensamblaje' if self.view.asm else 'la pieza'} «{self.view.front.s.doc['name']}»"

    def hist_before(self):
        u = None if self.view.inside else self.view.front.s._undo
        return json.loads(json.dumps(u[-1][1])) if u else None

    def hist_restore(self, state) -> bool:
        v = self.view.front
        if not isinstance(state, dict) or state.get("id") != v.s.doc["id"]:
            return False
        return v.put_doc(json.loads(json.dumps(state)), "")

    def thumbnail(self):
        from history import thumbs as HT
        v = self.view.front
        w = v.v
        if not w.isVisible() or w.width() < 8 or v.busy or v.s.shown is None:
            return None
        try:
            return HT.png(w.grab_image(HT.SIDE / max(w.width(), w.height())))
        except Exception:  # noqa: BLE001 — sin miniatura, el paso se guarda igual
            return None


def attach(view) -> None:
    R.load_builtin()
    AB.bind("forms", handlers(view), history=RecipeHistory(view))
    view.shortcuts = AB.install_shortcuts(view, "forms") + NV.install(view.v, "forms")

"""Efectos de texto y de foto, generadores, quitar fondo, vectorizar, exportar y páginas de GraphicsView.

Sale de graphics.py (G12): `GraphicsView` hereda de `ToolsMixin`, así que los métodos siguen siendo suyos con
el mismo nombre."""
from __future__ import annotations

import copy
import json
import math
import os
import threading
import time

import numpy as np
from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QIcon, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QTransform)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                               QGraphicsItem, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMenuBar, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QTabWidget, QToolButton,
                               QVBoxLayout,
                               QWidget, QWidgetAction)

import actions.bind as AB
import engine as E
import export_formats as EF
import fx_engine as FX
import fx_ui as FXU
import graphics_engine as G
import graphics_history as GH
import graphics_textfx as TFX
import icons as I
import theme as T
import ui as PUI
from graphics_style import (  # noqa: F401
    _btn,
)
from graphics_dialogs import (  # noqa: F401
    BackgroundDialog,
    EXPORT_FORMATS,
    ExportDialog,
    VectorizeDialog,
)
from textos import claro, coma
import sistema


class ToolsMixin:
    """Métodos de GraphicsView (necesitan su estado: self.d, self.canvas, self.props…)."""

    def show_text_effects(self):
        """Barra contextual «Efectos»: Propiedades, bajando hasta la rejilla de efectos del texto."""
        self.right_tabs.setCurrentIndex(0)

        def go():
            try:
                self.props.activate()   # sin esto el título aún está en y = 0 (panel recién hecho)
                a = self._fx_anchor
                self.props_area.verticalScrollBar().setValue(max(0, a.mapTo(self.props_host, a.rect().topLeft()).y()
                                                                 - 8))
            except (AttributeError, RuntimeError):   # sin texto seleccionado o panel ya rehecho
                pass
        QTimer.singleShot(60, go)

    def outline_text(self):
        sel = [e for e in self.selected() if e["type"] == "text"]
        if not sel:
            self.saved_lbl.setText("Elige antes un texto")
            return
        out = []
        for e in sel:
            v = G.outline_text_el(e)
            i = self.d["elements"].index(e)
            self.d["elements"][i] = v
            out.append(v["id"])
        self.rebuild(select=out)
        self.commit()

    # ---------------------------------------------------------- fotos: fondo y vectorizado
    def _sel_image(self):
        sel = self.selected()
        if len(sel) == 1 and sel[0]["type"] == "image" and sel[0].get("path"):
            return sel[0]
        return None

    # ---------------------------------------------------------- efectos «de plugin» (fx_engine)
    def _adjust_props(self, el):
        """Recortar, voltear y ajustes rápidos (brillo, contraste, saturación, calidez, viñeta) de una foto."""
        r = QHBoxLayout()
        for txt, fn, tip in (("Recortar", lambda: self.start_crop(el), "También con doble clic en la foto"),
                             ("⇋ Voltear", lambda: self.set_prop(el, "flip_x", not el.get("flip_x")),
                              "Voltear en horizontal"),
                             ("⇵", lambda: self.set_prop(el, "flip_y", not el.get("flip_y")),
                              "Voltear en vertical")):
            b = _btn(txt, "", tip, fn)
            r.addWidget(b)
        self.props.addLayout(r)
        adj = dict(el.get("adj") or {})
        sliders = {}

        def upd(*_):
            vals = {k: sl.value() for k, sl in sliders.items() if sl.value()}
            self.set_prop(el, "adj", vals or None)
        for k, lab in G.ADJUST.items():
            sl = QSlider(Qt.Horizontal)
            sl.setRange(0 if k == "vignette" else -100, 100)
            sl.setValue(int(adj.get(k, 0)))
            sl.sliderReleased.connect(upd)
            sl.valueChanged.connect(lambda _v, sl=sl: None if sl.isSliderDown() else upd())
            sl.setToolTip("Doble clic en la etiqueta: a 0")
            sliders[k] = sl
            self._row(lab, sl)
        rs = _btn("Quitar ajustes", "small", "", lambda: (self.set_prop(el, "adj", None), self.build_props()))
        self.props.addWidget(rs)

    def _fx_image_props(self, el):
        """Filtro artístico (acuarela, óleo, cómic…) y borde artístico (rasgado, grunge…) de una foto."""
        art = el.get("art") or {}
        ac = QComboBox()
        ac.addItem("Ninguno", "")
        for k, txt in FX.ARTISTIC.items():
            ac.addItem(txt, k)
        ac.setCurrentIndex(max(0, ac.findData(art.get("kind", ""))))
        ai, ad = QSlider(Qt.Horizontal), QSlider(Qt.Horizontal)
        for sl, v in ((ai, art.get("amount", 100)), (ad, art.get("detail", 50))):
            sl.setRange(0, 100)
            sl.setValue(int(v))

        def set_art(*_):
            k = ac.currentData()
            self.set_prop(el, "art", {"kind": k, "amount": ai.value(), "detail": ad.value()} if k else None)

        ac.currentIndexChanged.connect(set_art)
        for sl in (ai, ad):
            sl.sliderReleased.connect(set_art)
            sl.valueChanged.connect(lambda _v, sl=sl: None if sl.isSliderDown() else set_art())
        ac.setToolTip("Convierte la foto en pintura: acuarela, óleo, cómic, tinta, lápiz o pop art")
        self._row("Artístico", ac)
        self._row("Intensidad", ai)
        self._row("Detalle", ad)
        edge = el.get("edge") or {}
        ec = QComboBox()
        ec.addItem("Ninguno", "")
        for k, txt in FX.EDGES.items():
            ec.addItem(txt, k)
        ec.setCurrentIndex(max(0, ec.findData(edge.get("kind", ""))))
        ea = QSlider(Qt.Horizontal)
        ea.setRange(0, 100)
        ea.setValue(int(edge.get("amount", 50)))

        def set_edge(*_):
            k = ec.currentData()
            self.set_prop(el, "edge", {"kind": k, "amount": ea.value(), "seed": int(edge.get("seed", 1))}
                          if k else None)

        ec.currentIndexChanged.connect(set_edge)
        ea.sliderReleased.connect(set_edge)
        ea.valueChanged.connect(lambda _v: None if ea.isSliderDown() else set_edge())
        self._row("Borde", ec)
        self._row("Cantidad", ea)

    def upscale_image(self):
        """Amplía la foto seleccionada ×2/×3/×4 (Real-ESRGAN) y la cambia por la ampliada (el original no se toca;
        «Volver a la original» la recupera)."""
        el = self._sel_image()
        if el is None:
            QMessageBox.information(self, "Ampliar con IA", "Selecciona una foto.")
            return
        FX.configure(os.path.join(self.cfg_dir, "modelos"))
        src = el["path"]
        w0, h0 = self.canvas.cache.full_size(src)
        if not w0:
            QMessageBox.warning(self, "Ampliar con IA", "No se pudo abrir la foto.")
            return

        def load():
            a = G.load_rgb(src, 0, bool(el.get("as_camera")))
            return None if a is None else a.astype(np.float32) / 255

        dlg = FXU.UpscaleDialog(self, load, (w0, h0))
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            return
        res = dlg.result
        stem = os.path.splitext(os.path.basename(el.get("orig") or src))[0] + f"_x{dlg.factor:g}"
        alpha = res.shape[2] == 4
        path = FXU.unique_path(os.path.join(self.ddir, "ampliadas"), stem, "png" if alpha else "jpg")
        try:
            from PIL import Image
            a8 = (np.clip(res, 0, 1) * 255 + 0.5).astype(np.uint8)
            if alpha:
                Image.fromarray(a8, "RGBA").save(path)
            else:
                Image.fromarray(a8, "RGB").save(path, quality=96, subsampling=0)
        except Exception as ex:
            QMessageBox.warning(self, "Ampliar con IA", f"No se pudo guardar: {claro(ex)}")
            return
        el["orig"] = el.get("orig") or src
        el["path"] = path
        self.items[el["id"]].update()
        self.commit()
        self.build_props()
        self.status_msg(f"Ampliada ×{coma(dlg.factor):g}: {os.path.basename(path)}")

    def status_msg(self, text):
        bar = getattr(self, "status", None)
        if bar is not None and hasattr(bar, "setText"):
            bar.setText(text)

    def _effect_alpha(self, el, margin=0.35):
        """Función px → alfa del elemento `el` (sin girar) con un margen alrededor, para los efectos."""
        def fn(px):
            W, H = el["w"] * (1 + 2 * margin), el["h"] * (1 + 2 * margin)
            k = px / max(W, H, 1e-6)
            iw, ih = max(8, int(W * k)), max(8, int(H * k))
            img = QImage(iw, ih, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setRenderHint(QPainter.TextAntialiasing, True)
            p.scale(k, k)
            p.translate(el["w"] * margin, el["h"] * margin)
            e = dict(el, opacity=1.0, hidden=False)
            G.paint_element(p, e, self.canvas.cache, False, k)
            p.end()
            buf = np.frombuffer(img.constBits(), np.uint8, img.bytesPerLine() * ih).reshape(ih, img.bytesPerLine())
            return buf[:, :iw * 4].reshape(ih, iw, 4)[..., 3].astype(np.float32) / 255
        return fn

    def fx_effect(self):
        sel = self.selected()
        if len(sel) != 1 or sel[0]["type"] not in ("text", "shape", "vector", "image"):
            QMessageBox.information(self, "Efecto especial", "Selecciona un texto, una forma o un logo.")
            return
        self.open_generator("effect", sel[0])

    def open_generator(self, start="texture", target=None):
        """Texturas (fondo), partículas (encima de todo) o efecto sobre `target` (encima de él, que se oculta)."""
        m = 0.35
        if target is not None:
            size = (int(target["w"] * (1 + 2 * m)), int(target["h"] * (1 + 2 * m)))
            fn = self._effect_alpha(target, m)
        else:
            sel = self.selected()
            cand = sel[0] if len(sel) == 1 and sel[0]["type"] in ("text", "shape", "vector") else None
            fn = self._effect_alpha(cand, m) if cand is not None else None
            target = cand
            size = (int(self.d["w"]), int(self.d["h"]))
        dlg = FXU.GeneratorDialog(self, size if start == "effect" else (int(self.d["w"]), int(self.d["h"])), fn,
                                  start)
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            return
        path = FXU.unique_path(os.path.join(self.ddir, "efectos"), dlg.label, "png")
        try:
            FXU.save_png(dlg.result, path)
        except Exception as ex:
            QMessageBox.warning(self, "Texturas y efectos", f"No se pudo guardar: {claro(ex)}")
            return
        if dlg.kind == "effect" and target is not None:
            el = G.image_el(self.d, path, 1.0, x=target["x"] - target["w"] * m, y=target["y"] - target["h"] * m,
                            w=target["w"] * (1 + 2 * m), h=target["h"] * (1 + 2 * m), rot=target.get("rot", 0.0),
                            name=f"{dlg.label}: {G.layer_name(target).strip()}")
            i = self.d["elements"].index(target)
            target["hidden"] = True
            self.d["elements"].insert(i + 1, el)
        else:
            el = G.image_el(self.d, path, self.d["w"] / max(1, self.d["h"]), x=0.0, y=0.0, w=float(self.d["w"]),
                            h=float(self.d["h"]), name=("Textura: " if dlg.kind == "texture" else "Partículas: ")
                            + dlg.label)
            if dlg.kind == "texture":
                self.d["elements"].insert(0, el)  # de fondo
            else:
                self.d["elements"].append(el)
        self.rebuild(select=[el["id"]])
        self.commit()

    def grid_dialog(self):
        u = "mm" if self._mm() else "px"
        dlg = FXU.GridDialog(self, self.d.get("grid"), (self.d["w"], self.d["h"]), self._to_unit, self._from_unit, u)
        if dlg.exec() != QDialog.Accepted:
            return
        g = dlg.grid()
        if g is None:
            self.d.pop("grid", None)
        else:
            self.d["grid"] = g
        self.canvas.viewport().update()
        self.commit()

    def show_layer_info(self):
        sel = self.selected()
        if not sel:
            QMessageBox.information(self, "Información de la capa", "Selecciona una capa.")
            return
        QMessageBox.information(self, "Información de la capa",
                                "\n\n".join(G.layer_info(e, self.d) for e in sel[:6]))

    def remove_bg(self):
        el = self._sel_image()
        if el is None:
            self.saved_lbl.setText("Elige antes una foto en el diseño")
            return
        import masks as M
        M.configure(os.path.join(self.cfg_dir, "modelos"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        rgb = G.load_rgb(el["path"], 2400, bool(el.get("as_camera")))
        QApplication.restoreOverrideCursor()
        if rgb is None:
            QMessageBox.warning(self, "Quitar fondo", "No se pudo abrir la foto.")
            return
        dlg = BackgroundDialog(self, rgb)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            out, used = dlg.final()
            src = el.get("orig") or el["path"]
            path = G.save_cutout(out, G.cutout_path(self.cfg_dir, src, used))
        except Exception as ex:
            QMessageBox.warning(self, "Quitar fondo", f"No se pudo: {claro(ex)}")
            return
        el["orig"] = src
        el["path"] = path
        self.items[el["id"]].update()
        self.commit()
        self.build_props()

    def remove_bg_group(self):
        """Quitar el fondo a un equipo o grupo entero (`group_cutout`), con pincel para retocar."""
        el = self._sel_image()
        if el is None:
            self.saved_lbl.setText("Elige antes una foto en el diseño")
            return
        import masks as M
        import product.cutout as PC
        from group_cutout_ui import GroupCutoutDialog
        M.configure(os.path.join(self.cfg_dir, "modelos"))
        PC.configure(os.path.join(self.cfg_dir, "modelos"))
        if not PC.model_ready():
            QMessageBox.information(self, "Recortar el equipo",
                                    "Falta el modelo de recorte (IS-Net). Se descarga desde PRODUCT › Recorte.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        src = el.get("orig") or el["path"]
        rgb = G.load_rgb(src, 3000, bool(el.get("as_camera")))
        QApplication.restoreOverrideCursor()
        if rgb is None:
            QMessageBox.warning(self, "Recortar el equipo", "No se pudo abrir la foto.")
            return
        dlg = GroupCutoutDialog(self, rgb)
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            return
        try:
            path = G.save_cutout(dlg.result, G.cutout_path(self.cfg_dir, src, "group"))
        except Exception as ex:
            QMessageBox.warning(self, "Recortar el equipo", f"No se pudo: {claro(ex)}")
            return
        el["orig"] = src
        el["path"] = path
        self.items[el["id"]].update()
        self.commit()
        self.build_props()

    def place_team(self, el, path):
        """Plantilla «Campeones»: la foto del grupo en el hueco del equipo, recortada (con el pincel para retocar),
        con los pies en el suelo, su sombra y, en el parqué, un reflejo; la luz, algo más cerca de la del fondo."""
        import champions as CH
        import masks as M
        import product.cutout as PC
        from group_cutout_ui import GroupCutoutDialog
        M.configure(os.path.join(self.cfg_dir, "modelos"))
        PC.configure(os.path.join(self.cfg_dir, "modelos"))
        rgb = G.load_rgb(path, 3000, bool(el.get("as_camera")))
        if rgb is None:
            QMessageBox.warning(self, "Campeones", "No se pudo abrir la foto.")
            return None
        if not PC.model_ready():
            QMessageBox.information(self, "Campeones", "Falta el modelo de recorte (IS-Net). Se descarga desde "
                                    "PRODUCT › Recorte; mientras, la foto entra sin recortar.")
            el.update(path=path)
            self.items[el["id"]].update()
            self.commit()
            return el
        dlg = GroupCutoutDialog(self, rgb)
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            return None
        for old in [e for e in self.d["elements"] if (e.get("champ") or {}).get("role") in ("shadow", "reflection")]:
            self.d["elements"].remove(old)              # cambiar el equipo: la sombra de antes fuera
        el["orig"] = path
        rec = os.path.join(G.designs_dir(self.cfg_dir), "recortes")
        under = CH.place_team(self.d, el, dlg.result, rec)
        import team_light as TL
        TL.remember(el, path, dlg.alpha(), rec)          # para «Editar la luz en STUDIO» sin perder el recorte
        i = self.d["elements"].index(el)
        self.d["elements"][i:i] = under
        self.rebuild()
        self.commit()
        return el

    def open_team_series(self):
        """«Un cartel por equipo»: la última serie (o una nueva) con sus carteles."""
        import glob
        import team_series as TS
        from team_series_ui import SeriesDialog
        files = sorted(glob.glob(os.path.join(TS.folder_of(self.cfg_dir), "*.json")), key=os.path.getmtime)
        s = TS.load(files[-1]) if files else None
        dlg = SeriesDialog(self, self.cfg_dir, s, open_design=self.open_path_editor)
        dlg.exec()
        TS.save(dlg.s, self.cfg_dir)

    def team_light(self):
        """«Editar la luz en STUDIO»: abre la foto del equipo elegido en STUDIO, con vuelta aquí; al volver, el cartel
        se pone al día solo (`refresh_team_light`) con el mismo recorte, retoques y sitio."""
        import team_light as TL
        el = next((e for e in self.selected() if TL.can_edit(e)), None) or \
            next((e for e in self.d["elements"] if TL.can_edit(e)), None)
        if el is None:
            QMessageBox.information(self, "Editar la luz en STUDIO", "Elige el equipo de un cartel «Equipo de la "
                                    "temporada» recortado aquí (la foto de partida tiene que seguir en su carpeta).")
            return False
        self.save_now()
        host = getattr(self, "open_in", None) or getattr(self.window(), "open_in", None)
        if host is None:
            QMessageBox.information(self, "Editar la luz en STUDIO", "STUDIO no está disponible aquí.")
            return False
        return host("studio", el["champ"]["src"], "graphics", True)

    def team_for_retouch(self):
        import team_light as TL
        el = next((e for e in self.selected() if (e.get("champ") or {}).get("role") == "team"), None) or \
            next((e for e in self.d["elements"] if (e.get("champ") or {}).get("role") == "team"), None)
        return el, TL.retouch_problem(el)

    def poster_behind(self, el, size):
        """El cartel sin el equipo (ni su sombra ni su reflejo) visto desde la foto: para «Sobre el cartel» del
        pincel. Solo vista: no se guarda en nada."""
        import copy
        import cv2
        from export_formats import qimage_to_array
        d = copy.deepcopy(self.d)
        drop = ("team", "shadow", "reflection")
        for pg in d.get("pages", []):
            pg["elements"] = [e for e in pg["elements"] if (e.get("champ") or {}).get("role") not in drop]
        d["elements"] = [e for e in d["elements"] if (e.get("champ") or {}).get("role") not in drop]
        sc = min(1.0, 1600 / max(d["w"], d["h"]))
        img = qimage_to_array(G.render_image(d, G.ImageCache(), sc, True))[..., :3]
        w, h = size
        x0, y0, x1, y1 = el["champ"].get("trim") or [0, 0, w, h]
        kx, ky = el["w"] / max(1, x1 - x0) * sc, el["h"] / max(1, y1 - y0) * sc
        M = np.float32([[kx, 0, el["x"] * sc - x0 * kx], [0, ky, el["y"] * sc - y0 * ky]])
        return cv2.warpAffine(np.ascontiguousarray(img), M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                              borderMode=cv2.BORDER_REPLICATE)

    def retouch_team(self, el=None, sync: bool = False, dialog=None) -> bool:
        """«Repasar el recorte»: el pincel sobre la foto del equipo, partiendo de su máscara (sin recalcular nada).
        Aplicar = un solo paso de Ctrl+Z (la máscara de antes vuelve con él); el equipo sigue donde estaba, con su
        tamaño y giro, y su sombra y reflejo al día. Cancelar no cambia nada."""
        import champions as CH
        import team_light as TL
        if el is None:
            el, why = self.team_for_retouch()
        else:
            why = TL.retouch_problem(el)
        if why:
            QMessageBox.information(self, "Repasar el recorte", why)
            return False
        ch = el["champ"]
        a8 = TL._read_l(ch["mask"])
        h, w = a8.shape
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rgb = TL.develop(ch["src"], (w, h))
            poster = self.poster_behind(el, (w, h)) if rgb is not None else None
        finally:
            QApplication.restoreOverrideCursor()
        if rgb is None:
            QMessageBox.information(self, "Repasar el recorte", "No se pudo abrir la foto original del equipo.")
            return False
        if dialog is None:
            from group_cutout_ui import GroupCutoutDialog
            dlg = GroupCutoutDialog(self, rgb, sync=sync, base=a8.astype(np.float32) / 255, poster=poster)
            if dlg.exec() != QDialog.Accepted or dlg.result is None:
                return False
            new_a = dlg.result[..., 3]
        else:
            new_a = dialog(rgb, a8, poster)                      # pruebas: el pincel, sin ventana
            if new_a is None:
                return False
        old_trim = list(ch.get("trim") or [0, 0, w, h])
        rec = os.path.join(G.designs_dir(self.cfg_dir), "recortes")
        try:
            rgba, trim = TL.retouched(el, rgb, new_a, rec)
            import hashlib
            cp = os.path.join(rec, f"recorte_{hashlib.sha1(rgba[::5, ::5].tobytes()).hexdigest()[:12]}.png")
            if not os.path.exists(cp):
                TL._save(cp, rgba, "RGBA")
            ch["cutout"] = cp                                   # el recorte vigente: la fila de la serie lo sigue
        except ValueError:
            QMessageBox.information(self, "Repasar el recorte", "El recorte ha quedado vacío: no se aplica.")
            return False
        # el mismo sitio, tamaño y giro: la escala de antes (px del cartel por px de la foto) y la caja nueva
        kx = el["w"] / max(1, old_trim[2] - old_trim[0])
        ky = el["h"] / max(1, old_trim[3] - old_trim[1])
        dx, dy = (trim[0] - old_trim[0]) * kx, (trim[1] - old_trim[1]) * ky
        import math
        r = math.radians(float(el.get("rot") or 0.0))
        ox, oy = dx * math.cos(r) - dy * math.sin(r), dx * math.sin(r) + dy * math.cos(r)
        box = dict(x=el["x"] + ox, y=el["y"] + oy, w=(trim[2] - trim[0]) * kx, h=(trim[3] - trim[1]) * ky)
        feet = CH.feet_line(rgba[..., 3])
        tmp = dict(el, x=box["x"], w=box["w"], y=box["y"], h=box["h"] * feet)
        tmp["champ"] = dict(ch)
        olds = [e for e in self.d["elements"] if (e.get("champ") or {}).get("role") in ("shadow", "reflection")]
        at = min([self.d["elements"].index(e) for e in olds] or [self.d["elements"].index(el)])
        under = CH.place_team(self.d, tmp, rgba, rec)
        for e in olds:
            self.d["elements"].remove(e)
        for e in under:
            e["rot"] = el.get("rot", 0.0)
        el.update(path=tmp["path"], **box)
        self.d["elements"][at:at] = under
        self.rebuild()
        self.commit()
        self.save_now()                                           # la serie lee el cartel guardado
        return True

    def refresh_team_light(self) -> int:
        """Si la luz del equipo cambió en STUDIO o EDITS, lo revela otra vez con la misma máscara. Devuelve cuántos."""
        import team_light as TL
        todo = [e for pg in self.d.get("pages", []) for e in pg.get("elements", []) if TL.stale(e)]
        if not todo:
            return 0
        rec = os.path.join(G.designs_dir(self.cfg_dir), "recortes")
        notes = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for e in todo:
                w = TL.refresh(e, rec)
                if w:
                    notes.append(w)
        finally:
            QApplication.restoreOverrideCursor()
        self.rebuild()
        self.commit()
        if notes:
            QMessageBox.information(self, "Luz del equipo", notes[0])
        return len(todo)

    def champions_colors(self):
        """«Campeones»: los colores del club en el fondo pintado, la etiqueta y el resplandor."""
        import champions as CH
        from PySide6.QtWidgets import QColorDialog
        bg = next((e for e in self.d["elements"] if (e.get("champ") or {}).get("role") == "bg"), None)
        if bg is None:
            QMessageBox.information(self, "Colores del club", "Esto es para la plantilla «Campeones».")
            return
        cols = list(bg["champ"].get("colors") or CH.DEFAULT_COLORS)
        out = []
        for k, t in enumerate(("Color de la zona pintada y la etiqueta", "Color de las luces")):
            c = QColorDialog.getColor(QColor(cols[k]), self, t)
            if not c.isValid():
                return
            out.append(c.name())
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            CH.recolor(self.d, out)
        finally:
            QApplication.restoreOverrideCursor()
        self.rebuild()
        self.commit()

    def restore_bg(self, el):
        if el.get("orig"):
            el["path"] = el.pop("orig")
            self.items[el["id"]].update()
            self.commit()
            self.build_props()

    def vectorize(self):
        el = self._sel_image()
        if el is None:
            self.saved_lbl.setText("Elige antes una foto en el diseño")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        rgb = G.load_rgb(el["path"], 2000, bool(el.get("as_camera")))
        QApplication.restoreOverrideCursor()
        if rgb is None:
            QMessageBox.warning(self, "Vectorizar", "No se pudo abrir la foto.")
            return
        rgb = G.crop_for(el, rgb)
        # diálogo común de AI CORE («Convertir en vector»): perfiles, antes/después, biblioteca, SVG y PNG
        import vectorize_ui as VU
        from ai_core.vectorize import engine as VE
        action, job_id = VU.convert_to_vector(
            self, rgb, "graphics", (("insert", "Insertar encima"), ("replace", "Sustituir la imagen")),
            name=os.path.splitext(os.path.basename(el["path"]))[0], origin={"path": el["path"], "element": el["id"]})
        if not action:
            return
        eng = VE.get_engine()
        try:
            vec = eng.import_as(job_id, "graphics_vector", module="graphics")
        except VE.VectorizeError:  # con partes que un elemento «vector» no guarda: el SVG como trazados de iconos
            import graphics_online as GO
            try:
                vec = GO.svg_to_vector(eng.clean_svg(job_id))
            except Exception as e:
                QMessageBox.warning(self, "Convertir en vector", f"No se pudo insertar el resultado: {claro(e)}")
                return
        v = G.vector_el(vec, el["x"], el["y"], el["w"], el["h"], rot=el.get("rot", 0.0),
                        opacity=el.get("opacity", 1.0))
        v["vectorized"] = {"job": job_id, "source": el["path"], "profile": (eng.record(job_id) or {}).get("profile")}
        i = self.d["elements"].index(el)
        if action == "replace":
            self.d["elements"][i] = v
        else:
            self.d["elements"].insert(i + 1, v)
        self.rebuild(select=[v["id"]])
        self.commit()

    # ---------------------------------------------------------- exportar
    def _personal_fonts_used(self) -> list[str]:
        el_panel = getattr(self, "elements", None)
        if el_panel is None:
            return []
        personal = el_panel.personal_families()
        used = {e.get("font") for v in G.page_views(self.d) for e in v["elements"] if e.get("type") == "text"}
        return sorted(used & personal)

    def export(self):
        bad = self._personal_fonts_used()
        if bad and QMessageBox.question(
                self, "Fuente de uso personal",
                "Este diseño usa " + ", ".join(f"«{f}»" for f in bad) + ", que según su léeme es solo para uso "
                "personal.\n\nSi es para un cliente o se va a publicar, compra la licencia al autor o cambia la "
                "fuente.\n\n¿Exportar igualmente?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) \
                != QMessageBox.Yes:
            return
        import graphics_fonts as GF
        lost = GF.summary(GF.missing(self.d))
        if lost and QMessageBox.question(
                self, "Falta una letra", lost + ".\n\n¿Exportar así?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if self.d.get("signage") and QMessageBox.question(
                self, "Es la lámina de un vehículo",
                "Lo que se exporta desde aquí es solo para enseñar: NO APTO PARA PRODUCCIÓN. No lleva los paños ni comprueba "
                "las medidas.\n\nLos archivos para el taller salen de SIGNAGE, en Producción.\n\n¿Exportar para enseñar?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        dlg = ExportDialog(self, self.d, self.canvas.cache)
        if dlg.exec() != QDialog.Accepted:
            return
        if dlg.icc != (self.d.get("icc") or ""):
            if dlg.icc:
                self.d["icc"] = dlg.icc
            else:
                self.d.pop("icc", None)
            self.commit()
        k = dlg.key()
        base = os.path.join(self.folder, "Diseños") if self.folder else os.path.join(os.path.expanduser("~"), "Documents")
        os.makedirs(base, exist_ok=True)
        # «4:5» → «4-5» (quitar el carácter dejaba «45», que no se entiende)
        safe = "".join("-" if c in '\\/:*?"<>|' else c for c in self.d.get("name", "diseño")).strip(" -") or "diseño"
        if self.d.get("signage"):
            safe = "PRUEBA " + safe
        import free_export as FE
        import free_export_ui as FEU
        if k in ("vec", "pdf"):           # versión gratuita (D-274): imprenta, no; el resto, a 2048 px
            if FEU.deny(self, "graphics", FE.PRINT, {"pdf": "El PDF de imprenta"}.get(k, "El vectorizado para imprenta")):
                return
        elif FEU.deny_path(self, "graphics", "x" + EXPORT_FORMATS[k][1]):
            return
        if not FEU.ask(self, "graphics"):
            return
        if k == "vec":
            self.export_vectorized(base, safe)
            return
        self.settings.setValue(f"export_fmt_{self.d.get('unit', 'px')}", k)
        ext = EXPORT_FORMATS[k][1]
        if dlg.save_as:
            path, _ = QFileDialog.getSaveFileName(self, "Exportar", os.path.join(base, safe + ext),
                                                  f"{ext[1:].upper()} (*{ext})")
            if not path:
                return
            if not path.lower().endswith(ext):
                path += ext
        else:   # «Descargar»: directo, sin pisar lo que ya haya
            path = os.path.join(base, safe + ext)
            i = 2
            while os.path.exists(path) or os.path.exists(os.path.splitext(path)[0] + "-1" + ext):
                path = os.path.join(base, f"{safe} ({i}){ext}")
                i += 1
        src = copy.deepcopy(self.d)
        G.sync_page(src)
        keep = dlg.page_list()
        src["pages"] = [src["pages"][j] for j in keep]
        src["page"] = 0
        G.ensure_pages(src)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            views = G.page_views(src)
            warn = [w_ for v in views for w_ in G.image_warnings(v, self.canvas.cache)] if self._mm() else []
            files = [path]
            notes: list[str] = []
            scale = float(dlg.scale.currentIndex() + 1)
            if k == "pdf":
                d = G.ensure_pages(copy.deepcopy(src))
                if dlg.outline.isChecked():
                    for pg in d["pages"]:
                        # los textos con sombra desenfocada, neón o resplandor se quedan como texto
                        pg["elements"] = [G.outline_text_el(e) if e["type"] == "text" and not TFX.has_blur(e)
                                          else e for e in pg["elements"]]
                    G.ensure_pages(d)
                G.export_pdf(d, path, self.canvas.cache, dlg.bleed.value(), dlg.marks.isChecked(),
                             dlg.cmyk.isChecked(), icc=dlg.icc, notes=notes)
            elif k == "pdfimg":
                G.export_image_pdf(src, path, self.canvas.cache, scale, dlg.cmyk.isChecked())
            elif k == "mp4":
                from PySide6.QtWidgets import QProgressDialog
                prog = QProgressDialog("Haciendo el vídeo…", "", 0, 100, self)
                prog.setCancelButton(None)
                prog.setWindowModality(Qt.WindowModal)
                prog.show()

                def step(i, n):
                    prog.setValue(int(i * 100 / max(1, n)))
                    QApplication.processEvents()
                G.export_video(src, path, self.canvas.cache, scale, 30, step)
                prog.close()
            elif k in EF.ANIMATED and (len(views) > 1 or G.animated(src)) and dlg.animate.isChecked():
                G.export_animation(src, path, self.canvas.cache, scale, round(dlg.duration.value() * 1000),
                                   dlg.quality.value())
            else:
                # varias páginas: un archivo por página (nombre-1, nombre-2…)
                root, ext_ = os.path.splitext(path)
                files = [path] if len(views) == 1 else [f"{root}-{n + 1}{ext_}" for n in range(len(views))]
                for v, f in zip(views, files):
                    if k == "svg":
                        G.export_svg(v, f, self.canvas.cache)
                    else:
                        G.export_raster(v, f, self.canvas.cache, scale, dlg.quality.value(),
                                        cmyk=dlg.cmyk.isChecked() and k == "tif")
        except Exception as ex:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Exportar", f"No se pudo exportar: {claro(ex)}")
            return
        QApplication.restoreOverrideCursor()
        import export_visible as EXV
        EXV.note_exports(files, os.path.join(self.ddir, f"{self.d.get('id', '')}.json"), "graphics")
        if self.d.get("from_template") and not self.d.get("delivered"):
            import graphics_mytemplates as GT
            GT.mark_delivered(self.d)                    # entregado: la plantilla ya no lo pone al día
            self.commit()
        import graphics_versions_ui as GVU
        notes = list(notes) + GVU.empty_notes(self.d)    # un hueco vacío no sale: se dice
        msg = "Exportado:\n" + "\n".join(files)
        for n in notes:
            msg += "\n\n⚠ " + n
        if warn:
            msg += "\n\nFotos con poca resolución para imprimir a este tamaño (menos de 200 ppp):\n• " + \
                   "\n• ".join(warn)
        box = QMessageBox(QMessageBox.Information, "Exportar", msg, QMessageBox.Ok, self)
        op = box.addButton("Abrir la carpeta", QMessageBox.ActionRole)
        box.exec()
        if box.clickedButton() is op:
            try:
                sistema.open_path(os.path.dirname(files[0]))
            except OSError:
                pass

    def export_vectorized(self, base: str, name: str):
        """La página actual entera pasada a trazados (sin fotos ni fuentes) para imprenta, vinilo o corte."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            v = G.page_views(self.d)[self.d.get("page", 0)]
            rgba = G.design_rgba(v, self.canvas.cache)
        finally:
            QApplication.restoreOverrideCursor()
        dlg = VectorizeDialog(self, rgba, export_only=True, size_mm=round(G.design_width_mm(v), 1), name=name,
                              start_dir=base)
        if dlg.exec() == QDialog.Accepted and dlg.saved:
            QMessageBox.information(self, "Exportar", f"Exportado (todo trazados):\n{dlg.saved}")

    # ---------------------------------------------------------- páginas
    def refresh_pages(self):
        if not hasattr(self, "pages"):
            return
        self.pages.blockSignals(True)
        views = G.page_views(self.d)
        self.pages.clear()
        for k, v in enumerate(views):
            self.pages.addItem(QIcon(QPixmap.fromImage(G.thumbnail(v, self.canvas.cache, 56))),
                               f"{k + 1}   Página {k + 1}")
        self.pages.setCurrentIndex(self.d.get("page", 0))
        self.pages.blockSignals(False)
        self.page_strip.clear()
        for k, v in enumerate(views):
            it = QListWidgetItem(QIcon(QPixmap.fromImage(G.thumbnail(v, self.canvas.cache, 96))), str(k + 1))
            it.setData(Qt.UserRole, k)
            self.page_strip.addItem(it)
        self.page_strip.setCurrentRow(self.d.get("page", 0))
        self.page_count.setText(f"{self.d.get('page', 0) + 1} de {len(views)}")

    def goto_page(self, i, recenter: bool = True):
        if i < 0 or i == self.d.get("page", 0) or i >= len(self.d["pages"]):
            return
        G.set_page(self.d, i)
        self.canvas.switching = True
        try:
            self.rebuild(select=[])
            if recenter:
                self.canvas.centerOn(self.canvas.page().center())
        finally:
            self.canvas.switching = False
        self.canvas.resetCachedContent()
        self.canvas.viewport().update()
        self.pages.blockSignals(True)
        self.pages.setCurrentIndex(i)
        self.pages.blockSignals(False)
        self.page_strip.setCurrentRow(i)
        self.page_count.setText(f"{i + 1} de {len(self.d['pages'])}")

    def _strip_moved(self):
        import graphics_pages as GP
        order = [self.page_strip.item(r).data(Qt.UserRole) for r in range(self.page_strip.count())]
        if None in order or order == list(range(len(order))):
            return
        GP.reorder(self.d, order)
        self.rebuild(select=[])
        self.commit()
        self.refresh_pages()

    def preview_animation(self):
        """Reproduce el diseño como el vídeo (páginas seguidas, con sus animaciones), en bucle."""
        d = copy.deepcopy(self.d)
        G.sync_page(d)
        views = G.page_views(d)
        durs = [G.page_duration(pg) for pg in d["pages"]]
        total = sum(durs)
        s = min(1.0, 560 / max(d["w"], d["h"]))
        dlg = QDialog(self)
        dlg.setWindowTitle("Vista previa")
        v = QVBoxLayout(dlg)
        lab = QLabel()
        lab.setAlignment(Qt.AlignCenter)
        lab.setMinimumSize(round(d["w"] * s), round(d["h"] * s))
        v.addWidget(lab)
        info = QLabel("")
        info.setObjectName("meta")
        v.addWidget(info)
        t0 = time.time()

        def tick():
            t = (time.time() - t0) % max(0.1, total)
            acc = 0.0
            for i, (vw, du) in enumerate(zip(views, durs)):
                if t < acc + du or i == len(views) - 1:
                    img = G.render_frame(vw, self.canvas.cache, s, t - acc, wait=False)
                    lab.setPixmap(QPixmap.fromImage(img))
                    info.setText(f"Página {i + 1} de {len(views)} · {coma(t):4.1f} s de {coma(total):.1f} s")
                    return
                acc += du
        timer = QTimer(dlg)
        timer.timeout.connect(tick)
        timer.start(40)
        tick()
        dlg.exec()
        timer.stop()

    def show_page_grid(self):
        import graphics_pages as GP
        GP.PageGridDialog(self).exec()

    def page_op(self, op):
        if op == "add":
            G.add_page(self.d)
        elif op == "dup":
            G.add_page(self.d, duplicate_current=True)
        elif op == "left":
            G.move_page(self.d, -1)
        elif op == "right":
            G.move_page(self.d, 1)
        elif op == "del":
            if len(self.d["pages"]) < 2 or QMessageBox.question(
                    self, "Eliminar página", f"¿Eliminar la página {self.d['page'] + 1}? Se puede deshacer.") \
                    != QMessageBox.Yes:
                return
            G.delete_page(self.d)
        self.rebuild(select=[])
        self.canvas.switching = True
        self.canvas.centerOn(self.canvas.page().center())
        self.canvas.switching = False
        self.canvas.viewport().update()
        self.commit()
        self.refresh_pages()

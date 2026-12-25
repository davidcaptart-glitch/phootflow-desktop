"""Estilo de la serie «Un cartel por equipo» en pantalla (lámina aprobada «Estilo de la serie», D-423).

- `SeriesBand`: la banda de GRAPHICS sobre un cartel de una serie que tiene cambios a mano: «Aplicar a todos…»,
  «Solo en este» y «Volver a la serie».
- `ApplyDialog`: «Aplicar a todos los de la serie». Antes: los carteles antes y después, qué se lleva y, en los que
  tienen retoques tuyos, «Dejarlo como está» / «Igualarlo» uno a uno. Después: «La serie, igualada», «Deshacer
  todo» y los avisos con salida cuando algo no cabe o pisa el escudo.
- `Job`: lo pesado (montar los carteles) en un hilo, con progreso y cancelar. Lo que toca vistas de GRAPHICS
  abiertas (guardar antes, volver a leer después) va siempre en el hilo principal.

Sin estilos propios: nombres de objeto de `theme.QSS` y piezas de `workspaces.view_kit`. El motor es `team_series`."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
                               QWidget)

import team_series as TS
import workspaces.view_kit as VK

# qué se lleva: grupos de claves del estilo, como en la lámina (el sitio, sin marcar: cada equipo tapa distinto)
GROUPS = (("font", "Letra", ("font", "bold", "italic", "upper"), True),
          ("size", "Alto, ancho y separación", ("cap", "letter_w", "spacing", "line", "size", "stretch"), True),
          ("color", "Color", ("color", "grad", "fill", "stroke", "stroke_w"), True),
          ("fx", "Efecto", ("tfx", "shadow", "outline", "outline_w", "opacity", "blend"), True),
          ("shape", "Forma", ("curve", "align", "radius", "rot"), True),
          ("place", "Sitio de la palabra", ("cx", "y", "x", "w", "h", "hidden"), False))
WORDS = {"font": "la letra", "bold": "la letra", "italic": "la letra", "upper": "la letra",
         "size": "el tamaño", "size_max": "el tamaño", "cap": "el tamaño", "stretch": "el ancho",
         "letter_w": "el ancho", "spacing": "la separación", "line": "la separación",
         "color": "el color", "grad": "el color", "fill": "el color", "stroke": "el color", "stroke_w": "el color",
         "tfx": "el efecto", "shadow": "el efecto", "outline": "el efecto", "outline_w": "el efecto",
         "opacity": "la opacidad", "blend": "la opacidad", "curve": "la forma", "align": "la forma",
         "radius": "la forma", "rot": "el giro", "x": "el sitio", "y": "el sitio", "w": "el tamaño",
         "h": "el tamaño", "cx": "el sitio", "hidden": "lo que se ve"}
ONLY_HERE = ("text", "runs", "path", "fit_h", "zoom", "fx", "fy", "adj", "locked")   # de cada cartel, no estilo
THUMB = 240


def group_of(key: str) -> str | None:
    return next((g for g, _n, keys, _on in GROUPS if key in keys), None)


def words(keys) -> str:
    """«la letra, el color y el efecto» (sin repetir, en el orden de la lámina)."""
    order = []
    for k in keys:
        w = WORDS.get(k)
        if w and w not in order:
            order.append(w)
    if not order:
        return ""
    return order[0] if len(order) == 1 else ", ".join(order[:-1]) + " y " + order[-1]


def style_hand(d: dict) -> dict:
    """Lo cambiado a mano en un cartel que puede ser estilo de todos (sin el texto ni lo de su foto)."""
    out = {}
    for r, ks in TS.hand_roles(d).items():
        ks = [k for k in ks if k not in ONLY_HERE and k in WORDS]
        if ks:
            out[r] = ks
    return out


def poster_part(d: dict) -> dict:
    """El estilo que sale de este cartel retocado: lo de cada capa cambiado a mano."""
    part = {}
    for r in style_hand(d):
        st = TS.style_from(d, r)
        if st:
            part[r] = st
    return part


def filter_part(part: dict, groups: set) -> dict:
    out = {}
    for r, kv in part.items():
        keep = {k: v for k, v in kv.items() if group_of(k) in groups}
        if keep:
            out[r] = keep
    return out


def _block(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("blockTitle")
    return lab


def change_words(row: dict, part: dict | None = None) -> str:
    """«Cambia la letra y el color» para una tarjeta: lo que se le lleva (no lo que se mueve por ello)."""
    if not row["changes"]:
        return "Nada cambia"
    keys = [{"cap": "size", "cx": "x", "letter_w": "stretch"}.get(k, k) for kv in (part or {}).values() for k in kv]
    w = words(keys or [c["key"] for c in row["changes"]])
    return f"Cambia {w}" if w else "Cambia"


def hand_words(row: dict) -> str:
    keys = [k for h in row["hand"] for k in h["keys"]]
    names = sorted({TS.STYLE_NAMES.get(h["role"], h["role"]) for h in row["hand"]})
    w = words({"cap": "size", "cx": "x", "letter_w": "stretch"}.get(k, k) for k in keys)
    return f"{w[0].upper() + w[1:]} de {' y '.join(names)}, a mano" if w else "Retocado a mano"


def pixmap(img) -> QPixmap:
    return QPixmap.fromImage(img) if img is not None else QPixmap()


def render_thumb(d: dict | None, side: int = THUMB):
    """La miniatura de un cartel (QImage). Vale en un hilo: pinta sobre una QImage, sin ventanas."""
    if not d:
        return None
    import graphics_engine as G
    return G.thumbnail(G.page_views(copy.deepcopy(d))[0], G.ImageCache(), side)


# ---------------------------------------------------------------------------------------------- trabajo en un hilo
class _Bridge(QObject):
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(object)


class Job(QThread):
    """`fn(progress, cancel)` en un hilo. `progress`, `done(resultado)` y `failed(excepción)` llegan al hilo
    principal. `cancel()` pide parar: el motor lanza `TS.Cancelled` y deja todo como estaba."""

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.bridge = _Bridge()
        self._stop = False

    def cancel(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            res = self.fn(lambda i, n, t: self.bridge.progress.emit(i, n, t), lambda: self._stop)
        except BaseException as e:          # noqa: BLE001 - se cuenta en la ventana
            self.bridge.failed.emit(e)
            return
        self.bridge.done.emit(res)


def run_job(owner, fn, on_done, on_fail=None, on_progress=None, sync: bool = False):
    """Lanza `fn` en un hilo (o en el acto con `sync`, para las pruebas) y devuelve el `Job`."""
    if sync:
        class _Now:
            def cancel(self):
                pass
        try:
            res = fn(on_progress or (lambda *a: None), lambda: False)
        except BaseException as e:          # noqa: BLE001
            (on_fail or (lambda e: None))(e)
            return _Now()
        on_done(res)
        return _Now()
    job = Job(fn, owner)
    if on_progress:
        job.bridge.progress.connect(on_progress)
    job.bridge.done.connect(on_done)
    if on_fail:
        job.bridge.failed.connect(on_fail)
    job.finished.connect(job.deleteLater)
    job.start()
    return job


# ---------------------------------------------------------------------------------------------- la banda
class SeriesBand(QFrame):
    """«Este cartel es de una serie de 9 · Has cambiado la letra y el color» con sus tres salidas. Solo se ve en un
    cartel de una serie con cambios a mano que pueden ser de todos; «Solo en este» la oculta hasta el próximo cambio."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setObjectName("wsBand")
        self.series = None                        # (serie, fila) del cartel a la vista
        self._dismissed = None
        self._timer = QTimer(self, singleShot=True, interval=250, timeout=self.refresh)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 8, 14, 8)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = QLabel("")
        self.title.setObjectName("noticeTitle")
        self.sub = VK.note("", "muted")
        col.addWidget(self.title)
        col.addWidget(self.sub)
        h.addLayout(col, 1)
        self.b_all = VK.button("Aplicar a todos…", "primary", tip="Ver los carteles antes y después y llevarles "
                                                                  "lo que has cambiado aquí")
        self.b_only = VK.button("Solo en este", "ghost", tip="Dejar estos cambios solo en este cartel")
        self.b_back = VK.button("Volver a la serie", "ghost", tip="Este cartel vuelve al estilo de todos")
        self.b_all.clicked.connect(self.apply_all)
        self.b_only.clicked.connect(self.only_here)
        self.b_back.clicked.connect(self.back_to_series)
        for b in (self.b_all, self.b_only, self.b_back):
            h.addWidget(b)
        self.hide()

    def schedule(self) -> None:
        self._timer.start()

    def _key(self, hand: dict):
        return (self.view.d.get("id"), repr(sorted((r, tuple(k)) for r, k in hand.items())))

    def refresh(self) -> None:
        d = getattr(self.view, "d", None)
        found = TS.series_of(d, self.view.cfg_dir) if d else None
        self.series = found
        if not found:
            self.hide()
            return
        hand = style_hand(d)
        if not hand or self._key(hand) == self._dismissed:
            self.hide()
            return
        s, _it = found
        self.title.setText(f"Este cartel es de una serie de {len(s['items'])}")
        self.sub.setText(f"Has cambiado {words(k for ks in hand.values() for k in ks)}.")
        self.show()

    def only_here(self) -> None:
        d = getattr(self.view, "d", None)
        if d:
            self._dismissed = self._key(style_hand(d))
        self.hide()

    def apply_all(self, sync: bool = False) -> "ApplyDialog | None":
        self.refresh()
        if not self.series:
            if not sync:
                QMessageBox.information(self.view, "Aplicar a todos", "Este diseño no es un cartel de una serie.")
            return None
        s, it = self.series
        self.view.save_now()
        dlg = ApplyDialog(self.view, self.view.cfg_dir, s, it["id"], poster_part(copy.deepcopy(self.view.d)),
                          sync=sync)
        dlg.finished.connect(lambda _r: self.schedule())
        if not sync:
            dlg.open()
        return dlg

    def back_to_series(self, ask: bool = True) -> None:
        self.refresh()
        if not self.series:
            if ask:
                QMessageBox.information(self.view, "Volver a la serie", "Este diseño no es un cartel de una serie.")
            return
        s, it = self.series
        what = words(k for ks in style_hand(self.view.d).values() for k in ks)
        if ask and QMessageBox.question(
                self, "Volver a la serie",
                f"Este cartel vuelve al estilo de todos: deja de tener {what} cambiados a mano.\n\n"
                "Lo que añadiste (capas nuevas) se queda. Ctrl+Z lo deshace en este cartel.") != QMessageBox.Yes:
            return
        TS.reset_poster(s, it, self.view.cfg_dir)
        self.refresh()


def install(view, layout, at: int = 1) -> SeriesBand:
    """Pone la banda en la columna del lienzo de GRAPHICS, debajo de la barra de contexto."""
    band = SeriesBand(view)
    layout.insertWidget(at, band)
    return band


# ---------------------------------------------------------------------------------------------- aplicar a todos
class _Card(QFrame):
    """Un cartel: antes → después, lo que cambia y, si tiene retoques tuyos, «Dejarlo como está» / «Igualarlo»."""
    decided = Signal(str, bool)                  # fila, igualar

    def __init__(self, row: dict, source: bool, part: dict | None = None):
        super().__init__()
        self.part = part
        self.row = row
        self.setObjectName("wsNotice" if (row["hand"] or source) else "wsCard")
        if row["hand"]:
            self.setProperty("kind", "warn")
        elif source:
            self.setProperty("kind", "ok")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        t = QLabel(row["label"])
        t.setObjectName("noticeTitle")
        v.addWidget(t)
        pics = QHBoxLayout()
        self.before = QLabel()
        self.after = QLabel()
        self.arrow = VK.note("→", "muted")
        if source:
            pics.addWidget(self.after)
        else:
            pics.addWidget(self.before)
            pics.addWidget(self.arrow)
            pics.addWidget(self.after)
        pics.addStretch(1)
        v.addLayout(pics)
        if source:
            self.what = VK.note("El que has editado", "muted")
        elif row["hand"]:
            self.what = VK.note(hand_words(row), "warn")
        else:
            self.what = VK.note(change_words(row, part), "muted")
        v.addWidget(self.what)
        self.equal = None
        if row["hand"] and not source:
            bar = QFrame()
            bar.setObjectName("segBar")
            bh = QHBoxLayout(bar)
            bh.setContentsMargins(2, 2, 2, 2)
            group = QButtonGroup(self)
            self.keep = QPushButton("Dejarlo como está")
            self.equal = QPushButton("Igualarlo")
            for b in (self.keep, self.equal):
                b.setObjectName("seg")
                b.setCheckable(True)
                group.addButton(b)
                bh.addWidget(b)
            self.keep.setChecked(True)          # lo retocado a mano se queda (recomendado en la lámina)
            self.equal.toggled.connect(lambda on: self.decided.emit(row["item"], on))
            v.addWidget(bar)

    def set_images(self, before, after) -> None:
        if before is not None:
            self.before.setPixmap(pixmap(before).scaledToWidth(112, Qt.SmoothTransformation))
        if after is not None:
            self.after.setPixmap(pixmap(after).scaledToWidth(150, Qt.SmoothTransformation))


class ApplyDialog(QDialog):
    """«Aplicar a todos los de la serie»: antes de aplicar, los carteles antes y después; después, el resultado con
    «Deshacer todo» y los avisos. Todo lo pesado en un hilo (`sync` = en el acto, para las pruebas)."""
    applied = Signal(str)                        # el paso, para deshacer

    def __init__(self, parent, cfg_dir: str, series: dict, source: str | None, part: dict, sync: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Aplicar a todos los de la serie")
        self.cfg_dir, self.s, self.source, self.part, self.sync = cfg_dir, series, source, part, sync
        self.rows: list[dict] = []
        self.equalize: set = set()
        self.step = None
        self.result_rows: list[dict] = []
        self.job = None
        self.cards: dict = {}
        self.thumbs: dict = {}
        self.resize(1180, 720)
        self.pages = QStackedWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(self.pages)
        self._build_before()
        self._build_after()
        self.pages.setCurrentIndex(0)
        self.recompute()

    # ---------------------------------------------------------------- antes de aplicar
    def _build_before(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        head = QHBoxLayout()
        tcol = QVBoxLayout()
        title = QLabel("Aplicar a todos los de la serie")
        title.setObjectName("h1")
        tcol.addWidget(title)
        tcol.addWidget(VK.note("Antes y después de cada uno. Todavía no ha cambiado nada.", "muted"))
        head.addLayout(tcol, 1)
        self.hand_count = VK.note("", "warn")
        self.hand_count.setWordWrap(False)
        head.addWidget(self.hand_count, 0, Qt.AlignTop)
        v.addLayout(head)
        body = QHBoxLayout()
        left = QFrame()
        left.setObjectName("wsCard")
        left.setFixedWidth(250)
        lv = QVBoxLayout(left)
        lv.addWidget(_block("QUÉ SE LLEVA"))
        self.checks: dict = {}
        present = {group_of(k) for kv in self.part.values() for k in kv}
        for g, name, _keys, on in GROUPS:
            if g not in present:
                continue
            ch = QCheckBox(name)
            ch.setChecked(on)
            ch.toggled.connect(lambda _on: self.recompute())
            self.checks[g] = ch
            lv.addWidget(ch)
        if not self.checks:
            lv.addWidget(VK.note("Nada de lo cambiado vale para todos.", "muted"))
        lv.addSpacing(8)
        lv.addWidget(_block("NUNCA SE LLEVA"))
        never = VK.note("Lo que dice cada cartel, la foto del equipo, el escudo y lo que añadiste a mano.", "muted")
        never.setWordWrap(True)
        lv.addWidget(never)
        lv.addStretch(1)
        undo = QFrame()
        undo.setObjectName("wsNotice")
        undo.setProperty("kind", "ok")
        uv = QVBoxLayout(undo)
        ut = QLabel("Se deshace de una vez")
        ut.setObjectName("noticeTitle")
        uv.addWidget(ut)
        un = VK.note("«Deshacer todo», al acabar, devuelve todos como estaban.", "muted")
        un.setWordWrap(True)
        uv.addWidget(un)
        lv.addWidget(undo)
        body.addWidget(left)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(10)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(self.grid_host)
        body.addWidget(sc, 1)
        v.addLayout(body, 1)
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.bar.hide()
        v.addWidget(self.bar)
        foot = QHBoxLayout()
        self.foot_note = VK.note("", "muted")
        foot.addWidget(self.foot_note, 1)
        self.b_cancel = VK.button("Cancelar", "ghost")
        self.b_cancel.clicked.connect(self.cancel)
        self.b_apply = VK.button("Cambiar los carteles", "primary")
        self.b_apply.clicked.connect(self.apply)
        foot.addWidget(self.b_cancel)
        foot.addWidget(self.b_apply)
        v.addLayout(foot)
        self.pages.addWidget(page)

    def groups(self) -> set:
        return {g for g, ch in self.checks.items() if ch.isChecked()}

    def current_part(self) -> dict:
        return filter_part(self.part, self.groups())

    def _progress(self, i: int, n: int, text: str) -> None:
        self.bar.show()
        self.bar.setMaximum(max(1, n))
        self.bar.setValue(i)
        self.bar.setFormat(f"{text}  ·  {i} de {n}" if text else f"{i} de {n}")

    def recompute(self) -> None:
        """Monta los carteles en memoria (sin tocar nada) con lo marcado, en un hilo."""
        if self.job is not None:
            self.job.cancel()
        part = self.current_part()
        self.b_apply.setEnabled(False)
        s, cfg, source = copy.deepcopy(self.s), self.cfg_dir, self.source
        equal_ids = {it["id"] for it in self.s["items"]}

        def work(progress, cancel):
            rows = TS.style_preview(s, part, cfg, source=source, progress=progress, cancel=cancel)
            hand_ids = {r["item"] for r in rows if r["hand"]}
            eq = {r["item"]: r for r in (TS.style_preview(s, part, cfg, source=source, equalize=equal_ids,
                                                          items=hand_ids, cancel=cancel) if hand_ids else [])}
            for r in rows:
                r["img_before"] = render_thumb(r["before"])
                r["img_after"] = render_thumb(r["after"])
                if r["item"] in eq:
                    r["img_equal"] = render_thumb(eq[r["item"]]["after"])
                    r["equal_changes"] = eq[r["item"]]["changes"]
            return rows
        self.job = run_job(self, work, self._shown, self._failed, self._progress, self.sync)

    def _failed(self, e) -> None:
        self.job = None
        self.bar.hide()
        if isinstance(e, TS.Cancelled):
            return
        self.foot_note.setText(f"No se pudo preparar: {e}")

    def _shown(self, rows: list) -> None:
        self.job = None
        self.bar.hide()
        self.rows = rows
        self.equalize &= {r["item"] for r in rows if r["hand"]}
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.cards = {}
        for i, r in enumerate(rows):
            c = _Card(r, r["item"] == self.source, self.current_part())
            c.set_images(r.get("img_before"), self._after_img(r))
            c.decided.connect(self._decide)
            if r["item"] in self.equalize and c.equal is not None:
                c.equal.setChecked(True)
            self.cards[r["item"]] = c
            self.grid.addWidget(c, i // 3, i % 3)
        n_hand = sum(1 for r in rows if r["hand"])
        self.hand_count.setText(f"● {n_hand} tiene{'n' if n_hand != 1 else ''} retoques tuyos" if n_hand else "")
        self._update_foot()

    def _after_img(self, r: dict):
        """Cómo queda: lo que se deja como está, igual que antes; lo que se iguala, igualado."""
        if r["hand"] and r["item"] != self.source:
            return r.get("img_equal") if r["item"] in self.equalize else r.get("img_before")
        return r.get("img_after")

    def _decide(self, item: str, equal: bool) -> None:
        (self.equalize.add if equal else self.equalize.discard)(item)
        r = next(x for x in self.rows if x["item"] == item)
        c = self.cards[item]
        c.set_images(None, self._after_img(r))
        c.what.setText(change_words({"changes": r.get("equal_changes", r["changes"])}, self.current_part())
                       if equal else hand_words(r))
        self._update_foot()

    def changing(self) -> list[dict]:
        """Los carteles que van a cambiar con lo elegido."""
        out = []
        for r in self.rows:
            if r["item"] == self.source:                  # ya lo tiene: es el que has editado
                continue
            if r["hand"]:
                if r["item"] in self.equalize and r.get("equal_changes"):
                    out.append(r)
            elif r["changes"]:
                out.append(r)
        return out

    def _update_foot(self) -> None:
        n = len(self.changing())
        self.b_apply.setText(f"Cambiar {n} cartel{'es' if n != 1 else ''}")
        self.b_apply.setEnabled(bool(self.current_part()))
        kept = [r["label"] for r in self.rows if r["hand"] and r["item"] not in self.equalize]
        if kept:
            self.foot_note.setText(f"{', '.join(kept)} se queda{'n' if len(kept) > 1 else ''} como "
                                   f"está{'n' if len(kept) > 1 else ''}. Puedes igualarlo otro día.")
        else:
            self.foot_note.setText("")

    def cancel(self) -> None:
        if self.job is not None:
            self.job.cancel()
            self.job = None
            self.bar.hide()
            return
        self.reject()

    # ---------------------------------------------------------------- aplicar
    def apply(self) -> None:
        part = self.current_part()
        if not part:
            return
        self.b_apply.setEnabled(False)
        self.b_cancel.setText("Cancelar")
        ctx = TS.open_posters(self.s, "Estilo de la serie aplicado")
        ctx.__enter__()                            # vistas de GRAPHICS abiertas: en el hilo principal
        s, cfg, source, eq = self.s, self.cfg_dir, self.source, set(self.equalize)
        hold = {r["item"] for r in self.rows if r["hand"] and r["item"] not in eq and r["item"] != source}

        def work(progress, cancel):
            step = TS.apply_style(s, part, cfg, source=source, equalize=eq, progress=progress, cancel=cancel,
                                  open_posters=False, hold=hold)
            rows = []
            for it in s["items"]:
                d = TS._design_of(it)
                rows.append({"item": it["id"], "label": TS.label(s, it), "img": render_thumb(d, 200),
                             "warn": TS.poster_warnings(d) if d else []})
            return step, rows

        def done(res):
            ctx.__exit__(None, None, None)
            self.job = None
            self.bar.hide()
            self.step, self.result_rows = res
            self.applied.emit(self.step)
            self._show_after()

        def fail(e):
            ctx.__exit__(None, None, None)
            self._failed(e)
            self.b_apply.setEnabled(True)
        self.job = run_job(self, work, done, fail, self._progress, self.sync)

    # ---------------------------------------------------------------- después de aplicar
    def _build_after(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        title = QLabel("La serie, igualada")
        title.setObjectName("h1")
        v.addWidget(title)
        self.done_box = QFrame()
        self.done_box.setObjectName("wsNotice")
        self.done_box.setProperty("kind", "ok")
        dh = QHBoxLayout(self.done_box)
        self.done_text = QLabel("")
        dh.addWidget(self.done_text, 1)
        self.b_undo = VK.button("Deshacer todo", "ghost", tip="Todos los carteles vuelven a como estaban")
        self.b_undo.clicked.connect(self.undo_all)
        self.b_go = VK.button("Seguir", "primary")
        self.b_go.clicked.connect(self.accept)
        dh.addWidget(self.b_undo)
        dh.addWidget(self.b_go)
        v.addWidget(self.done_box)
        self.strip = QHBoxLayout()
        v.addLayout(self.strip)
        self.warn_head = _block("CUANDO ALGO NO CABE, LO DICE")
        v.addWidget(self.warn_head)
        self.warn_box = QHBoxLayout()
        v.addLayout(self.warn_box)
        v.addStretch(1)
        self.pages.addWidget(page)

    def _show_after(self) -> None:
        changed = len(self.changing())
        kept = [r["label"] for r in self.rows if r["hand"] and r["item"] not in self.equalize]
        txt = f"✓  <b>{changed} cartel{'es' if changed != 1 else ''} cambiado{'s' if changed != 1 else ''}.</b>"
        if kept:
            txt += f" {', '.join(kept)} se quedó como estaba." if len(kept) == 1 else \
                f" {', '.join(kept)} se quedaron como estaban."
        self.done_text.setText(txt)
        src = next((r["label"] for r in self.result_rows if r["item"] == self.source), "")
        self.b_go.setText(f"Seguir con {src}" if src else "Seguir")
        for lay in (self.strip, self.warn_box):
            while lay.count():
                w = lay.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
        for r in self.result_rows:
            col = QVBoxLayout()
            box = QWidget()
            box.setLayout(col)
            pic = QLabel()
            if r["img"] is not None:
                pic.setPixmap(pixmap(r["img"]).scaledToWidth(118, Qt.SmoothTransformation))
            col.addWidget(pic)
            col.addWidget(VK.note(r["label"], "muted"))
            self.strip.addWidget(box)
        self.strip.addStretch(1)
        n = 0
        for r in self.result_rows:
            for w in r["warn"]:
                self.warn_box.addWidget(self._warn_card(r, w))
                n += 1
        self.warn_head.setVisible(bool(n))
        self.pages.setCurrentIndex(1)

    def _warn_card(self, r: dict, text: str) -> QFrame:
        c = QFrame()
        c.setObjectName("wsNotice")
        c.setProperty("kind", "warn")
        v = QVBoxLayout(c)
        crest = "pisa el escudo" in text
        t = QLabel(f"{r['label']} · {'Pisa el escudo' if crest else 'La letra queda muy estrecha'}")
        t.setObjectName("noticeTitle")
        v.addWidget(t)
        body = VK.note(text, "muted")
        body.setWordWrap(True)
        v.addWidget(body)
        h = QHBoxLayout()
        fix = VK.button("Bajarla un poco" if crest else "Bajar el alto", "primary")
        fix.clicked.connect(lambda: self.fix(r["item"], "crest" if crest else "narrow"))
        leave = VK.button("Dejarla", "ghost")
        leave.clicked.connect(c.hide)
        h.addWidget(fix)
        h.addWidget(leave)
        h.addStretch(1)
        v.addLayout(h)
        return c

    def fix(self, item: str, kind: str) -> None:
        """La salida de un aviso: solo en ese equipo («Propio»), sin tocar el estilo de todos."""
        import graphics_engine as G
        it = next(x for x in self.s["items"] if x["id"] == item)
        d = TS._design_of(it)
        if d is None:
            return
        w = next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "word")
        if kind == "narrow":
            cap = TS._cap_of(w, d["w"], d["h"])
            TS.set_own(it, "word", "cap", round(cap * 0.9, 4))
        else:
            TS.set_own(it, "word", "y", round((w["y"] + d["h"] * 0.03) / d["h"], 4))
        ctx = TS.open_posters({"items": [it]}, "Ajustado en la serie")
        ctx.__enter__()
        try:
            d = TS.build(self.s, it, d, os.path.join(G.designs_dir(self.cfg_dir), "recortes"))
            it["design"] = G.save(d, G.designs_dir(self.cfg_dir))
            TS.save(self.s, self.cfg_dir)
        finally:
            ctx.__exit__(None, None, None)
        for r in self.result_rows:
            if r["item"] == item:
                r["warn"] = TS.poster_warnings(d)
                r["img"] = render_thumb(d, 200)
        self._show_after()

    def undo_all(self) -> None:
        if not self.step:
            return
        res = TS.undo_style(self.s, self.cfg_dir, self.step)
        TS._restore_in_place(self.s, res["series"])
        self.step = None
        if res["text"]:
            QMessageBox.information(self, "Deshacer todo", res["text"])
        self.undone = res
        self.accept()

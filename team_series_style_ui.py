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
          ("shape", "Forma", ("curve", "wave", "align", "radius", "rot"), True),
          ("place", "Sitio de la palabra", ("cx", "y", "x", "w", "h", "hidden"), False))
WORDS = {"font": "la letra", "bold": "la letra", "italic": "la letra", "upper": "la letra",
         "size": "el tamaño", "size_max": "el tamaño", "cap": "el tamaño", "stretch": "el ancho",
         "letter_w": "el ancho", "spacing": "la separación", "line": "la separación",
         "color": "el color", "grad": "el color", "fill": "el color", "stroke": "el color", "stroke_w": "el color",
         "tfx": "el efecto", "shadow": "el efecto", "outline": "el efecto", "outline_w": "el efecto",
         "opacity": "la opacidad", "blend": "la opacidad", "curve": "la forma", "wave": "la forma", "align": "la forma",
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
                rows.append({"item": it["id"], "label": TS.label(s, it), "img": render_thumb(d, 260),
                             "warn": TS.poster_issues(d) if d else []})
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
                pic.setPixmap(pixmap(r["img"]).scaledToWidth(124, Qt.SmoothTransformation))
            col.addWidget(pic)
            col.addWidget(VK.note(r["label"], "muted"))
            self.strip.addWidget(box)
        self.strip.addStretch(1)
        n = 0
        for r in self.result_rows:
            for w in r["warn"]:
                self.warn_box.addWidget(self._warn_card(r, w))
                n += 1
        self.warn_box.addStretch(1)
        self.warn_head.setVisible(bool(n))
        self.pages.setCurrentIndex(1)

    def _warn_card(self, r: dict, issue: dict) -> QFrame:
        """«Palabra larga» / «Choca con otra cosa»: el cartel, qué pasa y su salida (solo en ese equipo) o dejarla."""
        c = QFrame()
        c.setObjectName("wsCard")
        v = QVBoxLayout(c)
        crest = issue["kind"] == "crest"
        t = QLabel(f"{'Choca con otra cosa' if crest else 'Palabra larga'} · {r['label']}")
        t.setObjectName("noticeTitle")
        v.addWidget(t)
        pic = QLabel()
        if r.get("img") is not None:
            pic.setPixmap(pixmap(r["img"]).scaledToWidth(240, Qt.SmoothTransformation))
        pic.setAlignment(Qt.AlignCenter)
        v.addWidget(pic)
        box = QFrame()
        box.setObjectName("wsNotice")
        box.setProperty("kind", "warn")
        bv = QVBoxLayout(box)
        bt = QLabel("⚠  " + issue["title"])
        bt.setObjectName("noticeTitle")
        bv.addWidget(bt)
        body = VK.note(issue["text"], "muted")
        body.setWordWrap(True)
        bv.addWidget(body)
        v.addWidget(box)
        h = QHBoxLayout()
        fix = VK.button("Bajarla un poco" if crest else "Bajar el alto", "primary",
                        tip="Solo en este equipo: el estilo de todos no cambia")
        fix.clicked.connect(lambda: self.fix(r["item"], issue["kind"]))
        leave = VK.button("Dejarla", "ghost")
        leave.clicked.connect(c.hide)
        h.addWidget(fix)
        h.addWidget(leave)
        h.addStretch(1)
        v.addLayout(h)
        c.setMaximumWidth(380)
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
                r["warn"] = TS.poster_issues(d)
                r["img"] = render_thumb(d, 260)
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


# ---------------------------------------------------------------------------------------------- excepciones por equipo
HAND_NAMES = {"x": "movido", "y": "movido", "w": "tamaño", "h": "tamaño", "rot": "giro", "size": "tamaño"}


def row_state(s: dict, it: dict) -> tuple[str, str]:
    """La columna «Estilo» de una fila: ("own", «Propio · mover» / «Propio · 2 cosas»), ("hand", «Color, a mano») o
    ("all", «El de todos»)."""
    own = TS.row_own(it)
    if own:
        return "own", f"Propio · {own[0]}" if len(own) == 1 else f"Propio · {len(own)} cosas"
    d = TS._design_of(it)
    hand = TS.hand_roles(d) if d else {}
    if hand:
        keys = [k for ks in hand.values() for k in ks]
        if set(hand) == {"team"} and set(keys) <= {"x", "y"}:
            return "hand", "El equipo, movido a mano"
        w = words(keys) or "Retocado"
        return "hand", f"{w[0].upper() + w[1:]}, a mano" if words(keys) else "Retocado a mano"
    return "all", "El de todos"


def state_label(kind: str, text: str, back) -> QWidget:
    """«Propio · mover» en violeta / «Color, a mano» en ámbar, con «Volver al de todos» debajo; o «El de todos»."""
    import theme as T
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)
    if kind == "all":
        v.addWidget(VK.note(text, "muted"))
        return box
    color = T.VIOLET_LIGHT if kind == "own" else T.WARN
    lab = QLabel(f"<b><span style='color:{color}'>{text}</span></b>")
    v.addWidget(lab)
    link = QLabel(f"<a href='back' style='color:{T.TEXT}'>Volver al de todos</a>")
    link.setToolTip("Este equipo deja lo suyo y vuelve al estilo de todos")
    link.linkActivated.connect(lambda _h: back())
    v.addWidget(link)
    return box


# ---------------------------------------------------------------------------------------------- estilo de todos
SWATCH = 26
CURVE_DEG = 1.8                                  # «Curva» en %: 100 % = medio círculo (180°)
PLACE_STEP = 0.03                                # «Más arriba / Más abajo»: un 3 % del alto


def _swatch(color: str):
    from PySide6.QtGui import QColor, QIcon
    pm = QPixmap(SWATCH, SWATCH)
    pm.fill(QColor(color))
    return QIcon(pm)


def _lighter(color: str) -> str:
    from PySide6.QtGui import QColor
    return QColor(color).lighter(150).name().upper()


def effects(colors: list) -> list:
    """Los efectos de la lista, con los colores del club: (nombre, tfx)."""
    c0 = (colors or ["#000000"])[0]
    c1 = colors[1] if len(colors or []) > 1 else c0
    return [("Ninguno", {"type": "none"}),
            ("Contorno del color del club", {"type": "outline", "thick": 50, "color": c0}),
            ("Sombra", {"type": "shadow", "offset": 50, "dir": 45, "blur": 0, "alpha": 40, "color": "#000000"}),
            ("Resplandor del color del club", {"type": "glow", "blur": 50, "alpha": 80, "color": c1}),
            ("Neblina del color del club", {"type": "mist", "blur": 30, "alpha": 70, "color": c0}),
            ("3D", {"type": "extrude", "depth": 50, "dir": 45, "color": "#05070F"}),
            ("Neón", {"type": "neon", "amount": 50})]


class _Slider(QWidget):
    """«Alto  27 %» y su barra."""
    moved = Signal(int)

    def __init__(self, name: str, lo: int, hi: int):
        from PySide6.QtWidgets import QSlider
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        h = QHBoxLayout()
        h.addWidget(QLabel(name))
        h.addStretch(1)
        self.num = QLabel("")
        h.addWidget(self.num)
        v.addLayout(h)
        self.bar = QSlider(Qt.Horizontal)
        self.bar.setRange(lo, hi)
        self.bar.valueChanged.connect(self._changed)
        v.addWidget(self.bar)

    def _changed(self, x: int) -> None:
        self.num.setText(f"{x} %")
        self.moved.emit(x)

    def set(self, x: float) -> None:
        self.bar.blockSignals(True)
        self.bar.setValue(int(round(x)))
        self.bar.blockSignals(False)
        self.num.setText(f"{self.bar.value()} %")


class StylePage(QWidget):
    """«Estilo de todos» (pestaña de la ventana de la serie): la palabra de todos los carteles, con vista previa al
    momento. Nada cambia en los carteles hasta «Ver y aplicar a todos…». `owner` = la ventana de la serie (su `s` y
    `cfg_dir`). `sync` = todo en el acto (pruebas)."""

    def __init__(self, owner, sync: bool = False):
        from PySide6.QtWidgets import QComboBox, QFontComboBox, QMenu
        super().__init__()
        self.owner, self.sync = owner, sync
        self.touched: dict = {}                    # lo cambiado aquí: clave → valor (de «la palabra»)
        self.extra: dict = {}                      # otras capas de un estilo guardado
        self.base: dict = {}                       # cómo está ahora la palabra (para enseñarla)
        self.selected = None
        self.job = None
        self.strip_job = None
        self.thumbs: dict = {}
        self._timer = QTimer(self, singleShot=True, interval=250, timeout=self.preview)
        root = QVBoxLayout(self)
        body = QHBoxLayout()
        left = QFrame()
        left.setObjectName("wsCard")
        left.setFixedWidth(320)
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel("Letra"))
        self.font = QFontComboBox()
        self.font.currentFontChanged.connect(lambda f: self.set_key("font", f.family()))
        lv.addWidget(self.font)
        self.cap = _Slider("Alto", 10, 60)
        self.cap.moved.connect(lambda x: self.set_key("cap", round(x / 100, 4)))
        self.width = _Slider("Ancho", 60, 140)
        self.width.moved.connect(lambda x: self.set_key("letter_w", round(x / 100, 3)))
        self.space = _Slider("Separación", -10, 60)
        self.space.moved.connect(lambda x: self.set_key("spacing", round(x / 5, 2)))
        for w in (self.cap, self.width, self.space):
            lv.addWidget(w)
        lv.addWidget(_block("COLOR"))
        self.swatches = QHBoxLayout()
        lv.addLayout(self.swatches)
        lv.addWidget(QLabel("Efecto"))
        self.fx = QComboBox()
        self.fx.activated.connect(lambda i: self.set_key("tfx", copy.deepcopy(self.fx.itemData(i))))
        lv.addWidget(self.fx)
        lv.addWidget(_block("FORMA"))
        shapes = QHBoxLayout()
        self.shape_group = QButtonGroup(self)
        self.shape_btns = {}
        for k, name in (("flat", "Recta"), ("arc", "Arco"), ("valley", "Valle"), ("wave", "Onda")):
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            self.shape_group.addButton(b)
            self.shape_btns[k] = b
            shapes.addWidget(b)
            b.clicked.connect(lambda _=False, k=k: self.set_shape(k))
        lv.addLayout(shapes)
        self.curve = _Slider("Curva", 0, 100)
        self.curve.moved.connect(lambda _x: self.set_shape(None))
        lv.addWidget(self.curve)
        lv.addWidget(_block("SITIO"))
        place = QFrame()
        place.setObjectName("segBar")
        ph = QHBoxLayout(place)
        ph.setContentsMargins(2, 2, 2, 2)
        self.place_group = QButtonGroup(self)
        self.place_btns = {}
        for k, name in (("up", "Más arriba"), ("same", "Como está"), ("down", "Más abajo")):
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            self.place_group.addButton(b)
            self.place_btns[k] = b
            ph.addWidget(b)
            b.clicked.connect(lambda _=False, k=k: self.set_place(k))
        lv.addWidget(place)
        lv.addStretch(1)
        body.addWidget(left)
        right = QFrame()
        right.setObjectName("wsCard")
        rv = QVBoxLayout(right)
        self.big = QLabel()
        self.big.setAlignment(Qt.AlignCenter)
        self.big.setMinimumHeight(300)
        rv.addWidget(self.big, 1)
        self.strip = QHBoxLayout()
        rv.addLayout(self.strip)
        self.strip_btns: dict = {}
        body.addWidget(right, 1)
        root.addLayout(body, 1)
        foot = QHBoxLayout()
        self.saved_btn = VK.button("Estilos guardados ▾", "ghost")
        self.saved_menu = QMenu(self)
        self.saved_menu.aboutToShow.connect(self._fill_saved)
        self.saved_btn.setMenu(self.saved_menu)
        foot.addWidget(self.saved_btn)
        self.save_btn = VK.button("Guardar este estilo…", "ghost")
        self.save_btn.clicked.connect(self.save_style)
        foot.addWidget(self.save_btn)
        foot.addWidget(VK.note("Se ve al momento. Tus carteles no cambian hasta aplicarlo.", "muted"), 1)
        self.back_btn = VK.button("Volver al de antes", "ghost")
        self.back_btn.clicked.connect(self.back)
        foot.addWidget(self.back_btn)
        self.apply_btn = VK.button("Ver y aplicar a todos…", "primary")
        self.apply_btn.clicked.connect(self.apply_all)
        foot.addWidget(self.apply_btn)
        root.addLayout(foot)

    # ---------------------------------------------------------------- estado
    @property
    def s(self) -> dict:
        return self.owner.s

    def part(self) -> dict:
        out = copy.deepcopy(self.extra)
        if self.touched:
            out.setdefault("word", {}).update(copy.deepcopy(self.touched))
        return out

    def value(self, k: str):
        return self.touched[k] if k in self.touched else self.base.get(k)

    def reload(self) -> None:
        """Lee cómo está la palabra (del primer cartel montado) y pone los mandos."""
        self.base = {}
        for it in self.s["items"]:
            d = TS._design_of(it)
            if d:
                self.base = TS.style_now(d, "word")
                break
        if self.selected not in {it["id"] for it in self.s["items"]}:
            self.selected = self.s["items"][0]["id"] if self.s["items"] else None
        self._sync_controls()
        self._build_strip()
        self.schedule()

    def _sync_controls(self) -> None:
        from PySide6.QtGui import QFont
        cols = list(self.s.get("colors") or [])
        self.font.blockSignals(True)
        self.font.setCurrentFont(QFont(self.value("font") or "Impact"))
        self.font.blockSignals(False)
        self.cap.set((self.value("cap") or 0.25) * 100)
        self.width.set((self.value("letter_w") or 1.0) * 100)
        self.space.set((self.value("spacing") or 0) * 5)
        while self.swatches.count():
            w = self.swatches.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for c in dict.fromkeys(cols + ["#FFFFFF", "#F2C230"]):
            b = QPushButton()
            b.setIcon(_swatch(c))
            b.setObjectName("flat")
            b.setToolTip(c)
            b.setCheckable(True)
            b.setChecked((self.value("color") or "").upper() == c.upper())
            b.clicked.connect(lambda _=False, c=c: self.set_color(c))
            self.swatches.addWidget(b)
        self.grad = QCheckBox("Degradado")
        self.grad.setChecked(bool(self.value("grad")))
        self.grad.toggled.connect(lambda _on: self.set_color(self.value("color") or "#FFFFFF"))
        self.swatches.addWidget(self.grad)
        self.swatches.addStretch(1)
        self.fx.clear()
        cur = self.value("tfx") or {"type": "none"}
        for name, t in effects(cols):
            self.fx.addItem(name, t)
            if t["type"] == cur.get("type") and t.get("color", "") == cur.get("color", ""):
                self.fx.setCurrentIndex(self.fx.count() - 1)
        curve = float(self.value("curve") or 0)
        wave = self.value("wave")
        if isinstance(wave, dict) and float(wave.get("amount") or 0) > 0:
            self.curve.set(float(wave["amount"]))
            self.shape_btns["wave"].setChecked(True)
        else:
            self.curve.set(abs(curve) / CURVE_DEG)
            self.shape_btns["flat" if abs(curve) < 1 else ("arc" if curve > 0 else "valley")].setChecked(True)
        y, y0 = self.touched.get("y"), self.base.get("y")
        self.place_btns["same" if y is None or y0 is None or abs(y - y0) < 1e-4
                        else ("up" if y < y0 else "down")].setChecked(True)

    def set_key(self, k: str, v) -> None:
        if v is None:
            self.touched.pop(k, None)
        else:
            self.touched[k] = v
        self.schedule()

    def set_color(self, c: str) -> None:
        self.set_key("color", c)
        self.set_key("grad", {"c1": _lighter(c), "c2": c, "angle": 90.0} if self.grad.isChecked() else False)

    def set_shape(self, k: str | None) -> None:
        if k is None:
            k = next((n for n, b in self.shape_btns.items() if b.isChecked()), "flat")
        deg = round(self.curve.bar.value() * CURVE_DEG, 1)
        if k != "flat" and deg < 1:                 # Arco sin curva: una curva de partida
            deg = 17 * CURVE_DEG
            self.curve.set(17)
        if k == "wave":                             # Onda: la barra de la curva da lo alta que es
            self.set_key("curve", 0.0)
            self.set_key("wave", {"amount": float(min(100, max(5, self.curve.bar.value()))), "waves": 1.5,
                                  "phase": 0.0})
            return
        self.set_key("wave", False)
        self.set_key("curve", 0.0 if k == "flat" else (deg if k == "arc" else -deg))

    def set_place(self, k: str) -> None:
        y0 = self.base.get("y")
        if k == "same" or y0 is None:
            self.set_key("y", None)
        else:
            self.set_key("y", round(y0 + (-PLACE_STEP if k == "up" else PLACE_STEP), 6))

    def back(self) -> None:
        """«Volver al de antes»: lo que no has aplicado se olvida."""
        self.touched, self.extra = {}, {}
        self._sync_controls()
        self.schedule()

    # ---------------------------------------------------------------- vista previa
    def schedule(self) -> None:
        if self.sync:
            self.preview()
        else:
            self._timer.start()

    def _build_strip(self) -> None:
        while self.strip.count():
            w = self.strip.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.strip_btns = {}
        group = QButtonGroup(self)
        for it in self.s["items"]:
            b = QPushButton()
            b.setObjectName("flat")
            b.setCheckable(True)
            b.setToolTip(TS.label(self.s, it))
            b.setChecked(it["id"] == self.selected)
            b.clicked.connect(lambda _=False, i=it["id"]: self.pick(i))
            group.addButton(b)
            self.strip_btns[it["id"]] = b
            self.strip.addWidget(b)
        self.strip.addStretch(1)

    def pick(self, item: str) -> None:
        self.selected = item
        if item in self.thumbs:
            self._show_big(self.thumbs[item][1])
        self.schedule()

    def _show_big(self, img) -> None:
        if img is not None:
            h = max(200, self.big.height() - 10)
            self.big.setPixmap(pixmap(img).scaledToHeight(h, Qt.SmoothTransformation))

    def preview(self) -> None:
        """El elegido en grande enseguida; luego todos en la tira."""
        for j in (self.job, self.strip_job):
            if j is not None:
                j.cancel()
        if not self.selected:
            return
        s, cfg, part, sel = copy.deepcopy(self.s), self.owner.cfg_dir, self.part(), self.selected

        def big(progress, cancel):
            rows = TS.style_preview(s, part, cfg, items={sel}, cancel=cancel)
            return render_thumb(rows[0]["after"], 900) if rows else None

        def strip(progress, cancel):
            rows = TS.style_preview(s, part, cfg, cancel=cancel)
            return {r["item"]: (render_thumb(r["after"], 120), None) for r in rows}

        def big_done(img):
            self.job = None
            if img is not None:
                self.thumbs.setdefault(sel, (None, None))
                self.thumbs[sel] = (self.thumbs[sel][0], img)
                self._show_big(img)
            self.strip_job = run_job(self, strip, strip_done, lambda e: None, sync=self.sync)

        def strip_done(res):
            self.strip_job = None
            from PySide6.QtCore import QSize
            for i, (small, _b) in res.items():
                self.thumbs[i] = (small, self.thumbs.get(i, (None, None))[1] if i == sel else None)
                b = self.strip_btns.get(i)
                if b is not None and small is not None:
                    b.setIcon(QPixmap.fromImage(small))
                    b.setIconSize(QSize(small.width(), small.height()))
        self.job = run_job(self, big, big_done, lambda e: None, sync=self.sync)

    # ---------------------------------------------------------------- guardar y aplicar
    def _fill_saved(self) -> None:
        self.saved_menu.clear()
        for n, kind in TS.style_list(self.owner.cfg_dir):
            self.saved_menu.addAction(n + ("  · de fábrica" if kind == "factory" else ""),
                                      lambda n=n: self.use_named(n))

    def use_named(self, name: str) -> None:
        part = TS.named_part(self.owner.cfg_dir, name, self.s)
        self.touched = {k: v for k, v in (part.pop("word", None) or {}).items() if v is not None}
        self.extra = part
        self._sync_controls()
        self.schedule()

    def save_style(self) -> "SaveStyleDialog":
        """«Guardar este estilo…»: la ventana de guardar con nombre; «Usar este» lo trae aquí."""
        dlg = SaveStyleDialog(self, self.owner.cfg_dir, self.s, self.part(), self.selected, sync=self.sync)
        dlg.finished.connect(lambda _r: dlg.chosen and self.use_named(dlg.chosen))
        if not self.sync:
            dlg.open()
        return dlg

    def apply_all(self) -> "ApplyDialog | None":
        part = self.part()
        if not part:
            QMessageBox.information(self, "Ver y aplicar a todos", "Aún no has cambiado nada del estilo.")
            return None
        TS.save(self.s, self.owner.cfg_dir)
        dlg = ApplyDialog(self, self.owner.cfg_dir, self.s, None, part, sync=self.sync)
        dlg.applied.connect(lambda _step: self._applied())
        dlg.finished.connect(lambda _r: self.reload())
        if not self.sync:
            dlg.open()
        return dlg

    def _applied(self) -> None:
        self.touched, self.extra = {}, {}


# ---------------------------------------------------------------------------------------------- guardar con nombre
OTHER_CLUB = ["#1E7A4C", "#F4F1E8"]             # colores de un club cualquiera, para ver cómo quedaría


def font_licence(cfg_dir: str, family: str) -> tuple[str, str, str]:
    """(kind ok|warn, título, frase) sobre la letra: viene con Windows, es tuya y libre, solo de uso personal…"""
    try:
        import graphics_online as O
        from graphics_elements import register_fonts
        store = O.Store(cfg_dir)
        meta = O.font_meta(store)
        for p in O.user_font_files(store):
            if family in register_fonts(store, [p]):
                lic = meta.get(os.path.basename(p), {}).get("lic", "?")
                if lic == "personal":
                    return ("warn", "La letra es solo de uso personal",
                            "Según su léeme. Para un cliente o para publicarlo, compra la licencia o cambia la letra.")
                if lic == "libre":
                    return "ok", "La letra es tuya y libre", "Su léeme dice que vale para clientes."
                return ("warn", "No se sabe la licencia de la letra",
                        "Es una fuente tuya sin léeme claro: compruébalo antes de usarla para un cliente.")
    except Exception:                               # noqa: BLE001 - sin fuentes propias: la de siempre
        pass
    return "ok", "La letra viene con Windows", "Si fuera solo de uso personal, lo diría aquí."


def other_part(s: dict, part: dict, club_colors: bool) -> tuple[dict, dict]:
    """(serie de otro club, `part` para ella): el estilo de `s` llevado a un club con otros colores."""
    st = TS.merge_style(s.get("style"), part)
    other = copy.deepcopy(s)
    other["colors"] = list(OTHER_CLUB)
    other.pop("style", None)
    if club_colors:
        st = TS._tokens(TS._tokens(st, TS._colors(s, {}), True), TS._colors(other, {}), False)
    return other, st


class SaveStyleDialog(QDialog):
    """«Guardar el estilo con nombre» (hoja 5): nombre, si los colores siguen al club que lo use, qué guarda, la
    licencia de la letra, cómo quedaría en otro club y tus estilos. `chosen` = el estilo elegido de la lista."""

    def __init__(self, parent, cfg_dir: str, s: dict, part: dict, item: str | None = None, sync: bool = False):
        from PySide6.QtWidgets import QLineEdit, QRadioButton
        super().__init__(parent)
        self.setWindowTitle("Guardar el estilo con nombre")
        self.cfg_dir, self.s, self.part, self.sync = cfg_dir, s, part, sync
        self.item = item or (s["items"][0]["id"] if s["items"] else None)
        self.saved = None
        self.chosen = None
        self.job = None
        self.resize(1180, 700)
        root = QVBoxLayout(self)
        title = QLabel("Guardar el estilo con nombre")
        title.setObjectName("h1")
        root.addWidget(title)
        body = QHBoxLayout()
        left = QFrame()
        left.setObjectName("wsCard")
        left.setFixedWidth(340)
        lv = QVBoxLayout(left)
        lv.addWidget(_block("GUARDAR ESTE ESTILO"))
        lv.addWidget(VK.note("Nombre", "muted"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Arco dorado, Temporada 26/27…")
        self.name.textChanged.connect(self._name_changed)
        lv.addWidget(self.name)
        lv.addWidget(_block("LOS COLORES"))
        self.club = QRadioButton("Los del club que lo use")
        self.fixed = QRadioButton("Siempre estos")
        self.colors_group = QButtonGroup(self)          # cada uno en su tarjeta: el grupo los hace excluyentes
        self.colors_group.addButton(self.club)
        self.colors_group.addButton(self.fixed)
        self.club.setChecked(True)
        for rb, why in ((self.club, "La letra, el contorno y la raya cambian con cada club."),
                        (self.fixed, "Estos colores, sea el club que sea.")):
            card = QFrame()
            card.setObjectName("wsNotice")
            cv = QVBoxLayout(card)
            cv.addWidget(rb)
            n = VK.note(why, "muted")
            n.setWordWrap(True)
            cv.addWidget(n)
            lv.addWidget(card)
            rb.toggled.connect(lambda on: on and self.preview())
        lv.addWidget(_block("QUÉ GUARDA"))
        what = VK.note("Letra, medidas, color, efecto, forma y sitio. Ni nombres, ni fotos, ni escudo.", "muted")
        what.setWordWrap(True)
        lv.addWidget(what)
        st = TS.merge_style(s.get("style"), part).get("word", {})
        family = st.get("font") or self._now_font()
        kind, head, line = font_licence(cfg_dir, family)
        self.licence = QFrame()
        self.licence.setObjectName("wsNotice")
        self.licence.setProperty("kind", kind)
        nv = QVBoxLayout(self.licence)
        self.licence_title = QLabel(("✓  " if kind == "ok" else "⚠  ") + head)
        self.licence_title.setObjectName("noticeTitle")
        nv.addWidget(self.licence_title)
        ln = VK.note(line, "muted")
        ln.setWordWrap(True)
        nv.addWidget(ln)
        lv.addWidget(self.licence)
        lv.addStretch(1)
        self.save_btn = VK.button("Guardar el estilo", "primary")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.save)
        lv.addWidget(self.save_btn)
        body.addWidget(left)
        right = QFrame()
        right.setObjectName("wsCard")
        rv = QVBoxLayout(right)
        rv.addWidget(_block("ASÍ QUEDARÍA EN OTRO CLUB"))
        pics = QHBoxLayout()
        self.here, self.there = QLabel(), QLabel()
        self.here_cap = VK.note("Este club", "muted")
        self.there_cap = VK.note("Otro club, con sus colores", "muted")
        for pic, cap in ((self.here, self.here_cap), (self.there, self.there_cap)):
            col = QVBoxLayout()
            col.addWidget(pic)
            col.addWidget(cap)
            pics.addLayout(col)
        pics.addStretch(1)
        rv.addLayout(pics)
        rv.addWidget(_block("TUS ESTILOS"))
        self.cards = QHBoxLayout()
        rv.addLayout(self.cards)
        rv.addStretch(1)
        body.addWidget(right, 1)
        root.addLayout(body, 1)
        self.preview()

    def _now_font(self) -> str:
        for it in self.s["items"]:
            d = TS._design_of(it)
            if d:
                return TS.style_now(d, "word").get("font", "")
        return ""

    def _name_changed(self, t: str) -> None:
        self.save_btn.setEnabled(bool(t.strip()))
        if self.cards.count():
            first = self.cards.itemAt(0).widget()
            if first is not None and hasattr(first, "cap"):
                first.title.setText(t.strip() or "Este estilo")

    def club_colors(self) -> bool:
        return self.club.isChecked()

    def preview(self) -> None:
        if self.job is not None:
            self.job.cancel()
        if not self.item:
            return
        s, cfg, part, item, club = copy.deepcopy(self.s), self.cfg_dir, copy.deepcopy(self.part), self.item, \
            self.club_colors()

        def work(progress, cancel):
            def one(ser, prt, side):
                rows = TS.style_preview(ser, prt, cfg, items={item}, cancel=cancel)
                return render_thumb(rows[0]["after"], side) if rows else None
            here = one(s, part, 420)
            other, st = other_part(s, part, club)
            there = one(other, {r: kv for r, kv in st.items()}, 420)
            cards = [("now", "", one(s, part, 200))]
            for name, kind in TS.style_list(cfg)[:5]:
                cards.append((name, kind, one(s, TS.named_part(cfg, name, s), 200)))
            return here, there, cards
        self.job = run_job(self, work, self._shown, lambda e: None, sync=self.sync)

    def _shown(self, res) -> None:
        self.job = None
        here, there, cards = res
        for lab, img in ((self.here, here), (self.there, there)):
            if img is not None:
                lab.setPixmap(pixmap(img).scaledToWidth(380, Qt.SmoothTransformation))
        self.there_cap.setText("Otro club, con sus colores" if self.club_colors() else "Otro club, con estos colores")
        while self.cards.count():
            w = self.cards.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for name, kind, img in cards:
            self.cards.addWidget(self._card(name, kind, img))
        self.cards.addStretch(1)

    def _card(self, name: str, kind: str, img) -> QFrame:
        c = QFrame()
        c.setObjectName("wsNotice" if kind == "" else "wsCard")
        if kind == "":
            c.setProperty("kind", "ok")
        v = QVBoxLayout(c)
        pic = QLabel()
        if img is not None:
            pic.setPixmap(pixmap(img).scaledToWidth(170, Qt.SmoothTransformation))
        v.addWidget(pic)
        c.title = QLabel(self.name.text().strip() or "Este estilo" if kind == "" else name)
        c.title.setObjectName("noticeTitle")
        v.addWidget(c.title)
        c.cap = VK.note({"": "Sin guardar", "factory": "De fábrica", "mine": "Tuyo"}[kind], "muted")
        v.addWidget(c.cap)
        if kind:
            use = VK.button("Usar este", "ghost", tip="Llevarlo a «Estilo de todos» para verlo y aplicarlo")
            use.clicked.connect(lambda _=False, n=name: self.choose(n))
            v.addWidget(use)
        if kind == "mine":
            rm = VK.button("Borrar", "flat")
            rm.clicked.connect(lambda _=False, n=name: self.delete(n))
            v.addWidget(rm)
        return c

    def choose(self, name: str) -> None:
        self.chosen = name
        self.accept()

    def delete(self, name: str, ask: bool = True) -> None:
        if ask and QMessageBox.question(self, "Borrar el estilo", f"¿Borrar el estilo «{name}»? Los carteles que ya "
                                        "lo tienen no cambian.") != QMessageBox.Yes:
            return
        TS.delete_named(self.cfg_dir, name)
        self.preview()

    def save(self, ask: bool = True) -> str | None:
        name = TS.safe_name(self.name.text())
        if not self.name.text().strip():
            return None
        if ask and name in TS.named_styles(self.cfg_dir) and QMessageBox.question(
                self, "Guardar el estilo", f"Ya tienes un estilo «{name}». ¿Sustituirlo?") != QMessageBox.Yes:
            return None
        tmp = dict(self.s, style=TS.merge_style(self.s.get("style"), self.part))
        self.saved = TS.save_named(self.cfg_dir, name, tmp, club_colors=self.club_colors())
        self.preview()
        self.save_btn.setText("Guardado ✓")
        return self.saved

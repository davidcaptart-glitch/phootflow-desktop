"""LETRA (D-540): «Probar» y «Guardar». La letra escrita en grande, en pequeño, en un párrafo y en cursiva; su nombre, su licencia y lo que lleva de verdad.

Guardar la escribe en «Mías» de PhootFlow y se puede usar al momento. En las fuentes del equipo solo se pone si la persona lo pide."""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QTransform
from PySide6.QtWidgets import QFileDialog, QLineEdit, QMenu, QPushButton, QVBoxLayout, QWidget

import font_files as FX
import font_letters as F
import font_mine as FN
import font_model as FM
import font_start_ui as FS
import theme as T
from jewelry import ui_kit as K
from settings_link import tr

LINES = ("Travesía de invierno", "Salida a las 10.00", "El mar no espera a nadie")
PARA = ("La salida es en el muelle viejo, junto al faro.", "Trae ropa de abrigo, agua y ganas de remar.", "Si sopla norte, lo dejamos para el domingo.")
BLOCK = "REGATA NORTE"


class TryView(QWidget):
    """La letra puesta a trabajar. Lo que se escribe en «Probar con» sustituye a los titulares."""

    def __init__(self, letters):
        super().__init__()
        self.lt, self.text = letters, ""
        self.setAccessibleName(tr("La letra escrita en varios tamaños"))
        letters.changed.connect(self.update)
        letters.live.connect(self.update)

    def paintEvent(self, _e) -> None:
        f, gl = self.lt.f, self.lt.glyphs
        if f is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ink, soft = QColor(T.TEXT_STRONG), QColor(T.TEXT_SOFT)
        W, H = self.width() - 52, self.height()
        k = min(1.0, W / 1330, H / 880)
        x, y = 40.0, 18 * k

        def cap(text):
            nonlocal y
            font = T.ui_font(T.UI_TEXT, 12)
            font.setWeight(QFont.Bold)
            p.setFont(font)
            p.setPen(soft)
            p.drawText(QRectF(x, y, 400, 18), Qt.AlignVCenter, text)
            y += 20

        def write(text, px, color=ink):
            nonlocal y
            q, w = FM.line(f, gl, text, px)
            s = min(1.0, W / max(1.0, w))
            p.fillPath(QTransform(s, 0, 0, s, x, y + px * .98).map(q), color)
            y += px * 1.24
        for text, px in zip((self.text,) * 3 if self.text else LINES, (128, 74, 48)):
            px = round(px * k)
            cap(tr("{n} px").format(n=px))
            write(text, px)
            y += 10 * k
        cap(tr("En párrafo").upper())
        for text in PARA:
            write(text, max(14, round(31 * k)))
        y += 14 * k
        r = QRectF(x, y, W, H - y - 10)
        if r.height() > 60:                                               # al revés: tinta de papel sobre papel de tinta, y en cursiva
            p.setPen(Qt.NoPen)
            p.setBrush(ink)
            p.drawRoundedRect(r, 14, 14)
            text = self.text.upper() if self.text else BLOCK
            slant = 0 if f["spec"].get("sl") else 12
            q, w = FM.line(f, gl, text, 100, slant)
            s = min(r.width() * .62 / max(1.0, w), r.height() * .34 / (F.CAP / 10))
            p.fillPath(QTransform(s, 0, 0, s, r.center().x() - w * s / 2, r.center().y() + F.CAP / 20 * s).map(q), QColor(T.SURFACE))


class Keeper(QObject):
    """Guarda la letra: comprueba el nombre, la escribe a ratos y, al acabar, la deja lista para usar."""
    changed = Signal()
    saved = Signal(str)                   # la familia, ya puesta en PhootFlow

    def __init__(self, letters):
        super().__init__(letters)
        self.lt, self.store = letters, FS.store_of(letters.view)
        self.turns = FS.Turns(self)
        self.turns.step.connect(self._step)
        self.turns.done.connect(self._done)
        self.busy, self.said, self.system, self.job = None, None, False, None
        self._names, self._uses = None, None

    @property
    def mine(self) -> dict:
        """Lo que se guardó de esta letra la última vez: {file, family, style}."""
        m = (self.lt.doc or {}).get("font_saved")
        return m if isinstance(m, dict) and os.path.isfile(os.path.join(FN.folder(self.store), str(m.get("file", "")))) else {}

    def forget(self) -> None:
        self._names = self._uses = None

    def problem(self) -> str:
        """Por qué no se puede llamar así, o «»."""
        f = self.lt.f
        own = self.mine if self.mine.get("style") == f["style"] else None
        k = (str(own), f["style"])
        if self._names is None or self._names[0] != k:
            self._names = (k, FN.taken(self.store, own, f["style"]))
        c = FN.credits_of(f)
        return FX.name_problem(f["name"], [r for x in c for r in x.get("rfn") or []], [x["family"] for x in c], self._names[1])

    def uses(self) -> list[str]:
        """Los diseños que ya llevan la que se guardó de aquí."""
        m = self.mine
        if not m:
            return []
        if self._uses is None or self._uses[0] != m["family"]:
            here = os.path.normcase(os.path.abspath(self.lt.view.path or "."))
            self._uses = (m["family"], [p for p in FN.used_by(self.lt.view.cfg_dir, m["family"]) if os.path.normcase(os.path.abspath(p)) != here])
        return self._uses[1]

    # ---- guardar
    def save(self) -> None:
        f, m = self.lt.f, self.mine
        if self.busy is not None or f is None:
            return
        self._uses = None
        why = self.problem()
        if why:
            self.said = ("bad", tr("Con ese nombre no"), tr(why))
            self.changed.emit()
            return
        again = m and m.get("style") == f["style"] and m.get("family", "").lower() == f["name"].lower()
        old = os.path.join(FN.folder(self.store), m["file"]) if again else ""
        out, name = f, f["name"]
        if again and self.uses():                                         # hay diseños con ella: la de ahora se queda y esta lleva otro nombre
            name = FN.next_name(name, FN.taken(self.store, None, f["style"]))
            out = {**f, "name": name}
        self.job = {"f": out, "old": old, "next": name if out is not f else "", "path": FN.path_for(self.store, name, f["style"])}
        self._write(self.job["path"])

    def export(self, path: str) -> None:
        self.job = {"f": self.lt.f, "path": path, "only": True}
        self._write(path)

    def _write(self, path: str) -> None:
        f = self.job["f"]
        self.busy, self.said = 0.0, None
        self.turns.start(FX.build_steps(f, self.lt.glyphs, path, FN.licence_of(f), FN.credits_of(f)))
        self.changed.emit()

    def cancel(self) -> None:
        self.turns.stop()
        self.busy, self.job = None, None
        self.said = ("info", tr("Cancelado"), tr("No se ha guardado nada."))
        self.changed.emit()

    def _step(self, v: float) -> None:
        self.busy = v
        self.changed.emit()

    def _done(self, out) -> None:
        job, self.busy, self.job = self.job, None, None
        if isinstance(out, FX.FontError):
            self.said = ("bad", tr("No se ha guardado"), str(out))
            self.changed.emit()
            return
        what = tr("{n} letras y signos, {p} parejas ajustadas, {k} KB.").format(n=out["letters"], p=out["pairs"], k=max(1, round(out["bytes"] / 1024)))
        if job.get("only"):
            self.said = ("ok", tr("Exportada: {f}").format(f=os.path.basename(job["path"])), what)
            self.changed.emit()
            return
        import graphics_elements as GE
        import graphics_online as O
        f = job["f"]
        FN.note(self.store, job["path"], f, FN.licence_of(f), FN.credits_of(f))
        if job["next"]:
            O.set_font_meta(self.store, job["old"], next=job["next"])
        elif job["old"]:                                                  # nadie la usaba: la de antes sobra
            GE.forget_font(job["old"])
            O.remove_user_font(self.store, job["old"])
        GE.register_fonts(self.store, [job["path"]])
        doc, hist = self.lt.doc, self.lt.view.history
        doc["font_saved"] = {"file": os.path.basename(job["path"]), "family": f["name"], "style": f["style"]}      # no es un cambio de la letra: no se deshace
        if job["next"]:
            self.lt.step(tr("Nombre de la letra"), lambda g: {**g, "name": job["next"]})
        hist.dirty = True
        self.lt.view.save_timer.start()
        self.forget()
        more = tr("Los diseños de antes siguen con la suya: al abrirlos te preguntan si quieres la nueva.") if job["next"] else \
            tr("Ya está en la lista de fuentes de Graphics, Flow, Vector y Marca.")
        if self.system:
            more += " " + (tr("También en las fuentes de este equipo.") if self._install(job["path"]) else tr("En las fuentes de este equipo no se ha podido poner."))
        self.said = ("ok", tr("Guardada: {n}").format(n=f["name"]), f"{what} {more}")
        self.changed.emit()
        self.saved.emit(f["name"])

    def _install(self, path: str) -> bool:
        import graphics_online as O
        try:
            return bool(O.windows_install(path))
        except OSError:
            return False


class SavePage(QWidget):
    def __init__(self, keeper: Keeper, view: TryView, tone: str):
        super().__init__()
        self.k, self.lt, self.tone = keeper, keeper.lt, tone
        lt = self.lt
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(7)
        say = K.VK.Words(tr("Guardada, vale en todo PhootFlow"))
        say.setObjectName("muted")
        v.addWidget(say)
        self.probe = QLineEdit(view.text)
        self.probe.setPlaceholderText(tr("Probar con… (escribe lo que quieras)"))
        self.probe.setAccessibleName(tr("Probar con"))
        self.probe.setClearButtonEnabled(True)
        self.probe.textChanged.connect(lambda t: (setattr(view, "text", t.strip()), view.update()))
        v.addWidget(self.probe)
        v.addWidget(K.title(tr("Nombre")))
        self.name = QLineEdit()
        self.name.setMaxLength(60)
        self.name.setAccessibleName(tr("Nombre de la letra"))
        self.name.editingFinished.connect(self._named)
        v.addWidget(self.name)
        self.why = K.VK.Words("")
        self.why.setStyleSheet(f"color: {T.DANGER};")
        v.addWidget(self.why)
        self.style = QPushButton()
        self.style.setObjectName("ghost")
        self.style.clicked.connect(self._styles)
        v.addWidget(self._with(tr("Estilo"), self.style))
        self.came, self.lic = K.line(tr("Viene de")), K.line(tr("Licencia"), "", T.OK)
        v.addWidget(self.came)
        v.addWidget(self.lic)
        v.addWidget(K.title(tr("Lo que lleva")))
        self.n_all, self.n_es, self.n_pairs = K.line(tr("Letras y signos")), K.line(tr("Tildes, ñ y ç")), K.line(tr("Parejas ajustadas (AV, To…)"))
        for w in (self.n_all, self.n_es, self.n_pairs):
            v.addWidget(w)
        self.air = K.Dial(tone, tr("Aire entre letras"), 0, 140, 1, "", 0)
        self.air.moved.connect(lambda x: lt.slide(tr("Aire entre letras"), lambda f: {**f, "gap": x}))
        self.air.done.connect(lambda x: (lt.slide(tr("Aire entre letras"), lambda f: {**f, "gap": x}), lt.stop()))
        v.addWidget(self.air)
        v.addWidget(K.title(tr("Dónde")))
        v.addWidget(K.line(tr("En «Mías» de PhootFlow"), "✓", T.OK))
        self.sys = QPushButton()
        self.sys.setObjectName("ghost")
        self.sys.setToolTip(tr("Solo si la quieres también en otros programas de este equipo"))
        self.sys.clicked.connect(self._where)
        v.addWidget(self._with(tr("En las fuentes de este equipo"), self.sys))
        self.box = QVBoxLayout()
        v.addLayout(self.box)
        from font_ui import Foot
        self.b_out, self.b_save = K.act(tr("Exportar OTF…"), self._export), K.act("", self._save, "primary")
        self.foot = Foot(self, self.b_out, self.b_save)
        v.addWidget(self.foot.gap)
        v.addStretch(1)
        self._told = None
        self.count = QTimer(self, singleShot=True, interval=160)          # contar de verdad cuesta: cuando se para
        self.count.timeout.connect(self._count)
        lt.changed.connect(self.refresh)
        lt.live.connect(self.count.start)
        keeper.changed.connect(self._news)
        self.refresh()

    @staticmethod
    def _with(name: str, b: QPushButton) -> QWidget:
        w = K.line(name)
        w.layout().replaceWidget(w.value, b)
        w.value.hide()
        return w

    def _named(self) -> None:
        name = " ".join(self.name.text().split())
        if self.lt.f is not None and name != self.lt.f["name"]:
            self.k.said = None
            self.lt.step(tr("Nombre de la letra"), lambda f: {**f, "name": name})

    def _styles(self) -> None:
        m = QMenu(self.style)
        for s in FX.STYLES:
            a = m.addAction(tr(s), lambda s=s: self.lt.step(tr("Estilo"), lambda f: {**f, "style": s}))
            a.setCheckable(True)
            a.setChecked(self.lt.f["style"] == s)
        m.setToolTipsVisible(True)
        m.exec(self.style.mapToGlobal(self.style.rect().bottomLeft()))

    def _where(self) -> None:
        m = QMenu(self.sys)
        for text, on in ((tr("No"), False), (tr("Sí, instalarla al guardar"), True)):
            m.addAction(text, lambda on=on: self.system(on))
        m.exec(self.sys.mapToGlobal(self.sys.rect().bottomLeft()))

    def system(self, on: bool) -> None:
        """Instalarla en el equipo es sacar el archivo: lo mismo que exportarla."""
        import free_export as FE
        import free_export_ui as FEU
        if not (on and FEU.deny(self, "vector", FE.VECTOR, tr("Instalar la fuente en el equipo"))):
            self.k.system = on
        self.refresh()

    def _save(self) -> None:
        if self.k.busy is not None:
            self.k.cancel()
            return
        self._named()
        self.k.save()

    def _export(self) -> None:
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self, "vector", FE.VECTOR, tr("Exportar en OTF")):
            return
        f = self.lt.f
        p, _ = QFileDialog.getSaveFileName(self, tr("Exportar OTF"), FX.file_name(f["name"], f["style"]), "OpenType (*.otf)")
        if p:
            self.k.export(p if p.lower().endswith(".otf") else p + ".otf")

    def refresh(self) -> None:
        f = self.lt.f
        self.setEnabled(f is not None)
        if f is None:
            return
        if not self.name.hasFocus() or not self.name.isModified():
            self.name.setText(f["name"])
        self.style.setText(tr(f["style"]) + "  ▾")
        self.came.value.setText(tr(FN.comes_from(f)))
        self.lic.value.setText(tr(FX.LIC_NAME[FN.licence_of(f)]))
        self.sys.setText((tr("Sí") if self.k.system else tr("No")) + "  ▾")
        if not self.air.slider.isSliderDown():
            self.air.set(f["gap"])
        self.count.start()
        self._news()

    def _count(self) -> None:
        """Las cifras salen de la propia letra, contadas."""
        f, gl = self.lt.f, self.lt.glyphs
        if f is None or not self.isVisible():
            return
        have = [c for c in self.lt.chars() if not FM.rough(f, gl, c)[0].isEmpty()]
        lost = [c for c in F.SPANISH if c not in have]
        self.n_all.value.setText(str(len(have)))
        self.n_es.value.setText("✓ " + tr("completas") if not lost else tr("faltan {l}").format(l=" ".join(lost)))
        self.n_es.value.setStyleSheet(f"color: {T.WARN if lost else T.OK}; font-weight: 600;")
        self.n_pairs.value.setText(str(len(FM.kern(f, gl))))

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.k.forget()
        self.refresh()

    def _news(self) -> None:
        f, k = self.lt.f, self.k
        if f is None:
            return
        busy = k.busy is not None
        self.b_save.setText(tr("Cancelar") if busy else tr("Guardar en «Mías»"))
        self.b_out.setEnabled(not busy)
        if not self.isVisible():
            return
        from font_ui import put
        why = "" if busy else k.problem()
        put(self.why, tr(why) if why and why != "Ponle un nombre." else "")
        self.why.setVisible(bool(self.why.text()))
        bad, uses, out = self.lt.bad, k.uses(), []
        if busy:
            out.append(("info", tr("Guardando… {n} %").format(n=round(k.busy * 100)), ""))
        elif k.said:
            out.append(k.said)
        if bad and not busy:
            out.append(("warn", tr("1 letra no encaja") if len(bad) == 1 else tr("{n} letras no encajan").format(n=len(bad)),
                        tr("Se guardan tal como están en una de las de partida. Míralas en «Puntos».")))
        if uses and not busy and not (k.said and k.said[0] == "ok"):
            n = tr("Ya la usa 1 diseño") if len(uses) == 1 else tr("Ya la usan {n} diseños").format(n=len(uses))
            out.append(("info", n, tr("Si la cambias, no cambian solos: se guarda con un número detrás y, al abrirlos, te preguntan.")))
        if out != self._told:
            self._told = out
            while self.box.count():
                w = self.box.takeAt(0).widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
            for x in out:
                self.box.addWidget(K.Notice(*x))
            if k.said and self.foot.area is not None:                     # lo que ha pasado al guardar no se queda por debajo del corte
                QTimer.singleShot(60, self, lambda: self.foot.area.verticalScrollBar().setValue(self.foot.area.verticalScrollBar().maximum()))

"""LETRA (D-540): «Partir de». Una de las nuestras, una fuente tuya cuya licencia deje cambiarla, o varias mezcladas.

`Mixer` guarda lo que se está eligiendo (nada cambia en el dibujo hasta «Usar esta mezcla») y hace a ratos lo que tarda: leer los archivos y mezclar los
contornos. Solo con las nuestras se mezclan las medidas y sale al momento."""
from __future__ import annotations

import hashlib
import os
import time

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QTransform
from PySide6.QtWidgets import QAbstractButton, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu, QVBoxLayout, QWidget

import font_files as FX
import font_letters as F
import font_model as FM
import theme as T
import vector_canvas as VC
from jewelry import ui_kit as K
from settings_link import tr

MAX = 4
SAMPLE = "Rega"
COUNT = {2: "Mezclas dos", 3: "Mezclas tres", 4: "Mezclas cuatro"}


def store_of(view):
    import graphics_online as O
    return O.Store(view.cfg_dir)


def catalog_licences(store) -> dict:
    """{familia: licencia} de lo que ya se bajó del catálogo, sin red."""
    import json
    try:
        with open(os.path.join(store.fonts, "catalogo.json"), encoding="utf-8") as f:
            return {str(x["family"]).lower(): str(x.get("license") or "") for x in json.load(f)["fonts"]}
    except Exception:  # noqa: BLE001 — sin catálogo, lo que diga la propia fuente
        return {}


def look(store, path: str, cats: dict | None = None) -> dict:
    """Lo que hay que saber de una fuente antes de partir de ella (`font_files.info`), con lo que PhootFlow apuntó al traerla."""
    import graphics_online as O
    meta = {}
    if os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(os.path.abspath(os.path.join(store.fonts, O.USER_FONTS))):
        meta = O.font_meta(store).get(os.path.basename(path), {})
    note = "propia" if meta.get("made") and meta.get("lic_id") == FX.OWN else meta.get("lic", "")
    fam = os.path.basename(os.path.dirname(path)).lower()
    got = FX.info(path, note, (cats if cats is not None else catalog_licences(store)).get(fam, ""))
    if meta.get("from"):
        got["credits"] = meta["from"]
    return got


def font_state(items: list[dict], glyphs: dict, bad: dict, name: str) -> tuple[dict, dict]:
    """(fuente, contornos) para el dibujo, a partir de archivos."""
    sig = hashlib.sha1(repr([(c, g["w"], g["subs"]) for c, g in sorted(glyphs.items())]).encode()).hexdigest()[:16]
    fonts = [{"family": i["name"], "share": round(i["share"], 1), **({"kind": i["key"]} if i["key"] in F.KINDS else
              {"file": i["key"], "style": i["info"].get("style", ""), "lic": i["info"]["lic"], "copyright": i["info"].get("copyright", ""), "rfn": i["info"].get("rfn", [])})} for i in items]
    f = {**FM.new(name=name), "base": {"kind": "fonts", "fonts": fonts, "sig": sig}, "spec": dict(FM.FILE_SPEC)}
    return f, {"glyphs": glyphs, "bad": bad}


class Turns(QObject):
    """Hace a ratos, sin parar la ventana, algo que va por pasos (`font_files.run`)."""
    step = Signal(float)
    done = Signal(object)                 # el resultado, o un `FontError`

    def __init__(self, parent, slice_ms: int = 14):
        super().__init__(parent)
        self.steps, self.ms = None, slice_ms
        self.clock = QTimer(self, interval=0)
        self.clock.timeout.connect(self._turn)

    def start(self, steps) -> None:
        self.stop()
        self.steps = steps
        self.clock.start()

    def stop(self) -> None:
        self.clock.stop()
        if self.steps is not None:
            self.steps.close()
        self.steps = None

    def _turn(self) -> None:
        t, v = time.perf_counter(), 0.0
        while self.steps is not None and (time.perf_counter() - t) * 1000 < self.ms:
            try:
                v = next(self.steps)
            except StopIteration as e:
                out = e.value
            except FX.FontError as e:
                out = e
            except OSError:
                out = FX.FontError(tr("No se ha podido guardar: mira si queda sitio en el disco y si la carpeta deja escribir."))
            else:
                continue
            self.steps = None
            self.clock.stop()
            self.done.emit(out)
            return
        self.step.emit(v)


class Mixer(QObject):
    """Lo elegido y lo que sale: `items` = [{key, name, share, info?}], `f`/`base` = el resultado, `busy` = lo que falta (0..1) o None."""
    changed = Signal()

    def __init__(self, letters):
        super().__init__(letters)
        self.lt = letters
        self.items: list[dict] = []
        self.f, self.base, self.busy, self.error = FM.new(), None, None, ""
        self.read: dict[str, dict] = {}                                   # letras ya leídas, por archivo
        self._seen = None
        self.turns = Turns(self)
        self.turns.done.connect(self._finish)
        self.turns.step.connect(self._progress)
        self.wait = QTimer(self, singleShot=True, interval=260)
        self.wait.timeout.connect(self._work)
        self.start_from("palo")

    # ---- elegir
    def item(self, key: str, info: dict | None = None) -> dict:
        return {"key": key, "name": tr(F.NAMES[key]) if key in F.NAMES else (info or {}).get("family") or os.path.basename(key), "share": 100.0, **({"info": info} if info else {})}

    def start_from(self, key: str, info: dict | None = None) -> None:
        self.items = [self.item(key, info)]
        self.make()

    def add(self, key: str, info: dict | None = None) -> None:
        if len(self.items) >= MAX or any(i["key"] == key for i in self.items):
            return
        n = len(self.items)
        for i in self.items:
            i["share"] *= n / (n + 1)
        self.items.append({**self.item(key, info), "share": 100 / (n + 1)})
        self._round()
        self.make()

    def drop(self, key: str) -> None:
        if len(self.items) > 1:
            self.items = [i for i in self.items if i["key"] != key]
            t = sum(i["share"] for i in self.items)
            for i in self.items:
                i["share"] = i["share"] * 100 / t if t else 100 / len(self.items)
            self._round()
            self.make()

    def toggle(self, key: str) -> None:
        """Tocar una de las nuestras: con una sola, se cambia por ella; con varias, entra o sale."""
        if any(i["key"] == key for i in self.items):
            self.drop(key)
        elif len(self.items) == 1:
            self.start_from(key)
        else:
            self.add(key)

    def share(self, key: str, v: float) -> None:
        """Una sube y las demás bajan lo que les toca: siempre suman 100."""
        me = next(i for i in self.items if i["key"] == key)
        rest = [i for i in self.items if i is not me]
        if not rest:
            return
        t = sum(i["share"] for i in rest)
        me["share"] = float(v)
        for i in rest:
            i["share"] = (100 - v) * (i["share"] / t if t > .01 else 1 / len(rest))
        self._round()
        self.make()

    def _round(self) -> None:
        for i in self.items:
            i["share"] = float(round(i["share"]))
        big = max(self.items, key=lambda i: i["share"])
        big["share"] += 100 - sum(i["share"] for i in self.items)

    # ---- lo que sale
    def own(self) -> bool:
        return all(i["key"] in F.KINDS for i in self.items)

    def licence(self) -> tuple[str, str]:
        return FX.combined([i["info"]["lic"] if "info" in i else FX.OWN for i in self.items])

    def make(self) -> None:
        self.stop()
        self.error = ""
        if self.own():
            self.busy, self.base = None, None
            self.f = FM.new([(i["key"], i["share"]) for i in self.items])
        else:
            self.busy = 0.0
            self.wait.start()
        self.changed.emit()

    def _work(self) -> None:
        self.turns.start(self._steps([dict(i) for i in self.items], (self.lt.doc or {}).get("name") or tr("Sin nombre")))

    def _steps(self, items: list[dict], name: str):
        src, n = [], len(items)
        for k, i in enumerate(items):
            if i["key"] not in self.read:
                got = yield from _scaled(FX.own_steps(i["key"]) if i["key"] in F.KINDS else FX.read_steps(i["key"]), k / n * .6, .6 / n)
                self.read[i["key"]] = got
            src.append((i["name"], self.read[i["key"]], i["share"]))
        glyphs, bad = yield from _scaled(FX.mix_steps(src), .6, .4)
        return font_state(items, glyphs, bad, name)

    def _progress(self, v: float) -> None:
        self.busy = v
        self.changed.emit()

    def _finish(self, out) -> None:
        self.busy = None
        if isinstance(out, FX.FontError):                                 # la que no se puede leer sale de la mezcla, y se dice
            self.items = [i for i in self.items if i["key"] in self.read or i["key"] in F.KINDS] or [self.item("palo")]
            t = sum(i["share"] for i in self.items) or 1
            for i in self.items:
                i["share"] = i["share"] * 100 / t
            self._round()
            self.make()
            self.error = str(out)
        else:
            self.f, self.base = out
        self.changed.emit()

    def stop(self) -> None:
        self.turns.stop()
        self.wait.stop()

    def ready(self) -> bool:
        return self.busy is None and bool(self.licence()[0])

    def use(self) -> None:
        """«Usar esta mezcla»: pasa a ser la letra del dibujo, en un paso que se deshace."""
        if self.ready():
            old = self.lt.f
            f = {**self.f, "name": old["name"] if old else self.lt.doc.get("name") or tr("Sin nombre")}
            self.lt.make(f, self.base, tr("Partir de otra letra") if old else "")

    def follow(self) -> None:
        """Al abrir la pantalla: lo mismo de lo que salió la letra que hay, si sus archivos siguen ahí."""
        f, d = self.lt.f, self.lt.doc
        if self._seen == id(d):
            return
        self._seen = id(d)
        if f is None:                                                     # un dibujo sin letra: se empieza de cero, no por la mezcla del anterior
            self.start_from("palo")
            return
        if FM.is_own(f):
            self.items = [{**self.item(k), "share": q} for k, q in f["base"]["mix"]]
            t = sum(i["share"] for i in self.items) or 1
            for i in self.items:
                i["share"] = i["share"] * 100 / t
            self._round()
            self.make()
        elif all("kind" in x or os.path.isfile(x.get("file", "")) for x in f["base"].get("fonts", [])) and f["base"].get("fonts"):
            self.stop()
            self.items = [{"key": x.get("kind") or x["file"], "name": x["family"], "share": x["share"],
                           **({} if "kind" in x else {"info": {k: x.get(k, "") for k in ("lic", "style", "copyright", "rfn")}})} for x in f["base"]["fonts"]]
            self.f, self.base, self.busy = f, d.get("font_base"), None
            self.changed.emit()


def _scaled(steps, at: float, size: float):
    """Los pasos de una parte, dentro del total. Devuelve lo que devuelva ella."""
    while True:
        try:
            v = next(steps)
        except StopIteration as e:
            return e.value
        yield at + v * size


# ---------------------------------------------------------------- lo que ocupa el lienzo
def fitted(p: QPainter, f: dict, gl, text: str, box: QRectF, color, most: float = 1.0) -> None:
    """Un texto en su caja: centrado, lo más grande que quepa (hasta `most` del alto)."""
    q, w = FM.line(f, gl, text, 100)
    b = q.boundingRect()
    if w <= 0 or b.isEmpty():
        return
    tall = (F.CAP + F.DESC) / 10
    s = min(box.width() / w, box.height() * most / tall)
    y = box.center().y() + (F.CAP / 10 - tall / 2) * s
    p.fillPath(QTransform(s, 0, 0, s, box.center().x() - w * s / 2, y).map(q), color)


class MixView(QWidget):
    """Lo que pone cada una y lo que sale."""

    def __init__(self, mixer: Mixer):
        super().__init__()
        self.m = mixer
        self.pics: dict = {}
        self.setAccessibleName(tr("Lo que sale de la mezcla"))
        mixer.changed.connect(self.update)

    def _font(self, px: int, bold: bool = False, title: bool = False) -> QFont:
        f = T.ui_font(T.UI_TITLE if title else T.UI_TEXT, px)
        if bold:
            f.setWeight(QFont.DemiBold)
        return f

    def sample(self, i: dict) -> tuple[dict, dict] | None:
        if i["key"] in F.KINDS:
            return FM.new([(i["key"], 100)]), {}
        gl = self.m.read.get(i["key"])
        if gl is None:
            return None
        if i["key"] not in self.pics:
            self.pics[i["key"]] = font_state([{**i, "share": 100}], {c: gl[c] for c in gl if c in SAMPLE + "bdpqx"}, {}, "")
        f, b = self.pics[i["key"]]
        return f, b["glyphs"]

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m, W, H, y = self.m, self.width() - 26, self.height(), 0
        ink, soft, tone = QColor(T.TEXT_STRONG), QColor(T.TEXT_SOFT), QColor(VC.ACTIVE)
        n = len(m.items)
        if H >= 420:
            p.setFont(self._font(20, True, True))
            p.setPen(ink)
            head = tr(COUNT.get(n, "Partes de una"))
            p.drawText(QRectF(14, 0, W, 34), Qt.AlignVCenter, head)
            x = 14 + QFontMetrics(p.font()).horizontalAdvance(head) + 16
            p.setFont(self._font(14))
            p.setPen(soft)
            p.drawText(QRectF(x, 2, W - x, 34), Qt.AlignVCenter, tr("Cada una pone su parte. Ninguna de ellas cambia: sale una nueva.") if n > 1 else
                       tr("La de partida no cambia: sale una nueva."))
            y = 44
        if n > 1 and H >= 330:
            h = max(96, min(206, round(H * .24)))
            w = (W - 12 * (n - 1)) / n
            for k, i in enumerate(m.items):
                r = QRectF(14 + k * (w + 12), y, w, h)
                p.setPen(QPen(QColor(T.LINE), 1))
                p.setBrush(QColor(T.SURFACE))
                p.drawRoundedRect(r, 12, 12)
                got = self.sample(i)
                if got:
                    fitted(p, *got, SAMPLE, r.adjusted(16, 10, -16, -46), ink, .92)
                p.setFont(self._font(14, True))
                p.setPen(ink)
                low = QRectF(r.x() + 16, r.bottom() - 46, r.width() - 32, 24)
                p.drawText(low, Qt.AlignVCenter, QFontMetrics(p.font()).elidedText(i["name"], Qt.ElideRight, int(low.width()) - 60))
                p.setPen(tone if T.THEME["id"] == T.NIGHT else ink)
                p.drawText(low, Qt.AlignVCenter | Qt.AlignRight, f"{round(i['share'])} %")
                bar = QRectF(r.x() + 16, r.bottom() - 18, r.width() - 32, 6)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.SURFACE_4))
                p.drawRoundedRect(bar, 3, 3)
                p.setBrush(tone)
                p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(6, bar.width() * i["share"] / 100), 6), 3, 3)
            y += h + 16
        r = QRectF(14, y + 1, W, H - y - 6)
        p.setPen(QPen(tone, 2))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 14, 14)
        p.setFont(self._font(17, True, True))
        p.setPen(ink)
        p.drawText(QRectF(r.x() + 22, r.y() + 12, 300, 30), Qt.AlignVCenter, tr("Lo que sale"))
        foot, warn = self.words()
        p.setFont(self._font(13))
        fh = p.fontMetrics().boundingRect(QRectF(0, 0, r.width() - 44, 200).toRect(), Qt.TextWordWrap, foot).height()
        p.setPen(QColor(T.WARN) if warn else soft)
        p.drawText(QRectF(r.x() + 22, r.bottom() - fh - 14, r.width() - 44, fh + 4), Qt.TextWordWrap, foot)
        box = r.adjusted(40, 50, -40, -fh - 26)
        if m.busy is not None:
            bar = QRectF(box.center().x() - 160, box.center().y() + 14, 320, 6)
            p.setPen(ink)
            p.setFont(self._font(15, True))
            p.drawText(QRectF(box.x(), bar.y() - 44, box.width(), 30), Qt.AlignCenter, tr("Mezclando las letras…") if n > 1 else tr("Leyendo sus letras…"))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_4))
            p.drawRoundedRect(bar, 3, 3)
            p.setBrush(tone)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(6, 320 * m.busy), 6), 3, 3)
            return
        gl = (m.base or {}).get("glyphs") or {}
        h = box.height()
        fitted(p, m.f, gl, "Regata Norte", QRectF(box.x(), box.y(), box.width(), h * .52), ink)
        for k, text in enumerate((F.LOWER, F.UPPER)):
            fitted(p, m.f, gl, text, QRectF(box.x(), box.y() + h * (.58 + .22 * k), box.width(), h * .2), ink)

    def words(self) -> tuple[str, bool]:
        """La frase de abajo y si es un aviso."""
        m = self.m
        if m.error:
            return m.error, True
        lic, why = m.licence()
        if not lic:
            return why, True
        bad = (m.base or {}).get("bad") or {}
        if bad and m.busy is None:
            some = " ".join(list(bad)[:16]) + (" …" if len(bad) > 16 else "")
            top = max(m.items, key=lambda i: i["share"])["name"]
            one = tr("1 letra no encaja: {l}. Sale entera de una de ellas ({t}, si la tiene).") if len(bad) == 1 else \
                tr("{n} letras no encajan: {l}. Salen enteras de una de ellas ({t}, si la tiene).")
            return one.format(n=len(bad), l=some, t=top) + " " + tr("Al usarla quedan marcadas en el abecedario para que las mires y las arregles a mano."), True
        if m.own():
            return tr("Se mezclan las medidas (grosor, anchura, curvas), no se pegan trozos: por eso todas las letras casan.") if len(m.items) > 1 else \
                tr("Está hecha con trazos: luego le cambias el grosor, la anchura, las curvas y los remates."), False
        return tr("Se mezclan los contornos, punto con punto.") if len(m.items) > 1 else tr("Se parte de sus contornos: luego los cambias punto a punto."), False


# ---------------------------------------------------------------- el panel
class Sample(QAbstractButton):
    """Una de las nuestras: «Rag» escrito con ella y su nombre."""

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.setText(tr(F.NAMES[key]))
        self.setAccessibleName(tr("Partir de {n}").format(n=self.text()))
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(76)
        self.setMinimumWidth(60)

    def nextCheckState(self) -> None:
        pass                                              # lo marca la mezcla, no el clic

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        p.setPen(QPen(QColor(VC.ACTIVE if on else T.EDGE_HOVER if self.underMouse() or self.hasFocus() else T.LINE), 2 if on or self.hasFocus() else 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(r, 8, 8)
        fitted(p, FM.new([(self.key, 100)]), {}, "Rag", r.adjusted(8, 4, -8, -22), QColor(T.TEXT_STRONG))
        p.setFont(T.ui_font(T.UI_TEXT, 12))
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(r.x(), r.bottom() - 21, r.width(), 18), Qt.AlignCenter, self.text())

    def enterEvent(self, e) -> None:
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e) -> None:
        super().leaveEvent(e)
        self.update()


class FromPage(QWidget):
    def __init__(self, mixer: Mixer, tone: str):
        super().__init__()
        self.m, self.tone, self.keys = mixer, tone, None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(9)
        say = K.VK.Words(tr("Una, o varias mezcladas"))
        say.setObjectName("muted")
        v.addWidget(say)
        v.addWidget(K.title(tr("Nuestras, para empezar")))
        g, box = QGridLayout(), QWidget()
        box.setLayout(g)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(7)
        self.picks = {}
        for n, k in enumerate(F.KINDS):
            b = self.picks[k] = Sample(k)
            b.clicked.connect(lambda _=False, k=k: mixer.toggle(k))
            g.addWidget(b, n // 3, n % 3)
        v.addWidget(box)
        self.h_mix = K.title(tr("La mezcla"))
        v.addWidget(self.h_mix)
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        v.addLayout(self.box)
        self.b_more = K.act(tr("+ Otra a la mezcla"), self._more)
        v.addWidget(self.b_more)
        v.addWidget(K.title(tr("Una fuente que ya tienes")))
        v.addWidget(K.act(tr("Elegir de las tuyas…"), lambda: self.pick(False)))
        self.note = QVBoxLayout()
        v.addLayout(self.note)
        from font_ui import Foot
        self.b_new = K.act(tr("Empezar de cero"), lambda: mixer.start_from("palo"), tip=tr("Vuelve a Palo seco, sin mezclar"))
        self.b_use = K.act("", self.use, "primary")
        self.foot = Foot(self, self.b_new, self.b_use)
        v.addWidget(self.foot.gap)
        v.addStretch(1)
        self.dials: dict = {}
        mixer.changed.connect(self.refresh)
        mixer.lt.changed.connect(self.refresh)
        self._told = None
        self.refresh()

    def use(self) -> None:
        if self.m.ready():
            self.m.use()
            self.m.lt.asked.emit("points")

    def _more(self) -> None:
        m = QMenu(self.b_more)
        have = {i["key"] for i in self.m.items}
        for k in F.KINDS:
            if k not in have:
                m.addAction(tr(F.NAMES[k]), lambda k=k: self.m.add(k))
        m.addSeparator()
        m.addAction(tr("Una de las tuyas…"), lambda: self.pick(True))
        m.exec(self.b_more.mapToGlobal(self.b_more.rect().bottomLeft()))

    def pick(self, more: bool) -> None:
        d = Picker(self.m.lt.view)
        if d.exec() and d.info:
            (self.m.add if more else self.m.start_from)(d.info["path"], d.info)

    def refresh(self) -> None:
        m = self.m
        keys = [i["key"] for i in m.items]
        for k, b in self.picks.items():
            b.setChecked(k in keys)
            b.setToolTip(tr("Quitarla de la mezcla") if k in keys and len(keys) > 1 else tr("Meterla en la mezcla") if len(keys) > 1 else tr("Partir de ella"))
        many = len(keys) > 1
        self.h_mix.setVisible(many or keys[0] not in F.KINDS)
        if keys != self.keys:
            self.keys = keys
            while self.box.count():
                w = self.box.takeAt(0).widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            self.dials = {}
            for i in m.items:
                if many:
                    d = self.dials[i["key"]] = K.Dial(self.tone, i["name"], 0, 100, 1, "%", 0)
                    d.lab.setToolTip(i["name"])
                    d.moved.connect(lambda v, k=i["key"]: m.share(k, v))
                    x = K.act("×", lambda k=i["key"]: m.drop(k), tip=tr("Quitar {n} de la mezcla").format(n=i["name"]))
                    x.setAccessibleName(x.toolTip())
                    x.setFixedWidth(34)
                    w = QWidget()
                    h = QHBoxLayout(w)
                    h.setContentsMargins(0, 0, 0, 0)
                    h.setSpacing(8)
                    h.addWidget(d, 1)
                    h.addWidget(x)
                    self.box.addWidget(w)
                elif i["key"] not in F.KINDS:
                    self.box.addWidget(K.line(tr("Fuente"), " ".join(x for x in (i["name"], i["info"].get("style", "")) if x)))
        for i in m.items:
            d = self.dials.get(i["key"])
            if d is not None and not d.slider.isSliderDown():
                d.set(i["share"])
        self.b_more.setEnabled(len(keys) < MAX)
        self.b_use.setText(tr("Usar esta mezcla") if many else tr("Usar esta letra"))
        self.b_use.setEnabled(m.ready())
        lic, why = m.licence()
        files, lost = [i for i in m.items if "info" in i], m.lt.f is not None and bool(m.lt.f["hand"] or m.lt.f["moves"])
        if why:
            say = ("bad", tr("No se pueden mezclar"), why)
        elif files:
            kept = tr("Se hace una copia con otro nombre: la tuya no se toca.")
            rfn = [r for i in files for r in i["info"].get("rfn") or []]
            say = ("ok", tr("Su licencia deja cambiarla") if len(files) == 1 else tr("Sus licencias dejan cambiarlas"), " ".join(x for x in (
                tr(FX.LIC_NAME[lic]) + ".", kept, tr("No puede llamarse {n}: es un nombre reservado.").format(n=" ni ".join(f"«{r}»" for r in rfn)) if rfn else "") if x))
        else:
            say = ("warn", tr("Mira su licencia antes"), tr("Se hace una copia con otro nombre: la tuya no se toca. PhootFlow te dice si su licencia deja cambiarla; si no lo sabe, "
                                                             "te lo dice y no la abre."))
        if lost:
            say = (*say, tr("Si usas otra, lo que has cambiado a mano en la de ahora se pierde. Con Ctrl+Z vuelve."))
        if say != self._told:
            self._told = say
            while self.note.count():
                w = self.note.takeAt(0).widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
            self.note.addWidget(K.Notice(*say[:3]))
            if lost:
                self.note.addWidget(K.Notice("info", tr("Ya tienes una letra empezada"), say[3]))


# ---------------------------------------------------------------- elegir una de las que hay en PhootFlow
class Picker(QDialog):
    """Las fuentes que hay en PhootFlow, con lo que deja hacer la licencia de cada una. Las que no se pueden cambiar salen apagadas y dicen por qué."""

    def __init__(self, view):
        super().__init__(view.window())
        self.store, self.info, self.all = store_of(view), None, []
        self.setWindowTitle(tr("Partir de una fuente tuya"))
        self.resize(620, 640)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar una fuente…"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._fill)
        v.addWidget(self.find)
        self.list = QListWidget()
        self.list.setSpacing(2)
        self.list.setIconSize(QSize(236, 34))
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        self.list.currentItemChanged.connect(lambda *_: self._sync())
        v.addWidget(self.list, 1)
        self.say = K.VK.Words(tr("Mirando sus licencias…"))
        self.say.setObjectName("muted")
        v.addWidget(self.say)
        self.b_ok = K.act(tr("Partir de esta"), self.accept, "primary")
        v.addWidget(K.row(K.act(tr("Otro archivo…"), self._other), None, K.act(tr("Cancelar"), self.reject), self.b_ok))
        self._sync()
        self.turns = Turns(self)
        self.turns.done.connect(self._got)
        self.turns.start(self._scan())

    def _scan(self):
        import graphics_elements as GE
        import graphics_fonts as GF
        import graphics_online as O
        cats, seen, out = catalog_licences(self.store), set(), []
        mine = O.user_font_files(self.store)
        paths = mine + [p for p in O.installed_font_files(self.store) if p not in mine] + [os.path.join(GF.HERE, n + ".ttf") for n in GF.FILES.values()]
        for p in paths:
            k = os.path.normcase(os.path.abspath(p))
            if k in seen or not os.path.isfile(p):
                continue
            seen.add(k)
            i = look(self.store, p, cats)
            out.append({**i, "mine": p in mine, "pic": GE.sample_of(i["family"], p)})
            yield len(out) / len(paths)
        return sorted(out, key=lambda i: (not i["lic"], not i["mine"], i["family"].lower(), i["style"]))

    def _got(self, items: list) -> None:
        self.all = items
        self._fill()

    def _fill(self) -> None:
        q = self.find.text().strip().lower()
        self.list.clear()
        for i in self.all:
            if q and q not in i["family"].lower():
                continue
            it = QListWidgetItem(QIcon(i["pic"]), f"{i['family']}  {i['style']}\n{tr(FX.LIC_NAME[i['lic']]) if i['lic'] else tr(i['why'])}")
            it.setData(Qt.UserRole, i)
            if not i["lic"]:
                it.setToolTip(tr(i["why"]))
                it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
            self.list.addItem(it)
        self._sync()

    def _sync(self) -> None:
        it = self.list.currentItem()
        self.info = it.data(Qt.UserRole) if it is not None and it.flags() & Qt.ItemIsEnabled else None
        self.b_ok.setEnabled(self.info is not None)
        ok = sum(bool(i["lic"]) for i in self.all)
        self.say.setText(tr("De {n} fuentes, {k} se pueden cambiar. Se hace una copia: la tuya no se toca.").format(n=len(self.all), k=ok) if self.all else tr("Mirando sus licencias…"))

    def _other(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, tr("Partir de una fuente"), "", tr("Fuentes (*.ttf *.otf)"))
        if p:
            self.take(p)

    def take(self, path: str) -> None:
        i = look(self.store, path)
        if i["lic"]:
            self.info = i
            super().accept()
        else:
            self.say.setText(f"{i['family']}: {tr(i['why'])}")

    def done(self, r: int) -> None:
        self.turns.stop()
        super().done(r)

    def accept(self) -> None:
        if self.info is not None:
            super().accept()

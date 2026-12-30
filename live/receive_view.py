"""«En directo › Recibir fotos» (Qt): de la cámara por Wi-Fi y del móvil con un código (lámina LiveInvitados, D-375). Motor en `receive.py`.

Dice lo que hay: qué cámaras no pueden, que ninguna está probada y qué envío no va cifrado."""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

import icons as I
import theme as T
from settings_link import tr
from workspaces import view_kit as VK

from .receive import QUIET
from .ui_kit import CHIP, LIVE, Note, Plain, QrView, Switch, ago, count, gb

CAMERA, PHONE = "camera", "phone"
WHY = {"net": ("Este PC no está en ninguna red", "Conéctalo a tu Wi-Fi o a la zona Wi-Fi del móvil. Se enciende solo en cuanto la haya."),
       "public": ("Esta Wi-Fi es pública", "El PC no recibe fotos en una red pública. Usa la tuya o la zona Wi-Fi del móvil."),
       "busy": ("Otro programa usa esa conexión", "Puede ser otra ventana de PhootFlow. Ciérralo; se vuelve a intentar solo.")}
STEPS = ("1. Conecta la cámara a la misma Wi-Fi que este PC.\n2. En su menú de red, busca «Transferencia FTP» o «Servidor FTP».\n"
         "3. Escribe el servidor, el puerto, el usuario y la contraseña de esta pantalla. Elige FTP (no FTPS ni SFTP) y modo pasivo.\n"
         "4. Activa el envío automático al disparar.\n5. Haz una foto: tiene que salir aquí en unos segundos.\n\n"
         "Cada marca lo llama de una forma. Si tu cámara no tiene ese menú, no puede enviar así: usa la tarjeta.")


class Bar(QWidget):
    THEMED = ("color",)

    def __init__(self, part: float, color: str):
        super().__init__()
        self.part, self.color = part, color
        self.setFixedHeight(5)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_4))
        p.drawRoundedRect(QRectF(self.rect()), 2.5, 2.5)
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self.part, self.height()), 2.5, 2.5)
        p.end()


class ReceivePage(VK.Page):
    card = Signal()                                         # «Importar de una tarjeta…»
    back = Signal()

    def __init__(self):
        super().__init__(tr("En directo › Recibir fotos"), tr("Además de la carpeta y la tarjeta."))
        self.s = self.d = None
        self.tab, self._sig = CAMERA, {}
        group = QButtonGroup(self)
        self.tabs = {}
        for k, text in ((CAMERA, tr("De la cámara, por Wi-Fi")), (PHONE, tr("Del móvil"))):
            b = self.tabs[k] = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setStyleSheet(CHIP)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self.show_tab(k))
            group.addButton(b)
            self.head_row.addWidget(b)
        b = VK.button(tr("‹ Volver al directo"), "ghost")
        b.setMinimumHeight(40)
        b.clicked.connect(lambda: self.back.emit())
        self.head_row.addWidget(b)
        self.w = {CAMERA: self._camera(), PHONE: self._phone()}
        for w in self.w.values():
            self.add(w, 1)
        self.fill()
        self.timer = QTimer(self, interval=2000, timeout=self._tick)
        self._ticks = 0
        self.tabs[CAMERA].setChecked(True)
        self._tabs()

    # ------------------------------------------------------------------ construcción
    @staticmethod
    def _row(*cards) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        for c, stretch, wide in cards:
            c.lay.setContentsMargins(14, 14, 14, 14)
            c.setMinimumWidth(wide)
            h.addWidget(c, stretch)
        return w

    @staticmethod
    def _head(card, text: str) -> None:
        lab = QLabel(text.upper())
        lab.setObjectName("cardTitle")
        card.add(lab)

    def _button(self, text: str, fn, kind: str = "ghost") -> QPushButton:
        b = VK.button(text, kind)
        b.setMinimumHeight(40)
        b.clicked.connect(lambda _=False: fn())
        return b

    def _switch(self, card, title: str, text: str, fn) -> Switch:
        h = QHBoxLayout()
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(QLabel(title))
        v.addWidget(VK.note(text, "muted"))
        h.addLayout(v, 1)
        sw = Switch(False, title)
        def turn():
            if self.d is not None:
                fn(sw.isChecked())
                self.refresh()
        sw.clicked.connect(turn)
        h.addWidget(sw)
        card.add(h)
        return sw

    def _camera(self) -> QWidget:
        a, b, c = VK.Card(), VK.Card(tr("Conectadas")), VK.Card(tr("Tu cámara"))
        self.sw_cam = self._switch(a, tr("Recibir de la cámara"), tr("Cada foto llega sola al disparar"), lambda on: self.d.camera(on))
        self.cam_err = VK.note("", "warn")
        a.add(self.cam_err)
        self._head(a, tr("Pon esto en la cámara"))
        self.box = QWidget()
        g = QGridLayout(self.box)
        g.setContentsMargins(0, 0, 0, 0)
        g.setVerticalSpacing(12)
        g.setColumnStretch(1, 1)
        self.vals = {}
        for i, (k, name) in enumerate((("address", tr("Servidor")), ("port", tr("Puerto")), ("user", tr("Usuario")), ("password", tr("Contraseña")))):
            t = QLabel(name)
            t.setObjectName("muted")
            v = self.vals[k] = QLabel("")
            v.setStyleSheet(f"color: {T.TEXT_STRONG}; font-family: Consolas, monospace; font-size: 20px; font-weight: 700;")
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.setAccessibleName(name)
            g.addWidget(t, i, 0)
            g.addWidget(v, i, 1)
        a.add(self.box)
        a.add(VK.note(tr("La contraseña va seguida, sin el espacio. En la cámara se llama «Transferencia FTP»; elige FTP y modo pasivo."), "muted"))
        a.add(VK.note(tr("Si Windows pregunta si PhootFlow puede usar la red, permite las redes privadas."), "muted"))
        a.lay.addStretch(1)
        h = QHBoxLayout()
        h.addWidget(self._button(tr("Cambiar la contraseña…"), self.new_password))
        h.addWidget(self._button(tr("Pasos en la cámara"), lambda: self._tell(tr("Pasos en la cámara"), tr(STEPS))))
        h.addStretch(1)
        a.add(h)
        self.cams = QVBoxLayout()
        self.cams.setSpacing(8)
        b.add(self.cams)
        b.lay.addStretch(1)
        c.add(Note("no", tr("La Sony α6700 no puede"), tr("No tiene este envío. Con ella, usa la tarjeta: en el PC o con un lector en el móvil.")))
        c.add(Note("warn", tr("Aún sin probar"), tr("Está hecho para cámaras con «Transferencia FTP», pero no lo hemos probado con ninguna de verdad.")))
        self._head(c, tr("Seguridad"))
        c.add(Note("warn", tr("Usa tu propia Wi-Fi"), tr("El envío no va cifrado: en la del local, otros podrían ver las fotos.")))
        c.lay.addStretch(1)
        c.add(self._button(tr("Importar de una tarjeta…"), self.card.emit, "primary"))
        return self._row((a, 12, 300), (b, 12, 260), (c, 9, 230))

    def _phone(self) -> QWidget:
        a, b, c = VK.Card(), VK.Card(tr("Móviles conectados")), VK.Card(tr("Seguridad"))
        self.sw_tel = self._switch(a, tr("Recibir del móvil"), tr("Mientras esté encendido, con este código"), lambda on: self.d.phone(on))
        self.qr = QrView(280)
        a.lay.addWidget(self.qr, 0, Qt.AlignHCenter)
        t = QLabel(tr("Enfócalo con el móvil"))
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        a.add(t)
        a.add(VK.note(tr("Vale para cualquier móvil y para la app PhootFlow Cámara. El móvil y el PC, en la misma Wi-Fi."), "muted"))
        a.lay.addStretch(1)
        a.add(self._button(tr("Cambiar el código…"), self.new_code))
        self.tels = QVBoxLayout()
        self.tels.setSpacing(8)
        b.add(self.tels)
        b.add(Note("ok", tr("No se repiten"), tr("Si eligen la tarjeta entera otra vez, solo llegan las nuevas.")))
        self._head(b, tr("Para enviar desde la tarjeta"))
        b.add(VK.note(tr("1. Pon la tarjeta en un lector, en el móvil. 2. Enfoca el código. 3. Elige las fotos. En la tarjeta no se borra nada."), "muted"))
        b.lay.addStretch(1)
        self.tel_err = QVBoxLayout()
        c.lay.insertLayout(0, self.tel_err)
        c.add(Note("warn", tr("La app cifra; el navegador, no"), tr("Sin la app, usa tu propia Wi-Fi.")))
        c.add(VK.note(tr("La app es solo para Android y está en pruebas. En iPhone, la página, con la pantalla encendida. Aún no lo hemos probado con ningún "
                         "móvil de verdad."), "muted"))
        c.add(VK.note(tr("Si Windows pregunta si PhootFlow puede usar la red, permite las redes privadas."), "muted"))
        c.lay.addStretch(1)
        return self._row((a, 11, 320), (b, 12, 270), (c, 9, 230))

    # ------------------------------------------------------------------ evento
    def bind(self, session, desk=None) -> None:
        self.s, self.d = session, desk
        self._sig.clear()
        self.timer.start() if session else self.timer.stop()
        self.refresh()

    def show_tab(self, k: str) -> None:
        self.tab = k
        self.tabs[k].setChecked(True)
        self._tabs()
        if k == PHONE and self.d is not None:
            self.d.first_phone()
        self.refresh()

    def _tabs(self) -> None:
        for k, w in self.w.items():
            w.setVisible(k == self.tab)

    def _tick(self) -> None:
        self._ticks += 1
        if self._ticks % 3 == 0 and self.d is not None:         # aunque no se esté mirando: el PC puede cambiar de red
            self.d.tick()
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        if self.d is None:
            return
        st = self.d.state()
        room = self.s.status()
        full = [("no" if "full" in st["warned"] or room["hold"] else "warn", tr("Queda poco sitio"),
                 tr("Quedan {g}, unas {n} fotos. Haz sitio antes de seguir.").format(g=gb(room["free"]), n=room["room_for"])
                 if room["room_for"] is not None else tr("Quedan {g}. Haz sitio antes de seguir.").format(g=gb(room["free"])))] if (
            "full" in st["warned"] or room["hold"] or (room["free"] is not None and room["free"] < 4 << 30)) else []
        (self._show_camera if self.tab == CAMERA else self._show_phone)(st, full)

    def _show_camera(self, st: dict, full: list) -> None:
        self.sw_cam.setChecked(st["camera"])
        err = st["error"]["camera"] if st["camera"] else ""
        self.cam_err.setText(tr(WHY[err][0]) + ". " + tr(WHY[err][1]) if err else tr("Apagado: no entra nada por aquí.") if not st["camera"] else "")
        self.cam_err.setVisible(bool(self.cam_err.text()))
        self.box.setEnabled(bool(st["address"]))
        pw = st["password"]
        for k, v in (("address", st["address"] or "—"), ("port", str(st["port"]) if st["port"] else "—"), ("user", st["user"]), ("password", f"{pw[:4]} {pw[4:]}")):
            self.vals[k].setText(v)
        rows = []
        for c in st["cameras"]:
            text = c["ip"] + " · " + (tr("conectada, aún sin fotos") if not c["at"] else tr("sin enviar desde {t}").format(t=ago(time.time() - c["at"]))
                                      if c["quiet"] else tr("última {t}").format(t=ago(time.time() - c["at"])))
            rows.append((tr("Cámara {n}").format(n=c["n"]), text, c["photos"], T.CROSS_WARN if c["quiet"] else T.OK))
        notes = list(full)
        if "password" in st["warned"]:
            notes.append(("no", tr("Contraseña equivocada"), tr("Una cámara ha probado con otra. Repasa las ocho cifras.")))
        if "refused" in st["warned"]:
            notes.append(("warn", tr("La cámara manda vídeos"), tr("Aquí solo entran fotos. Los vídeos se quedan en su tarjeta.")))
        if self._sig.get("cams") == (rows, notes):
            return
        self._sig["cams"] = rows, notes
        VK.clear_layout(self.cams)
        for name, text, n, color in rows:
            self.cams.addWidget(self._device("camera", name, text, count(n, "foto", "fotos"), color))
        if not rows:
            self.cams.addWidget(VK.note(tr("Ninguna todavía. Sale aquí en cuanto se conecte."), "muted"))
        for k, t, x in notes:
            self.cams.addWidget(Note(k, t, x))

    def _show_phone(self, st: dict, full: list) -> None:
        self.sw_tel.setChecked(st["phone"])
        err = st["error"]["phone"] if st["phone"] else ""
        self.qr.set(st["url"], tr("Apagado") if not st["phone"] else tr(WHY[err][0]) if err else "")
        rows = []
        for p in st["phones"]:
            total = p["photos"] + p["left"]
            bits = [tr("{k} de {n}").format(k=p["photos"], n=total) if total else tr("aún no ha elegido fotos")]
            if p["app"]:
                bits.append(tr("llega cifrado"))
            if p["refused"]:
                bits.append(tr("1 archivo no era una foto") if p["refused"] == 1 else tr("{n} archivos no eran fotos").format(n=p["refused"]))
            stuck = bool(p["left"]) and time.time() - p["at"] > QUIET
            if stuck:
                bits.append(tr("sin enviar desde {t}").format(t=ago(time.time() - p["at"])))
            who = p["name"] or tr("Móvil {n}").format(n=p["n"])
            rows.append((who + " · " + (tr("con la app") if p["app"] else tr("navegador")), " · ".join(bits),
                         "" if not total else tr("todas") if not p["left"] else tr("falta 1") if p["left"] == 1 else tr("faltan {n}").format(n=p["left"]),
                         T.CROSS_WARN if stuck else LIVE if p["left"] else T.OK, p["photos"] / total if total else 0.0))
        if self._sig.get("tels") != rows:
            self._sig["tels"] = rows
            VK.clear_layout(self.tels)
            for name, text, right, color, part in rows:
                self.tels.addWidget(self._device("phone", name, text, right, color, part))
            if not rows:
                self.tels.addWidget(VK.note(tr("Ninguno todavía. Sale aquí en cuanto enfoque el código."), "muted"))
        notes = ([("no", tr(WHY[err][0]), tr(WHY[err][1]))] if err else []) + full
        if self._sig.get("tel_err") != notes:
            self._sig["tel_err"] = notes
            VK.clear_layout(self.tel_err)
            for k, t, x in notes:
                self.tel_err.addWidget(Note(k, t, x))

    @staticmethod
    def _device(icon: str, name: str, text: str, right: str, color: str, part: float | None = None) -> VK.Card:
        c = VK.Card()
        c.lay.setContentsMargins(12, 10, 12, 10)
        h = QHBoxLayout()
        h.setSpacing(10)
        i = QLabel()
        i.setPixmap(I.pixmap(icon, 22, color))
        h.addWidget(i)
        v = QVBoxLayout()
        v.setSpacing(1)
        t = Plain(name)                                     # el nombre lo manda el móvil
        t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        v.addWidget(t)
        v.addWidget(Plain(text, "muted"))
        h.addLayout(v, 1)
        r = QLabel(right)
        r.setStyleSheet(f"color: {color if part is not None else T.TEXT_STRONG}; font-weight: 700;")
        h.addWidget(r)
        c.add(h)
        if part is not None:
            c.add(Bar(part, color))
        return c

    # ------------------------------------------------------------------ cambiar
    def new_password(self) -> None:
        if self.d and self._ask(tr("¿Cambiar la contraseña?"), tr("Las cámaras que ya la tienen dejan de enviar hasta que escribas la nueva en ellas."),
                                tr("Cambiarla")):
            self.d.new_password()
            self.refresh()

    def new_code(self) -> None:
        if self.d and self._ask(tr("¿Cambiar el código?"), tr("Los móviles que están enviando se paran hasta que enfoquen el nuevo. No se pierde ni se repite "
                                                              "ninguna foto."), tr("Cambiarlo")):
            self.d.new_code()
            self.refresh()

    # ------------------------------------------------------------------ diálogos (sustituibles en pruebas)
    def _ask(self, title: str, text: str, yes: str) -> bool:
        b = QMessageBox(QMessageBox.Question, title, text, parent=self)
        ok = b.addButton(yes, QMessageBox.AcceptRole)
        b.setDefaultButton(b.addButton(tr("Cancelar"), QMessageBox.RejectRole))
        b.exec()
        return b.clickedButton() is ok

    def _tell(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

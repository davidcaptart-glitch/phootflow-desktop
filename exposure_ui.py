"""El aviso de una foto con «no» que sigue en enlaces abiertos (Qt, sobre `collab.exposure`).

`install(shell, cfg)` vigila: al cambiar en LIBRARY quién sale, un consentimiento o «no compartir» (`exposure.listen`),
al arrancar y cada hora. Mira en un hilo; si encuentra algo, pregunta con los enlaces de cada foto y el botón
«Quitarla de los enlaces». Nunca la quita sin ese clic ni la da por quitada sin comprobarlo: lo que no se puede se dice
y se vuelve a avisar. «Ahora no» calla hasta que cambie lo encontrado (o al volver a abrir PhootFlow).
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from collab import exposure as EX

TITLE = "Una foto que ya no puede salir sigue compartida"
TITLE_UNREAD = "No se sabe quién puede salir"
REMOVE = "Quitarla de los enlaces"
LATER = "Ahora no"
KEEP = "Dejarla en la entrega"
EVERY_MS = 60 * 60 * 1000
WAIT_MS = 1500            # tras el cambio: varios cambios seguidos, una sola mirada

# Sustituibles en pruebas
ask = None                # fn(título, texto, botones) -> índice o -1
drive_factory = None
sync = False


def _ask(parent, title, text, buttons):
    if ask is not None:
        return ask(title, text, buttons)
    m = QMessageBox(QMessageBox.Warning, title, text, QMessageBox.NoButton, parent)
    bs = [m.addButton(b, QMessageBox.AcceptRole if i == 0 else QMessageBox.RejectRole) for i, b in enumerate(buttons)]
    m.exec()
    return bs.index(m.clickedButton()) if m.clickedButton() in bs else -1


def _drive(cfg):
    if drive_factory is not None:
        return drive_factory()
    import drive as D
    d = D.Drive(cfg)
    return d if d.connected() else None


def question(found: list[dict]) -> str:
    n = len({x["path"] for x in found})
    head = ("Has marcado que esta foto no puede salir, pero sigue a la vista en enlaces que ya compartiste:"
            if n == 1 else f"Has marcado que {n} fotos no pueden salir, pero siguen a la vista en enlaces que ya "
                           "compartiste:")
    priv = ("\n\nEs una entrega privada al cliente: puedes dejarla; no se volverá a preguntar."
            if any(x.get("soft") for x in found) else "")
    return (head + "\n\n" + EX.describe(found) + priv + "\n\nNo se quitan solas. «Quitarla de los enlaces» las saca "
            "de cada uno y comprueba que ya no las ve nadie; lo demás sigue igual.")


def unread_text(errors: list[str]) -> str:
    return ("No se ha podido leer lo que sabe un espacio de quién sale. Hasta arreglarlo no se comparte nada nuevo (por "
            "si alguien de ahí dijo que no), y lo ya compartido no se puede revisar:\n· " + "\n· ".join(errors))


def result_text(res: dict) -> str:
    if not res["failed"]:
        return "Sacada de los enlaces y comprobado: quien tiene el enlace ya no la ve."
    return ("No se ha podido sacar todo; lo que falta sigue a la vista y se volverá a avisar:\n· "
            + "\n· ".join(res["failed"]) + (f"\n\nSí se han sacado {res['done']}." if res["done"] else ""))


class Watch(QObject):
    poke = Signal()                 # desde cualquier hilo: algo pudo pasar a «no»
    found = Signal(object)
    step = Signal(int, int, str)    # sacando: hechos, total, qué
    withdrew = Signal(object)

    def __init__(self, parent, cfg: str):
        super().__init__(parent)
        self.parent_w, self.cfg = parent, cfg
        self.dismissed = ""         # firma de lo que se dejó para luego
        self.told = ""              # lo que no se pudo leer, ya dicho
        self.busy = False
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.setInterval(WAIT_MS)
        self.wait.timeout.connect(self.check)
        self.poke.connect(self.wait.start)
        self.found.connect(self._show)
        self.step.connect(self._step)
        self.withdrew.connect(self._withdrawn)
        self.progress = None
        self.steps = []             # lo enseñado en el progreso (para las pruebas)
        self.hourly = QTimer(self)
        self.hourly.setInterval(EVERY_MS)
        self.hourly.timeout.connect(self.check)
        self.hourly.start()
        self._fn = self.poke.emit
        EX.listen(self._fn)
        self.destroyed.connect(lambda *_: EX.unlisten(self._fn))

    def check(self) -> None:
        if self.busy:
            return
        self.busy = True

        def run():
            errors = []
            try:
                out = EX.scan(self.cfg, errors)
            except Exception:  # noqa: BLE001 - se mira otra vez la próxima
                out = []
            self.found.emit((out, errors))
        if sync:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="collab-exposure").start()

    def _show(self, res) -> None:
        self.busy = False
        found, errors = res
        sig = "|".join(errors)
        if errors and sig != self.told:            # se dice una vez; vuelve a decirse si cambia
            self.told = sig
            _ask(self.parent_w, TITLE_UNREAD, unread_text(errors), ["Entendido"])
        elif not errors:
            self.told = ""
        if not found or EX.signature(found) == self.dismissed:
            return
        soft = all(x.get("soft") for x in found)
        if _ask(self.parent_w, TITLE, question(found), [REMOVE, KEEP if soft else LATER]) != 0:
            EX.keep_anyway(self.cfg, found)       # en una entrega privada, no se insiste (D-343)
            self.dismissed = EX.signature(found)
            return
        self.dismissed = ""
        drive = _drive(self.cfg)
        if drive is None:
            _ask(self.parent_w, TITLE, "Conecta Google Drive (Ajustes › Almacenamiento y nube) para sacarla: hasta "
                                       "entonces sigue a la vista.", ["Entendido"])
            self.dismissed = EX.signature(found)
            return
        self.busy = True            # mientras se saca, no se vuelve a mirar
        self.steps = []
        pd = self.progress = QProgressDialog("Sacando de los enlaces…", "", 0, max(1, len(found)), self.parent_w)
        pd.setWindowTitle(TITLE)
        pd.setCancelButton(None)    # a medias quedaría a la vista sin decirlo: se acaba y se comprueba
        pd.setWindowModality(Qt.NonModal)
        pd.setMinimumDuration(0)
        pd.setAutoClose(False)
        pd.setAutoReset(False)
        pd.show()

        def run():
            try:
                res = EX.withdraw(drive, self.cfg, found, progress=self.step.emit)
            except Exception as e:  # noqa: BLE001
                res = {"done": 0, "failed": [str(e)]}
            self.withdrew.emit(res)
        if sync:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="collab-exposure-withdraw").start()

    def _step(self, done: int, total: int, name: str) -> None:
        self.steps.append((done, total, name))
        if self.progress is not None:
            self.progress.setMaximum(max(1, total))
            self.progress.setValue(done)
            self.progress.setLabelText(f"Sacando de los enlaces… {done} de {total}" + (f"\n{name}" if name else ""))

    def _withdrawn(self, res) -> None:
        if self.progress is not None:
            self.progress.close()
            self.progress.deleteLater()
            self.progress = None
        self.busy = False
        _ask(self.parent_w, TITLE, result_text(res), ["Entendido"])
        # lo que falló no se calla: se vuelve a avisar al cambiar algo y en la próxima mirada de cada hora


def install(shell, cfg: str) -> Watch:
    w = Watch(shell, cfg)
    shell._exposure = w
    QTimer.singleShot(5000, w.check)     # al arrancar, sin frenarlo
    return w

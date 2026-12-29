"""Un evento en directo inventado, para el recorrido y las capturas de «Directo»: una boda dibujada que llega a una carpeta, con la ventana de verdad.

    d = Directo(sh, carpeta); d.begin(); d.photos(6); d.decide()   # y luego d.<estado>() para ponerla como toque

Nada es real ni sale del equipo: la cámara son dibujos, Google Drive es simulado, la wifi y la cámara escuchan solo en este PC (127.0.0.1)."""
import os
import shutil
import time

from tools import escenas_dibujadas as D

NAME, FOLDER = "Boda de Clara y Hugo", "Boda de Clara y Hugo"
NET = {"name": "Finca Los Olivos", "wifi": True, "public": False, "wall": "ok"}


def pump(s: float = .1) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()                                   # con el bucle de verdad: si no, los hilos del motor no corren
    QTimer.singleShot(int(s * 1000), loop.quit)
    loop.exec()


class Directo:
    def __init__(self, sh, tmp: str, side: int = 1600):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QGuiApplication

        import live.wall_view as WV
        from tests.fake_drive import FakeDrive
        self.sh, self.tmp, self.taken = sh, tmp, 0
        self.folder = os.path.join(tmp, FOLDER)
        self.roll = os.path.join(tmp, ".carrete")
        os.makedirs(self.folder, exist_ok=True)
        self.files = D.camera(self.roll, "wedding", 16, minutes=200)
        self.screens = [("sala", "Pantalla 2 · 1920 × 1080")]
        WV.displays = lambda: [{"id": i, "name": n, "geo": QRect(9000, 0, 1920, 1080), "dpr": 1.0, "screen": QGuiApplication.primaryScreen()} for i, n in self.screens]
        WV.WallWindow.showEvent = lambda w, e: None
        sh.switch("ws:live", quiet=True)
        v = self.v = sh.stack.currentWidget()
        self.drive, self.linked, self.net = FakeDrive(), True, dict(NET)
        v._kw = dict(settle=.1, poll=.1, workers=1, long_side=side)
        v.cloud_drive = self.drive
        v.wifi_kw = {"address": lambda: "127.0.0.1", "port": 0}
        v.desk_kw = dict(address=lambda: "127.0.0.1", ports=(0, 0), min_free=0)
        p = v.share
        p.look_net = lambda: dict(self.net)
        p.is_connected = lambda: self.linked
        p.has_client = lambda: True
        p.connect_drive = lambda: setattr(self, "linked", True)
        pump(.3)

    # ------------------------------------------------ esperar
    def until(self, ok, sec: float = 180) -> bool:
        t = time.time()
        while not ok():
            if time.time() - t > sec:
                print("  OJO: no llega a", ok.__code__.co_firstlineno, flush=True)
                return False
            pump(.05)
        return True

    def quiet(self) -> None:
        self.until(lambda: self.v.s is None or self.v.s.idle())
        self.v._changed()
        self.v.now.swapped = 0.0
        pump(.15)

    # ------------------------------------------------ el evento
    def begin(self) -> None:
        import session_presets as SP
        from live import events as EV
        v, was = self.v, self.v._choose_dir
        if v.s is None:
            v.folder, v.values, v.preset = "", {}, ""
            v._choose_dir = lambda *a: self.folder
            v.pick_folder()
            v._choose_dir = was
            v.name.setText(NAME)
            name = next(n for n in SP.BUILTIN if "boda" in n.lower())
            v.set_style(name, dict(EV.base_values(), **{k: x for k, x in SP.BUILTIN[name].items() if k[0] != "_"}))
            v.start_event()
            self.quiet()

    def photos(self, n: int = 1) -> None:
        want = len(self.v.s.photos) + n
        for f in self.files[self.taken:self.taken + n]:
            shutil.copy2(f, self.folder)
        self.taken += n
        self.until(lambda: len(self.v.s.photos) >= want)
        self.quiet()

    def keys(self) -> list:
        return sorted(self.v.s.photos)

    def decide(self) -> None:
        """Unas conservadas, una favorita, una descartada y el resto sin mirar."""
        ks = self.keys()
        for i, k in enumerate(ks[:-3]):
            self.v.s.decide(k, keep=i != 2, **({"fav": True} if i in (0, 4) else {}))
        self.quiet()

    # ------------------------------------------------ lo que pasa
    def notice(self, kind: str, text: str = "", about: str = "", **data) -> None:
        s = self.v.s
        for n in [n for n in s.notices if not n["seen"]]:
            s.ack(n["id"])
        s._notice(kind, text, about, **data)
        self.v._changed()
        pump(.1)

    def close_plan(self) -> None:
        v = self.v
        v.open_close()
        self.until(lambda: v.close_page.plan is not None and v.close_page.job is None, 120)
        pump(.3)

    def deliver(self) -> None:
        self.v.close_page.b_accept.click()
        self.until(lambda: not self.v._delivering(), 240)
        pump(.3)

    def stop(self) -> None:
        self.v._ask = lambda *a: True
        self.v.stop_event(quiet=True)

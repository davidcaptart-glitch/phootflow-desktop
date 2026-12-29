"""Ventana de «Adelanto» en EVENTS (lámina Tanda1, pantallas 9 y 10, D-408): elegir y entregar.

Es la vista de «Entrégame» (`events_pick_pages.PickView`: miniaturas, caras en grande, cambiar, deshacer, teclas) con dos
pasos propios. Las cuentas y las reglas son de `events_adelanto`; aquí no se marca, mueve ni borra ninguna foto, y estas no
cuentan como entregadas. Los permisos se leen en un hilo antes de proponer."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
                               QVBoxLayout, QWidget)

import engine as E
import events_adelanto as A
import events_pick as P
import theme as T
from events_pick_pages import PickView
from events_pick_ui import Pic, Segments, button, card, clear, fmt, label, notice, scroll, title
from settings_link import tr
from textos import claro
from ui import FlowLayout

PIC = QSize(118, 78)
KEYS = "Toca una para cambiarla · X pone otra · F la fija · Intro la ve en grande · Ctrl+Z deshace"
NO_DRIVE = "Conecta Google Drive en Ajustes › Almacenamiento y nube para crear el enlace."


class _Task(QThread):
    """`fn(self)` en un hilo; `ended` con lo que devuelve o con la excepción."""
    progress = Signal(str, float)
    ended = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.stop = fn, False

    def run(self):
        try:
            got = self.fn(self)
        except Exception as e:  # noqa: BLE001 — se dice en la ventana
            got = e
        self.ended.emit(got)


def photos_text(n: int) -> str:
    return "1 foto" if n == 1 else f"{fmt(n)} fotos"


class AdelantoView(PickView):
    def __init__(self, main):
        super().__init__(main)
        self.ck: A.Check | None = None
        self.opts = dict(A.OPTIONS)
        self.url = ""
        self._task: _Task | None = None
        self._turn = 0                      # una lectura de permisos de otra sesión no se usa

    # ---- abrir
    def start(self) -> bool:
        m = self.m
        if not P.rows_of(m.photos):
            return False
        self._faces.clear()
        self._pm.clear()
        self.folder, self.out = m.src.text().strip(), m.out_dir()
        self.wd = os.path.join(self.out, ".phootflow")
        self.photos = {os.path.basename(p.path): p for p in m.photos}
        self.saved = A.load(self.wd)
        self.opts = dict(self.saved["options"])
        self.opts["name"] = self.opts["name"] or os.path.basename(os.path.normpath(self.folder))
        if not self.opts["mark_text"] and getattr(m, "s", None) is not None:
            self.opts["mark_text"] = str(m.s.value("user_name", "") or "").strip()
        self.from_celebration = False
        self.pick = P.Pick([], [], {}, request=A.request())
        self.cur = ""
        self.look_permits(self._ready)
        return True

    def look_permits(self, then) -> None:
        """Quién no puede salir, en un hilo (lee LIBRARY y los espacios). Mientras, se dice."""
        self._turn += 1
        turn, cfg, folder, photos = self._turn, self.m.cfg_dir, self.folder, list(self.m.photos)
        self.go("wait")
        th = _Task(lambda _t: A.check(cfg, folder, photos))
        self._keep(th)

        def got(r):
            if turn != self._turn or self.pick is None:
                return
            if isinstance(r, Exception):             # no se ha podido saber: como un espacio que no se lee
                r = A.Check(errors=[claro(r)])
            self.ck = r
            then()
        th.ended.connect(got)
        th.start()

    def _keep(self, th: QThread) -> None:
        self.m._threads.add(th)
        th.finished.connect(lambda: self.m._threads.discard(th))

    def _ready(self) -> None:
        m = self.m
        people = P.people_of(m.people_bar.people if E.faces_enabled() else None)
        teams = P.teams_of(self.out, m.cfg_dir, list(self.photos))
        self.pick = A.make_pick(m.photos, self.ck, m.cfg_dir, self.folder, people, teams)
        if not (self.saved["draft"] and self.pick.from_json(self.saved["draft"])):
            A.propose(self.pick)
            self.pick._undo.clear()
        self.save_draft()
        self.go("grid")

    def save_draft(self) -> None:
        if self.pick is not None and self.pick.sel:
            try:
                A.save_draft(self.wd, self.pick)
            except OSError as e:
                self.m.status.setText(f"No se pudo guardar el adelanto: {claro(e)}")

    def refresh_counter(self) -> None:
        super().refresh_counter()
        if self.page in ("wait", "done"):
            self.counter.hide()

    # ---- piezas de las dos páginas
    def _page_wait(self) -> QWidget:
        self.heading("Adelanto: unas pocas fotos, hoy mismo", "Mirando quién se puede publicar…")
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch(1)
        b = QProgressBar()
        b.setRange(0, 0)
        b.setFixedSize(240, 6)
        b.setTextVisible(False)
        v.addWidget(b, 0, Qt.AlignCenter)
        v.addStretch(1)
        self.footer("", button("Cancelar", self.close_view))
        return w

    def _steps(self, at: int) -> QFrame:
        f, v = card(12, 6)
        f.setFixedWidth(168)
        v.addWidget(title("Adelanto"))
        for i, (text, page) in enumerate((("Elegir", "grid"), ("Entregar", "accept")), 1):
            b = button(f"{i}   {text}", lambda page=page: self.go(page), "chip")
            b.setCheckable(True)
            b.setChecked(i == at)
            b.setStyleSheet("text-align: left;")
            b.clicked.connect(lambda _=False, b=b, i=i: b.setChecked(i == at))
            v.addWidget(b)
        v.addStretch(1)
        kept = sum(1 for p in self.photos.values() if p.keep and not p.error)
        v.addWidget(label("De la sesión", "muted"))
        name = label(os.path.basename(os.path.normpath(self.folder)), "noticeTitle")
        v.addWidget(name)
        v.addWidget(label(f"{photos_text(len(self.photos))} · {fmt(kept)} conservadas", "muted"))
        last = (self.saved["made"] or [None])[-1]
        if last:
            v.addWidget(label(f"Último adelanto: {photos_text(last['n'])}, el "
                              + time.strftime("%d/%m a las %H:%M", time.localtime(last["created"])) + ".", "muted"))
        return f

    # ================================================================ 1 · elegir
    def _page_grid(self) -> QWidget:
        self.heading("Adelanto: unas pocas fotos, hoy mismo", "Variadas, nítidas, con los ojos abiertos y sin repetidas. "
                                                             "Toca una para cambiarla. Nada se mueve en la sesión.")
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(self._steps(1))
        mid, v = card()
        top = QHBoxLayout()
        self.h_n = title("")
        top.addWidget(self.h_n, 1)
        n = self.pick.request["n"]
        self.seg_n = Segments([(str(x), str(x)) for x in A.SIZES], str(n))
        if n not in A.SIZES:
            self.seg_n.group.setExclusive(False)
            for b in self.seg_n.b.values():
                b.setChecked(False)
            self.seg_n.group.setExclusive(True)
        self.seg_n.changed.connect(lambda k: self.set_n(int(k)))
        top.addWidget(self.seg_n)
        v.addLayout(top)
        self.rows_w = QWidget()
        self.rows_lay = QVBoxLayout(self.rows_w)
        self.rows_lay.setContentsMargins(0, 0, 6, 0)
        self.rows_lay.setSpacing(10)
        self.rows_sc = scroll(self.rows_w)
        v.addWidget(self.rows_sc, 1)
        h.addWidget(mid, 1)
        right, self.side_lay = card()
        h.addWidget(scroll(right, 266))
        self.b_accept = button("Seguir", lambda: self.go("accept"), "primary")
        self.footer(KEYS, self.b_accept, left=(button("Salir", self.close_view, tip="Lo elegido se guarda tal como está"),))
        self.fill_grid()
        return w

    def _accept_text(self) -> None:
        self.b_accept.setEnabled(bool(self.pick.sel))

    def shown(self) -> list[str]:
        return list(self.pick.sel)

    def fill_grid(self) -> None:
        p = self.pick
        if self.cur not in p.sel:
            self.cur = p.sel[0] if p.sel else ""
        pos = self.rows_sc.verticalScrollBar().value()
        self.h_n.setText(f"{photos_text(len(p.sel))} propuestas, por momentos".upper())
        clear(self.rows_lay)
        self.pics = {}
        by: dict = {}
        for k in p.sel:
            by.setdefault(p.assigned[k], []).append(k)
        for mo in p.moments:
            ks = by.get(mo["id"])
            if not ks:
                continue
            row = QHBoxLayout()
            row.setSpacing(10)
            tx = QVBoxLayout()
            tx.setSpacing(1)
            a = label(mo["name"], "noticeTitle")
            a.setFixedWidth(104)
            tx.addWidget(a)
            tx.addWidget(label(fmt(len(ks)), "muted"))
            tx.addStretch(1)
            row.addLayout(tx)
            box = QWidget()
            fl = FlowLayout(box, 7)
            for k in ks:
                pic = self.pics[k] = Pic(self.thumb(k), PIC, "", self._tip(k))
                pic.setAccessibleName(self.name(k))
                pic.setCursor(Qt.PointingHandCursor)
                pic.clicked.connect(lambda k=k: self.choose(k))
                fl.addWidget(pic)
            row.addWidget(box, 1)
            f = QWidget()
            f.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            self.rows_lay.addWidget(f)
        if not p.sel:
            self.rows_lay.addWidget(label("No hay fotos buenas que proponer. Mira la sesión en la revisión.", "muted"))
        self.rows_lay.addStretch(1)
        self.rows_sc.verticalScrollBar().setValue(pos)
        self._borders()
        self.fill_side()
        self._accept_text()

    def _tip(self, k: str) -> str:
        good, bad = self.pick.why(k)
        who = self.ck.asking.get(k) if self.ck else None
        return "\n".join([self.name(k), *("+ " + g for g in good), *("– " + b for b in bad),
                          *([f"Sin respuesta: {', '.join(who)}"] if who else [])])

    def _borders(self) -> None:
        for k, pic in self.pics.items():
            pic.border = T.ACCENT if k == self.cur else T.WARN if self.pick.by_key[k]["doubts"] or k in self.ck.sure else ""
            pic.update()

    def choose(self, k: str) -> None:
        self.cur = k
        self._borders()
        self.fill_side()
        self.setFocus()

    def fill_side(self) -> None:
        p, v = self.pick, self.side_lay
        clear(v)
        self.alts = {}
        if self.cur:
            v.addWidget(title("Cambiar esta"))
            v.addWidget(Pic(self.thumb(self.cur), QSize(216, 144), T.ACCENT, self._tip(self.cur)))
            good, bad = p.why(self.cur)
            v.addWidget(label(good[0] + (f" · {bad[0]}" if bad else ""), "muted"))
            ks = A.others(p, self.cur)
            grid = QWidget()
            fl = FlowLayout(grid, 6)
            for k in ks:
                pic = self.alts[k] = Pic(self.thumb(k), QSize(104, 70), "", self._tip(k))
                pic.setCursor(Qt.PointingHandCursor)
                pic.clicked.connect(lambda k=k: self.put(k))
                fl.addWidget(pic)
            v.addWidget(grid)
            same = ks and p.assigned[ks[0]] == p.assigned[self.cur]
            name = p.moment_name(p.assigned[self.cur])
            v.addWidget(label(f"Las otras buenas de «{name}». Toca la que quieras poner." if same else
                              f"En «{name}» no quedan más buenas: estas son de otros momentos." if ks else
                              "No quedan más fotos buenas que poner.", "muted"))
        out = A.why_text(self.ck.blocked)
        if out:
            v.addWidget(title("No entran"))
            for text, n in out:
                v.addWidget(notice(photos_text(n), text, "error"))
        if self.ck.lost:
            v.addWidget(notice(photos_text(len(self.ck.lost)), "Su original no está en la carpeta.", "warn"))
        if p.result.missing:
            v.addWidget(notice(f"Solo hay {photos_text(len(p.sel))}", "No quedan más buenas y distintas. No se rellena con dudosas."
                               if p.sel else "Ninguna sirve sin mirarla antes.", "warn"))
        if p.result.over:
            v.addWidget(notice(f"{fmt(p.result.over)} de más", "Has fijado más de las que pides.", "warn"))
        v.addStretch(1)

    def set_n(self, n: int) -> None:
        A.propose(self.pick, n)
        self.changed()

    def changed(self) -> None:
        self.save_draft()
        self.refresh_counter()
        if self.page == "grid":
            self.fill_grid()

    def put(self, new: str) -> None:
        old = self.cur
        if self.pick.swap(old, new) is None:
            return
        self.cur = new
        self.changed()
        self.say(f"Sale {self.name(old)} y entra {self.name(new)}. Siguen siendo {fmt(len(self.pick.sel))}.")

    def undo(self) -> None:
        if self.page == "done":
            return self.go("accept")
        if self.pick is not None and self.pick.undo():
            self.save_draft()
            self.go("grid")

    # ================================================================ 2 · entregar
    def _page_accept(self) -> QWidget:
        p, o = self.pick, self.opts
        st = self.m.settings()
        self.heading("Entregar el adelanto", "Con el estilo de la sesión. Luego sigues con las demás donde estabas.")
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(self._steps(2))
        # ---- cómo salen
        c1, v = card()
        v.addWidget(title("Cómo salen"))
        for a, b in (("Estilo", st.style_name if st.style_name and "utom" not in st.style_name else "el de la sesión"),
                     ("Recorte", "el sugerido" if st.smart_crop else "el de la cámara"),
                     ("Personas nítidas, piel natural", "sí" if st.feature_sharp else "no")):
            v.addLayout(self._pair(a, b))
        v.addWidget(title("Tamaño"))
        self.seg_size = Segments([(A.MOBILE, "Para móvil y redes"), (A.FULL, "Entero")], o["size"])
        self.seg_size.changed.connect(lambda k: self.set_opt(size=k))
        self.seg_size.b[A.MOBILE].setToolTip("2048 px de lado largo")
        v.addWidget(self.seg_size, 0, Qt.AlignLeft)
        self.c_mark = QCheckBox("Marca pequeña")
        self.c_mark.setToolTip("Tu nombre en una esquina de cada foto")
        self.c_mark.setChecked(o["mark"])
        v.addWidget(self.c_mark)
        self.e_mark = QLineEdit(o["mark_text"])
        self.e_mark.setPlaceholderText("Tu nombre, en una esquina")
        self.e_mark.setMaxLength(60)
        self.e_mark.setVisible(o["mark"])
        self.e_mark.textChanged.connect(lambda t: self.set_opt(mark_text=t.strip()))
        self.c_mark.toggled.connect(lambda on: (self.e_mark.setVisible(on), self.set_opt(mark=on)))
        v.addWidget(self.e_mark)
        v.addStretch(1)
        v.addWidget(notice("El resto sigue igual", f"Estas {fmt(len(p.sel))} no cuentan como entregadas en la entrega final."))
        h.addWidget(c1, 1)
        # ---- cómo se entrega
        c2, v = card()
        v.addWidget(title("Cómo se entrega"))
        self.seg_way = Segments([("folder", "En una carpeta"), ("link", "Con un enlace")], "folder" if self.ck.errors else o["way"])
        self.seg_way.changed.connect(lambda k: self.set_opt(way=k))
        self.seg_way.b["link"].setEnabled(not self.ck.errors)
        v.addWidget(self.seg_way, 0, Qt.AlignLeft)
        live = A.link_now(self.m.cfg_dir, self.out)
        self.way_text = {
            "folder": "En " + os.path.join("…", *(os.path.basename(os.path.normpath(x)) for x in (self.folder, self.out)), A.DIR),
            "link": "Ya compartiste un adelanto: se pone al día en el mismo enlace." if live else
                    "En tu Google Drive. Solo estas fotos, y se quedan también en la carpeta."}
        self.l_way = label("", "muted")
        v.addWidget(self.l_way)
        self.link_w = QWidget()
        lv = QVBoxLayout(self.link_w)
        lv.setContentsMargins(0, 4, 0, 0)
        lv.setSpacing(6)
        two = QHBoxLayout()
        self.cb_days, self.cb_role = QComboBox(), QComboBox()
        for d, t in ((7, "En 7 días"), (30, "En 30 días"), (90, "En 90 días"), (None, "No caduca")):
            self.cb_days.addItem(t, d)
        self.cb_days.setCurrentIndex(max(0, next((i for i in range(self.cb_days.count()) if self.cb_days.itemData(i) == o["days"]), 1)))
        self.cb_days.currentIndexChanged.connect(lambda i: self.set_opt(days=self.cb_days.itemData(i)))
        for c, t in ((False, "Ver y descargar"), (True, "Ver, descargar y comentar")):
            self.cb_role.addItem(t, c)
        self.cb_role.setCurrentIndex(int(o["comments"]))
        self.cb_role.currentIndexChanged.connect(lambda i: self.set_opt(comments=self.cb_role.itemData(i)))
        for text, cb in (("Caduca", self.cb_days), ("El cliente puede", self.cb_role)):
            x = QVBoxLayout()
            x.setSpacing(2)
            x.addWidget(label(text, "muted"))
            cb.setAccessibleName(text)
            cb.setMinimumWidth(80)
            x.addWidget(cb)
            two.addLayout(x, 1)
        lv.addLayout(two)
        self.e_name, self.e_msg = QLineEdit(o["name"]), QLineEdit(o["message"])
        for text, e, key in (("Nombre", self.e_name, "name"), ("Mensaje", self.e_msg, "message")):
            lv.addWidget(label(text, "muted"))
            e.setAccessibleName(text)
            e.setMaxLength(200)
            e.setCursorPosition(0)
            e.textChanged.connect(lambda t, key=key: self.set_opt(**{key: t.strip()}))
            lv.addWidget(e)
        lv.addWidget(title("Qué recibe el cliente"))
        f = QFrame()
        f.setObjectName("adClient")
        f.setStyleSheet("QFrame#adClient { background: #F6F2EA; border-radius: 8px; } QFrame#adClient QLabel { color: #2A2622; background: transparent; }")
        fv = QVBoxLayout(f)
        fv.setContentsMargins(12, 10, 12, 10)
        fv.setSpacing(4)
        self.l_name = label(o["name"])
        self.l_name.setStyleSheet("font-size: 14pt; font-weight: 600;")
        fv.addWidget(self.l_name)
        self.l_msg = label("")
        fv.addWidget(self.l_msg)
        ph = QHBoxLayout()
        ph.setSpacing(5)
        for k in p.sel[:: max(1, len(p.sel) // 5)][:5]:
            ph.addWidget(Pic(self.thumb(k), QSize(52, 38)))
        ph.addStretch(1)
        fv.addLayout(ph)
        lv.addWidget(f)
        v.addWidget(self.link_w)
        v.addStretch(1)
        h.addWidget(scroll(c2), 1)
        # ---- antes de enviar
        c3, v = card()
        v.addWidget(title("Antes de enviar"))
        self._permits(v)
        v.addWidget(title("Tarda"))
        v.addWidget(label(f"Solo se editan estas {fmt(len(p.sel))}. Te dice cuánto falta mientras trabaja y puedes seguir con otra cosa.",
                          "muted"))
        v.addStretch(1)
        self.l_drive = label(NO_DRIVE, "muted")
        self.l_drive.setStyleSheet(f"color: {T.WARN};")
        v.addWidget(self.l_drive)
        h.addWidget(c3, 1)
        self.b_ok = button("", self.accept, "primary")
        self.footer("El enlace lo mandas tú.", button("‹ Elegir", lambda: self.go("grid")), self.b_ok)
        self._sync()
        return w

    def _pair(self, a: str, b: str) -> QHBoxLayout:
        x = QHBoxLayout()
        x.addWidget(label(a), 1)
        lb = label(b)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lb.setStyleSheet(f"font-weight: 600; color: {T.TEXT_STRONG};")
        x.addWidget(lb, 1)
        return x

    def _permits(self, v) -> None:
        p, ck = self.pick, self.ck
        n = len(p.sel)
        if ck.errors:
            v.addWidget(notice("No se han podido mirar los permisos", "Hasta arreglarlo no se puede crear el enlace: alguien puede haber "
                                                                      "dicho que no.\n· " + "\n· ".join(ck.errors[:4]), "error"))
            return
        v.addWidget(notice("Permisos revisados", f"Nadie bloqueado en estas {fmt(n)}."))
        names = ck.names(p.sel)
        if names:
            k = len(names)
            v.addWidget(notice(f"{k} personas sin respuesta" if k > 1 else "Una persona sin respuesta",
                               "No consta si se pueden publicar." if k > 1 else "No consta si se puede publicar.", "warn"))
            row = QHBoxLayout()
            self.b_who = button("Ver cuáles", self.show_asking, tip="\n".join(names))
            row.addWidget(self.b_who)
            self.b_other = button("Cambiarlas", self.swap_asking, tip="Pone en su lugar fotos en las que no salen")
            self.b_other.setVisible(any(x in ck.sure for x in p.sel))
            row.addWidget(self.b_other)
            row.addStretch(1)
            v.addLayout(row)
        elif not self._known():
            v.addWidget(label("PhootFlow solo sabe lo que has apuntado en tus espacios. Mira tú si sale alguien que no quiera.", "muted"))
        doubts = sum(1 for x in p.sel if p.by_key[x]["doubts"])
        if doubts:
            v.addWidget(notice(f"{photos_text(doubts)} para mirar", "Entran porque las elegiste tú o llevan ★.", "warn"))

    def _known(self) -> bool:
        return bool(self.ck.blocked or self.ck.asking)

    def show_asking(self) -> None:
        ks = [k for k in self.pick.sel if k in self.ck.asking]
        sure = [k for k in ks if k in self.ck.sure]
        self.cur = (sure or ks)[0]
        names = self.ck.names(self.pick.sel)
        self.go("grid")
        self.say(("Sin respuesta: " if sure else "Estuvieron en estos momentos y no han contestado: ") + ", ".join(names[:6])
                 + (f" y {len(names) - 6} más" if len(names) > 6 else "") + "."
                 + (" Sus fotos van con el borde ámbar." if sure else " No consta en qué fotos salen: míralas."))

    def swap_asking(self) -> None:
        n = A.swap_asking(self.pick, self.ck)
        self.save_draft()
        self.go("accept")
        self.say(f"Cambiadas {photos_text(n)}." if n else "No quedan otras buenas que poner en su lugar.")

    def say(self, text: str) -> None:
        for i in range(self.foot.count()):
            lb = self.foot.itemAt(i).widget()
            if isinstance(lb, QLabel):
                return lb.setText(text)

    def set_opt(self, **ch) -> None:
        self.opts.update(ch)
        self._sync()

    def _sync(self) -> None:
        o, link = self.opts, self.opts["way"] == "link" and not self.ck.errors
        self.link_w.setVisible(link)
        self.l_way.setText(self.way_text["link" if link else "folder"])
        self.l_drive.setVisible(link and self.drive() is None)
        self.b_ok.setText("Editar y crear el enlace" if link else "Editar y guardar en la carpeta")
        self.b_ok.setEnabled(bool(self.pick.sel) and not (o["mark"] and not o["mark_text"]) and not (link and not o["name"]))
        self.l_name.setText(o["name"])
        self.l_msg.setText(" · ".join(x for x in (o["message"], f"Un adelanto, {photos_text(len(self.pick.sel))}") if x))

    def drive(self):
        import module_share_ui as MSU
        return MSU._drive(self.m.cfg_dir)

    # ---- editar solo esas y dejarlas listas
    def accept(self) -> None:
        m, o = self.m, dict(self.opts)
        link = o["way"] == "link" and not self.ck.errors
        drive = self.drive() if link else None
        if link and drive is None:
            return self.say(NO_DRIVE)
        if m._working() or self._exporting:
            return self.say("Espera a que termine lo que está haciendo.")
        try:
            A.store(self.wd, options=o)
        except OSError as e:
            return self.say(f"No se pudo guardar: {claro(e)}")
        import edits_engine as EE
        import review
        keys = list(self.pick.sel)
        photos = [self.photos[k] for k in keys]
        st = A.settings(m.settings())
        work = A.stage(self.out)
        os.makedirs(work, exist_ok=True)
        A.forget_retouched(work, st, photos, [*review.pending_studio_paths(self.folder), *EE.pending_events(self.folder)])
        job = {"keys": keys, "photos": photos, "st": st, "work": work, "out": self.out, "wd": self.wd, "opts": o, "drive": drive,
               "cfg": m.cfg_dir}
        self.done_item, self.url, self._exporting = job, "", True
        self.export_note = f"Editando {photos_text(len(keys))}. Puedes seguir con otra cosa."
        self.reveal(photos, st, work, "Editando el adelanto", lambda w: self._revealed(w, job))
        self.go("done")

    def _revealed(self, w, job: dict) -> None:
        if w.cancel:
            self._exporting = False
            return self._note("Cancelado. Lo que ya estaba editado no se repite si vuelves a intentarlo.", warn=True)

        def work(t):
            res = A.finish(job["out"], job["work"], job["st"], job["photos"], job["opts"], job["cfg"],
                           lambda a, b: t.progress.emit(f"Preparando {a} de {b}", a / b), lambda: t.stop)
            res["pub"] = None
            if job["drive"] is not None and res["files"] and not t.stop:
                try:
                    res["pub"] = A.publish(job["drive"], job["cfg"], job["out"], job["opts"]["name"], res["files"], job["opts"],
                                           lambda a, b, *_: t.progress.emit(f"Subiendo a Drive {a} de {b}", a / max(1, b)))
                except Exception as e:  # noqa: BLE001 — las fotos ya están en la carpeta: se dice y se queda ahí
                    res["pub"] = e
            if res["files"] and not t.stop:
                pub = res["pub"]
                A.record(job["wd"], job["keys"], res, pub.get("url", "") if isinstance(pub, dict) else "")
            return res
        self._task = th = _Task(work)
        self._keep(th)
        th.progress.connect(self._note)
        th.ended.connect(lambda r: self._finished(r, job))
        th.start()

    def _finished(self, r, job: dict) -> None:
        self._exporting, self._task = False, None
        if isinstance(r, Exception):
            return self._note(f"No se ha podido terminar: {claro(r)}", 1.0, True)
        job["path"] = r["folder"]
        n, pub, warn = len(r["files"]), r["pub"], bool(r["missing"])
        if not n:
            return self._note("No se ha podido editar ninguna. Mira el aviso de cada foto en EVENTS.", 1.0, True)
        t = f"{photos_text(n)} en la carpeta «{A.DIR}»."
        if r["missing"]:
            t += f" Sin editar: {', '.join(r['missing'][:3])}" + (f" y {len(r['missing']) - 3} más." if len(r["missing"]) > 3 else ".")
        if isinstance(pub, Exception):
            t, warn = t + f" El enlace no se ha creado: {claro(pub)}", True
        elif pub:
            self.url = pub["url"]
            QGuiApplication.clipboard().setText(self.share_text(job))
            t += " El enlace está listo y copiado con tu mensaje: mándalo tú."
            if pub["out"]:
                t, warn = t + f" {photos_text(len(pub['out']))} se han quedado fuera del enlace: {pub['out'][0][1]}", True
        if self.pick is not None and self.wd == job["wd"]:
            self.saved = A.load(self.wd)
        self._note(t, 1.0, warn)

    def share_text(self, job: dict | None = None) -> str:
        msg = (job or self.done_item)["opts"]["message"]
        return f"{msg}\n{self.url}" if msg else self.url

    # ================================================================ hecho
    def _done_buttons(self) -> None:
        there = bool(self.done_item and os.path.isdir(self.done_item.get("path") or ""))
        self.b_folder.setVisible(there)
        self.b_copy.setVisible(bool(self.url))
        self.b_open.setVisible(bool(self.url))
        self.b_again.setVisible(not self._exporting)
        self.b_again.setEnabled(not self._exporting)
        self.h1.setText(tr("Editando el adelanto" if self._exporting else "Adelanto listo" if there else "Adelanto sin terminar"))

    def _page_done(self) -> QWidget:
        job = self.done_item
        self.heading("Editando el adelanto", "Las marcas de la sesión no han cambiado, y estas fotos no cuentan como entregadas.")
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        f, fv = card(14, 8)
        self.done_note = label(self.export_note)
        fv.addWidget(self.done_note)
        self.done_bar = QProgressBar()
        self.done_bar.setTextVisible(False)
        self.done_bar.setFixedHeight(6)
        self.done_bar.hide()
        fv.addWidget(self.done_bar)
        r = QHBoxLayout()
        r.setSpacing(8)
        self.b_copy = button("Copiar mensaje y enlace", lambda: (QGuiApplication.clipboard().setText(self.share_text()),
                                                                 self.done_note.setText("Copiado: pégalo donde se lo mandes al cliente.")))
        self.b_open = button("Abrir el enlace", lambda: QDesktopServices.openUrl(QUrl(self.url)))
        self.b_folder = button("Abrir la carpeta", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(job["path"])))
        for b in (self.b_copy, self.b_open, self.b_folder):
            r.addWidget(b)
        r.addStretch(1)
        fv.addLayout(r)
        v.addWidget(f)
        box = QWidget()
        fl = FlowLayout(box, 7)
        for k in job["keys"]:
            fl.addWidget(Pic(self.thumb(k), PIC, "", os.path.splitext(k)[0]))
        v.addWidget(scroll(box), 1)
        self.b_again = button("‹ Cambiar algo", lambda: self.go("accept"))
        self.footer("Lo encuentras luego en «Enlaces compartidos»." if job["drive"] is not None else "", self.b_again,
                    button("Volver a EVENTS", self.close_view, "primary"))
        self._done_buttons()
        return w

    def back(self) -> None:
        if self.page in ("grid", "wait"):
            return self.close_view()
        if self.page == "done":
            return self.close_view()
        self.go("grid")

    def keyPressEvent(self, e):
        if self.page == "grid" and self.pick.sel and e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            ks = [k for k in self.pics]
            i = ks.index(self.cur) if self.cur in ks else 0
            self.choose(ks[max(0, min(len(ks) - 1, i + (1 if e.key() in (Qt.Key_Right, Qt.Key_Down) else -1)))])
            return self.rows_sc.ensureWidgetVisible(self.pics[self.cur])
        super().keyPressEvent(e)

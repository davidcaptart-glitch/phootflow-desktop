"""Las páginas de «Entrégame 120» después de la propuesta (lámina Entregame120, pantallas 3–9): caras en grande, por
persona, cambiar una por otra, si no cuadra, si no hay bastantes y aceptar. Ver `events_pick_ui`.

Las caras y su expresión se leen en `FaceReader` (un hilo, la vista previa del análisis, YuNet y MediaPipe locales) y
solo viven en memoria: no se guarda nada de ellas.
"""
from __future__ import annotations

import os

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
                               QListWidgetItem, QMenu, QProgressBar, QRadioButton, QVBoxLayout, QWidget)

import engine as E
import events_pick as P
import shell_inside as IN
import theme as T
from events_pick_ui import (MiniDelegate, PickBase, Pic, button, card, clear, fmt, framed, label, notice, pick_color, scroll, segments, title)
from textos import claro

MIN_FACE = 0.02          # más pequeñas (fracción del ancho de la foto) no se enseñan: son del público
MAX_FACES = 24
BLUR_REL = 0.4           # una cara con menos de esta fracción del detalle de la mejor de la tira = «Menos nítida»
COLORS = {"ok": T.OK, "warn": T.WARN, "no": T.DANGER, "": T.LINE}


def ink(kind: str) -> str:
    """El color de ese aviso como letra: en el marco nuevo, el rojo que se lee."""
    return T.DANGER_TEXT if kind == "no" and framed() else COLORS[kind]


# ------------------------------------------------------------------ leer las caras
def read_faces(bgr: np.ndarray, expressions: bool = True) -> list[dict]:
    """[{box normalizada, crop, detail, expr}] de más grande a más pequeña. `expr` None = no se puede juzgar."""
    h, w = bgr.shape[:2]
    rgb = np.ascontiguousarray(bgr[..., ::-1])
    raw = E.faces_raw_shared(rgb)
    raw = raw[raw[:, 2] >= MIN_FACE * w] if len(raw) else raw
    ex = [None] * len(raw)
    if expressions and len(raw) and E.EYES["ready"]:
        import eyes
        try:
            ex = eyes.face_expressions(rgb.astype(np.float32) / 255.0, raw)
        except Exception:  # noqa: BLE001 — sin la lectura, las caras se ven igual
            ex = [None] * len(raw)
    out = []
    for f, e in zip(raw, ex):
        x, y, fw, fh = (float(v) for v in f[:4])
        a = bgr[int(max(0, y)):int(min(h, y + fh)), int(max(0, x)):int(min(w, x + fw))]
        if not a.size:
            continue
        g = cv2.resize(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (96, 96), interpolation=cv2.INTER_AREA)
        out.append({"box": (x / w, y / h, (x + fw) / w, (y + fh) / h), "px": fw,
                    "detail": float(cv2.Laplacian(g, cv2.CV_64F).var()), "expr": e if isinstance(e, dict) else None})
    return sorted(out, key=lambda d: -d["px"])[:MAX_FACES]


def tell(face: dict, best_detail: float = 0.0) -> tuple[str, str]:
    """(texto, «ok» | «warn» | «no» | «») de una cara, solo con lo medido."""
    import eyes
    e = face["expr"]
    iss = list(e.get("issues", ())) if e else []
    if "eyes" in iss:
        return eyes.EXPR_ISSUES["eyes"], "no"
    if best_detail and face["detail"] < BLUR_REL * best_detail:
        return "Menos nítida", "warn"
    if iss:
        return eyes.EXPR_ISSUES[iss[0]], "warn"
    if e is None:
        return "Ojos: no se distinguen", ""
    return ("Ojos abiertos, sonríe" if e.get("smile", 0) >= eyes.EXPR_SMILE else "Ojos abiertos"), "ok"


class FaceReader(QThread):
    read = Signal(str, object)

    def __init__(self, photos: list, model_dir: str):
        super().__init__()
        self.photos, self.model_dir, self.stop = photos, model_dir, False

    def run(self):
        import eyes
        import people_ui as PUI
        if not E.EYES["ready"] and os.path.exists(os.path.join(self.model_dir, eyes.MODEL_NAME)):
            E.setup_eyes(self.model_dir)            # solo si ya está descargado: mirar caras no baja nada
        for k, ph in self.photos:
            if self.stop:
                return
            try:
                a = PUI._preview_bgr(ph)
                got = read_faces(a) if a is not None else []
            except Exception:  # noqa: BLE001 — una foto que no se lee no para las demás
                got = []
            self.read.emit(k, got)


class CopyThread(QThread):
    progress = Signal(int, int)
    ended = Signal(int, object)

    def __init__(self, files):
        super().__init__()
        self.files, self.stop = files, False

    def run(self):
        n, bad = P.copy_delivery(self.files, lambda a, b: self.progress.emit(a, b), lambda: self.stop)
        self.ended.emit(n, bad)


# ------------------------------------------------------------------ páginas
class PickView(PickBase):
    def __init__(self, main):
        super().__init__(main)
        self._faces: dict[str, list] = {}
        self._reader: FaceReader | None = None
        self.view_mode = "burst"
        self.chosen = ""                    # en la página de caras: la que se mira (puede no ser la elegida)
        self.person = ""
        self.done_item: dict | None = None
        self._copy: CopyThread | None = None
        self.export_note = ""
        self._exporting = False

    def start(self) -> bool:
        self._faces.clear()
        return super().start()

    # ---- caras: pedirlas y pintarlas
    def want_faces(self, keys: list[str], then) -> None:
        """Lee las que falten en un hilo y llama a `then(clave)` con cada una."""
        self._then = then
        todo = [(k, self.photos[k]) for k in keys if k not in self._faces and k in self.photos]
        if self._reader is not None:
            self._reader.stop = True
        if not todo:
            return
        th = self._reader = FaceReader(todo, os.path.join(self.m.cfg_dir, "modelos"))
        self.m._threads.add(th)             # no se destruye en marcha
        th.finished.connect(lambda th=th: self.m._threads.discard(th))
        th.read.connect(self._got_faces)
        th.start()

    def _got_faces(self, k: str, faces: list) -> None:
        if self.pick is None:
            return
        self._faces[k] = faces
        self.pick.expr[k] = [f["expr"] for f in faces]
        if self._then is not None:
            self._then(k)

    def face_pm(self, k: str, face: dict, size: int) -> QPixmap | None:
        import people_ui as PUI
        ph = self.photos.get(k)
        a = PUI._preview_bgr(ph) if ph is not None else None
        return PUI.face_pixmap(a, face["box"], size, False) if a is not None else None

    def who_is(self, k: str, face: dict) -> str:
        """La persona de esa cara (la caja del análisis que más se le superpone); «» si no se sabe."""
        pp = self.m.people_bar.people if E.faces_enabled() and self.pick.names else None
        if pp is None:
            return ""
        import people as PE
        best, pid = 0.3, ""
        for fk, p in pp.assign.items():
            if PE.photo_of(fk) == k and p in self.pick.names and fk in pp.faces:
                v = _iou(pp.faces[fk]["box"], face["box"])
                if v > best:
                    best, pid = v, p
        return pid

    def person_pm(self, pid: str, size: int = 40) -> QPixmap | None:
        pp = self.m.people_bar.people
        if pp is None:
            return None
        ks = [k for k in pp.members(pid) if k in pp.faces]
        if not ks:
            return None
        cache = getattr(self.m.people_bar, "_cache", None)
        import people_ui as PUI
        if cache is None:
            cache = self._fc = getattr(self, "_fc", None) or PUI.FaceCache(self.m.photos)
        return cache.get(pp, max(ks, key=lambda k: pp.faces[k].get("q", 0)), size, True)

    # ================================================================ 3 y 4 · caras en grande
    def show_faces(self, k: str) -> None:
        self.cur = self.chosen = k
        self.view_mode = "group" if self.pick.by_key[k]["faces"] >= 3 else "burst"
        self.go("faces")

    def _page_faces(self) -> QWidget:
        p, k = self.pick, self.cur
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.faces_box = QVBoxLayout()
        v.addLayout(self.faces_box, 1)
        seqs = p.burst(k)
        self.strip = sorted(seqs, key=lambda x: (x != k, abs(seqs.index(x) - seqs.index(k))))[:8]
        self.strip = [x for x in seqs if x in self.strip]
        self.faces_fill()
        self.want_faces(self.strip, lambda _k: self.page == "faces" and self.faces_fill())        # las que faltan llegan tarde: ya puede verse otra página
        return w

    def faces_fill(self) -> None:
        clear(self.faces_box)
        k, n = self.cur, len(self.strip)
        group = self.view_mode == "group"
        self.heading(("La misma foto de grupo" if group else "La misma jugada") + f", {fmt(n)} fotos" if n > 1 else
                     "Las caras, en grande",
                     "Todas las caras a la vez, ordenadas por cuántas salen bien." if group else
                     "La cara de cada una, al mismo tamaño, para comparar de un vistazo.")
        self.faces_box.addWidget((self._group if group else self._burst)())
        sel = self.pick.sel
        prev, nxt = button("‹ Anterior", lambda: self.step(-1)), button("Siguiente ›", lambda: self.step(1))
        seg = segments([("burst", "Una cara"), ("group", "Todas las caras")], self.view_mode)
        seg.changed.connect(self._face_mode)
        out = button("Cambiarla…", lambda: self.show_swap(k), tip="Quitarla y que entre otra")
        if self.chosen != k:
            ok = button("Poner esta en su lugar", self.take_chosen, "primary")
        else:
            ok = button("Está bien", lambda: self.go("grid"), "primary")
        if framed():                             # abajo solo van los pasos: la vista se elige en el panel
            self.faces_side.body.insertWidget(0, seg)
            seg = None
        self.footer("Es una propuesta: manda lo que tú veas.", *([seg] if seg is not None else []), out, ok, left=(prev, nxt))
        prev.setEnabled(k in sel and sel.index(k) > 0)
        nxt.setEnabled(k in sel and sel.index(k) < len(sel) - 1)

    def _face_mode(self, k: str) -> None:
        self.view_mode = k
        self.faces_fill()

    def step(self, d: int) -> None:
        keys = self.pick.sel
        i = keys.index(self.cur) + d if self.cur in keys else 0
        if 0 <= i < len(keys):
            self.show_faces(keys[i])

    def _take(self, k: str) -> None:
        self.chosen = k
        self.take_chosen()

    def take_chosen(self) -> None:
        old, new = self.cur, self.chosen
        if self.pick.swap(old, new):
            self.cur = new
            self.changed()
            self.show_faces(new)

    def _best_detail(self) -> float:
        return max([f[0]["detail"] for x in self.strip if (f := self._faces.get(x))], default=0.0)

    def _burst(self) -> QWidget:
        p, k = self.pick, self.chosen
        left, v = self.side("Las caras", 196)
        self.faces_side = left
        if framed():
            self._why(v, k)
        who = [x for x in p.names if x in p.people.get(k, ())]
        if who:
            v.addWidget(title("Quién sale"))
            for x in who[:6]:
                r = QHBoxLayout()
                r.addWidget(Pic(self.person_pm(x), QSize(34, 34)))
                r.addWidget(label(p.names[x]), 1)
                v.addLayout(r)
        v.addWidget(title("Momento"))
        t = p.by_key[k]["time"]
        v.addWidget(label(p.moment_name(p.assigned[k]) + (f" · {t:%H:%M}" if t else "")))
        ts = [p.team_names[x] for x in p.team_names if x in p.teams.get(k, ())]
        if ts:
            v.addWidget(title("Equipo"))
            v.addWidget(label(", ".join(ts)))
        v.addStretch(1)
        v.addWidget(label("Las caras se amplían de la foto tal como es, sin retocar.", "muted"))
        mid = QVBoxLayout()
        mid.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        big = BigPic(self.big(k), T.OK if k == self.cur else pick_color(T.VIOLET_LIGHT))
        top.addWidget(big, 1)
        if not framed():
            why, wv = card()
            why.setFixedWidth(270)
            self._why(wv, k)
            wv.addStretch(1)
            top.addWidget(why)
        mid.addLayout(top, 1)
        row = QHBoxLayout()
        row.setSpacing(10)
        best = self._best_detail()
        for x in self.strip:
            row.addWidget(self._face_card(x, best))
        row.addStretch(1)
        mid.addLayout(row)
        return self.body(left, mid)

    def _why(self, v, k: str) -> None:
        good, bad = self.pick.why(k)
        in_ = k in self.pick.sel
        v.addWidget(title("Por qué esta" if in_ else "A su favor"))
        for g in good:
            v.addWidget(_mark(g, T.OK, "✓"))
        if bad:
            v.addWidget(title("En contra"))
            for b in bad:
                v.addWidget(_mark(b, T.WARN, "–"))
        if self.pick.by_key[k]["fixable"]:
            v.addWidget(label("«Mejorar con IA» puede ayudar: se elige en la revisión.", "muted"))

    def _face_card(self, k: str, best: float) -> QFrame:
        f, v = card(7, 5)
        fs = self._faces.get(k)
        text, kind = ("Leyendo…", "") if fs is None else ("Sin caras", "") if not fs else tell(fs[0], best)
        pm = self.face_pm(k, fs[0], 132) if fs else self.thumb(k)
        pic = Pic(pm, QSize(132, 132), T.OK if k == self.cur else (pick_color(T.VIOLET_LIGHT) if k == self.chosen else ""),
                  self.name(k))
        pic.clicked.connect(lambda: self._choose(k))
        v.addWidget(pic)
        lb = label(text)
        lb.setAlignment(Qt.AlignCenter)
        lb.setFixedWidth(132)
        if kind:
            lb.setStyleSheet(f"color: {ink(kind)};")
        v.addWidget(lb)
        return f

    def _choose(self, k: str) -> None:
        self.chosen = k
        self.faces_fill()

    def group_score(self, k: str) -> tuple[int, int, int]:
        """(caras con los ojos abiertos y nítidas, caras que se pueden juzgar, caras)."""
        fs = self._faces.get(k) or []
        best = max([f["detail"] for f in fs], default=0.0)
        got = [tell(f, best * 0.5)[1] for f in fs]
        return got.count("ok"), sum(1 for g in got if g), len(fs)

    def _group(self) -> QWidget:
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        rest = [x for x in self.strip if x != self.cur]
        rest.sort(key=lambda x: (-self.group_score(x)[0], -self.pick.scores[x]["score"]))
        if self.chosen in rest:
            rest.insert(0, rest.pop(rest.index(self.chosen)))
        for x, head in [(self.cur, "La que está elegida")] + [(x, "La siguiente") for x in rest[:1]]:
            f, v = card()
            top = QHBoxLayout()
            pic = Pic(self.thumb(x), QSize(190, 116), T.OK if x == self.cur else "")
            pic.clicked.connect(lambda x=x: self._choose(x))
            top.addWidget(pic)
            tx = QVBoxLayout()
            tx.addWidget(label(head, "noticeTitle"))
            fs = self._faces.get(x)
            if fs is None:
                tx.addWidget(label("Leyendo las caras…", "muted"))
            else:
                ok, seen, n = self.group_score(x)
                bad = [i for i in fs if tell(i, 0)[1] == "no"]
                s = f"{seen - len(bad)} de {seen} con los ojos abiertos" if seen else "No se distinguen los ojos"
                lb = label(s)
                lb.setStyleSheet(f"color: {T.WARN if bad else T.OK if seen else T.MUTED};")
                tx.addWidget(lb)
                tx.addWidget(label(f"{n} {'cara' if n == 1 else 'caras'}. " + (
                    f"{n - seen} demasiado pequeñas para juzgarlas." if n > seen else ""), "muted"))
            if x != self.cur:
                tx.addWidget(button("Poner esta en su lugar", lambda x=x: self._take(x)), 0, Qt.AlignLeft)
            tx.addStretch(1)
            top.addLayout(tx, 1)
            v.addLayout(top)
            grid = QWidget()
            g = QGridLayout(grid)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(10)
            mx = max([i["detail"] for i in fs or []], default=0.0)
            for i, fc in enumerate(fs or []):
                text, kind = tell(fc, mx * 0.5)
                c = QVBoxLayout()
                c.setSpacing(3)
                c.addWidget(Pic(self.face_pm(x, fc, 104), QSize(104, 104), COLORS[kind] if kind in ("no", "warn") else "",
                                text), 0, Qt.AlignHCenter)
                nm = self.pick.names.get(self.who_is(x, fc), "")
                lb = label(nm or text)
                lb.setAlignment(Qt.AlignCenter)
                if kind in ("no", "warn"):
                    lb.setStyleSheet(f"color: {ink(kind)};")
                    lb.setText(f"{nm} · {text.lower()}" if nm else text)
                c.addWidget(lb)
                g.addLayout(c, i // 4, i % 4)
            g.setRowStretch(99, 1)
            v.addWidget(scroll(grid), 1)
            h.addWidget(f, 1)
        if framed():
            f, v = self.side("Las caras")
            self.faces_side = f
            self._why(v, self.chosen)
            if not rest:
                v.addWidget(label("No hay otra parecida con la que comparar.", "muted"))
            return self.body(f, h)
        if not rest:
            f, v = card()
            self._why(v, self.cur)
            v.addWidget(label("No hay otra parecida con la que comparar.", "muted"))
            v.addStretch(1)
            f.setFixedWidth(300)
            h.addWidget(f)
        w = QWidget()
        w.setLayout(h)
        return w

    # ================================================================ 5 · por persona
    def _page_people(self) -> QWidget:
        p = self.pick
        self.heading("Que no falte nadie", f"Cuántas veces sale cada persona en las {fmt(len(p.sel))}.")
        left, v = self.side("Que no falte nadie", 360)
        v.addWidget(label("Las que salen menos, primero", "noticeTitle"))
        self.plist = QListWidget()
        self.plist.setFocusPolicy(Qt.NoFocus)
        table = p.people_table()
        for d in table:
            f = QWidget()
            r = QHBoxLayout(f)
            r.setContentsMargins(6, 4, 8, 4)
            r.addWidget(Pic(self.person_pm(d["id"], 30), QSize(30, 30)))
            r.addWidget(label(d["name"], wrap=False), 1)
            low = d["have"] < d["want"]
            dots = label("■" * min(d["have"], 8), wrap=False)
            dots.setStyleSheet(f"color: {T.WARN if low else pick_color(T.VIOLET_LIGHT)}; letter-spacing: 2px;")
            r.addWidget(dots)
            n = label(f"{d['have']} {'foto' if d['have'] == 1 else 'fotos'}", wrap=False)
            n.setStyleSheet(f"color: {T.WARN if low else T.MUTED};")
            r.addWidget(n)
            it = QListWidgetItem()
            it.setData(Qt.UserRole, d["id"])
            it.setSizeHint(QSize(10, 40))
            self.plist.addItem(it)
            self.plist.setItemWidget(it, f)
        v.addWidget(self.plist, 1)
        if framed():
            self.plist.setMinimumHeight(min(len(table), 12) * 40 + 4)
        self.pbox = QVBoxLayout()
        w = self.body(left, self.pbox)
        ids = [d["id"] for d in table]
        if self.person not in ids:
            self.person = ids[0] if ids else ""
        self.plist.currentItemChanged.connect(lambda it, _o: self._person(it.data(Qt.UserRole)) if it else None)
        if ids:
            self.plist.setCurrentRow(ids.index(self.person))
        self.footer("Con el reconocimiento de caras. ¿Alguien está mal? Se corrige en Personas y las cuentas se rehacen "
                    "al volver a entrar.", button("Listo", lambda: self.go("grid"), "primary"))
        return w

    def _person(self, pid: str) -> None:
        self.person = pid
        p = self.pick
        clear(self.pbox)
        d = next(x for x in p.people_table() if x["id"] == pid)
        f, v = self.pane()
        top = QHBoxLayout()
        top.addWidget(Pic(self.person_pm(pid, 48), QSize(48, 48)))
        tx = QVBoxLayout()
        tx.addWidget(label(d["name"], "noticeTitle"))
        tx.addWidget(label((f"Pediste {p.request['person']} y tiene {d['have']}." if d["want"] else
                            f"No pides un mínimo. Tiene {d['have']}.") +
                           f" Sale en {fmt(d['photos'])} {'foto' if d['photos'] == 1 else 'fotos'} de la sesión.", "muted"))
        top.addLayout(tx, 1)
        lack = d["want"] - d["have"]
        if lack > 0:
            lb = label(f"Faltan {lack}" if lack > 1 else "Falta 1", wrap=False)
            lb.setStyleSheet(f"color: {T.WARN}; font-weight: 600;")
            top.addWidget(lb)
        if p.request["person"]:
            skip = pid in p.request["skip"]
            top.addWidget(button("Volver a pedirla" if skip else "No pedir un mínimo",
                                 lambda: self._skip(pid, not skip), tip="Para el público o quien no haga falta"))
        v.addLayout(top)
        rest = p.photos_with(pid)
        good = [k for k in rest if not p.by_key[k]["doubts"]]
        if d["want"] and d["avail"] < d["want"]:
            v.addWidget(notice(f"Con las buenas, {d['name']} se queda en {d['avail']}",
                               "Te lo digo en vez de colar una mala sin avisar. Las dudosas están debajo: decides tú.",
                               "warn"))
        g = QGridLayout()
        g.setSpacing(12)
        for i, k in enumerate(rest[:9]):
            c, cv = card(10, 6)
            if not framed():
                c.setStyleSheet(f"QFrame#wsCard {{ background: {T.SURFACE_3}; }}")
            pic = Pic(self.thumb(k), QSize(236, 138), "" if k in good else T.WARN, "Verla en grande")
            pic.clicked.connect(lambda k=k: self._peek(k))
            cv.addWidget(pic)
            seq = self.pick.seqs.get(k)
            rep = seq is not None and any(self.pick.seqs.get(x) == seq for x in p.sel)
            t = ", ".join(p.by_key[k]["doubts"]) or ("Buena, parecida a otra que ya entra" if rep else "Buena")
            lb = label(t)
            lb.setStyleSheet(f"color: {T.TEXT if k in good else T.WARN};")
            cv.addWidget(lb)
            cv.addWidget(button("Añadirla" if k in good else "Añadirla igual", lambda k=k: self._add(k)))
            g.addWidget(c, i // 3, i % 3)
        g.setRowStretch(9, 1)
        g.setColumnStretch(3, 1)
        box = QWidget()
        box.setLayout(g)
        g.setContentsMargins(0, 0, 0, 0)
        v.addWidget(scroll(box), 1)
        if not rest:
            v.insertWidget(1, label("Todas las fotos en las que sale y que no has descartado ya están elegidas.", "muted"))
        elif len(rest) > 9:
            v.addWidget(label(f"y {fmt(len(rest) - 9)} más", "muted"))
        self.pbox.addWidget(f)

    def _skip(self, pid: str, on: bool) -> None:
        self.pick.skip_person(pid, on)
        self.save_draft()
        self.go("people")

    def _peek(self, k: str) -> None:
        self.cur = self.chosen = k
        self.view_mode = "burst"
        self.go("faces")

    def _add(self, k: str) -> None:
        gone = self.pick.add(k)
        self.save_draft()
        self.go("people")
        n = fmt(len(self.pick.sel))
        self.say(f"Entra {self.name(k)}" + (f" y sale {self.name(gone)}. Siguen siendo {n}." if gone else f". Son {n}.") +
                 " Ctrl+Z lo deshace.")

    # ================================================================ 6 · cambiar una
    def show_swap(self, k: str) -> None:
        if k not in self.pick.sel:
            return self.go("grid")
        self.cur = k
        self.cands = self.pick.candidates(k, 12)
        self.entering = self.cands[0] if self.cands else ""
        self.go("swap")

    def _page_swap(self) -> QWidget:
        p, k = self.pick, self.cur
        self.heading("Quitas una, entra otra", "El número no se mueve si tú no lo mueves.")
        left, v = self.side("¿Cuál entra?", 270)
        if not framed():
            v.addWidget(title("¿Cuál entra?"))
        h = QHBoxLayout()
        h.setSpacing(12)
        v.addWidget(label("La primera es la que toca: primero que nadie se quede corto y luego del mismo momento.", "muted"))
        lst = QWidget()
        lv = QVBoxLayout(lst)
        lv.setContentsMargins(0, 0, 0, 0)
        for x in self.cands:
            r = QHBoxLayout()
            pic = Pic(self.thumb(x), QSize(96, 60), T.OK if x == self.entering else "", self.name(x))
            pic.clicked.connect(lambda x=x: self._enter(x))
            r.addWidget(pic)
            r.addWidget(label(self.pick.why(x)[0][0], "muted"), 1)
            lv.addLayout(r)
        lv.addStretch(1)
        v.addWidget(lst if framed() else scroll(lst), 1)
        v.addWidget(label("La que quitas no vuelve a proponerse.", "muted"))
        for x, head, c in ((k, "Sale", T.DANGER), (self.entering, "Entra", T.OK)):
            f, fv = card()
            f.setStyleSheet(f"QFrame#{f.objectName()} {{ border: 1px solid {c}; }}")
            fv.addWidget(label(head, "h1" if framed() else "noticeTitle"))
            if x:
                fv.addWidget(BigPic(self.big(x), ""), 1)
                good, bad = p.why(x)
                for t in bad[:3]:
                    fv.addWidget(_mark(t, T.WARN, "–"))
                for t in good[:3]:
                    fv.addWidget(_mark(t, T.OK, "✓"))
                if x == self.entering:
                    same = p.assigned[x] == p.assigned[k]
                    fv.addWidget(label("Del mismo momento." if same else
                                       f"De otro momento: {p.moment_name(p.assigned[x])}.", "muted"))
            else:
                fv.addWidget(label("No queda ninguna otra foto buena y distinta. Puedes quitar esta sin cambiarla, o "
                                   "recuperar alguna descartada en la revisión.", "muted"), 1)
            h.addWidget(f, 1)
        w = self.body(left, h)
        ok = button("Cambiarla", self._do_swap, "primary")
        ok.setEnabled(bool(self.entering))
        self.footer("Ctrl+Z la devuelve.", button("Dejarla como está", lambda: self.go("grid")),
                    button(f"Quitar sin cambiarla: {fmt(len(p.sel) - 1)}", self._drop), ok)
        return w

    def _enter(self, x: str) -> None:
        self.entering = x
        self.go("swap")

    def _do_swap(self) -> None:
        old, new = self.cur, self.entering
        if self.pick.swap(old, None if new == self.cands[0] else new):
            self.cur = new
            self.save_draft()
        self.go("grid")
        self.say(f"Sale {self.name(old)} y entra {self.name(new)}. Siguen siendo {fmt(len(self.pick.sel))}.")

    def _drop(self) -> None:
        self.pick.drop(self.cur)
        self.save_draft()
        self.go("grid")

    # ================================================================ 7 · no cuadra
    def _page_conflict(self) -> QWidget:
        p, r, res = self.pick, self.pick.request, self.pick.result
        self.heading("No cuadra, y te digo por qué", "Nunca cambio el número ni me salto una condición sin decirlo.")
        left, v = self.side("No cuadra", 330)
        v.addWidget(title("Lo que has pedido"))
        asks = [f"{fmt(r['n'])} fotos"]
        if p.names and r["person"]:
            asks.append(f"Cada persona, al menos {P._times(r['person'])}")
        if p.team_names and r["team"]:
            asks.append(f"Cada equipo, al menos {r['team']}")
        asks += (["Una sola por ráfaga"] if r["burst"] else []) + (["Tus ★ entran siempre"] if r["favs"] else [])
        asks += ["El reparto por momentos, a mano"] if r["spread"] == "hand" else []
        for a in asks:
            v.addWidget(label("·  " + a))
        if res.over:
            txt = f"Has fijado {fmt(len(res.keys))} fotos entre las tuyas y las ★: {fmt(res.over)} más de las que pides."
        else:
            txt = f"Para que se cumpla todo hacen falta {fmt(res.needed)}, contando con que muchas salen juntas."
        if res.short:
            txt += f" Y de {p._list(res.short)} no hay más fotos buenas, sea cual sea el número."
        v.addWidget(notice(f"No cabe en {fmt(r['n'])}", txt, "warn"))
        ppl = [x for x in res.unmet if x[0] == "p"]
        if ppl:
            v.addWidget(title("A quién le faltaría"))
            row = QHBoxLayout()
            for x in ppl[:5]:
                row.addWidget(Pic(self.person_pm(x[1]), QSize(38, 38), T.WARN, p.names[x[1]]))
            if len(ppl) > 5:
                row.addWidget(label(f"+ {len(ppl) - 5}", "muted"))
            row.addStretch(1)
            v.addLayout(row)
        v.addStretch(1)
        box = QVBoxLayout()
        box.setSpacing(10)
        w = self.body(left, box, 346)
        box.addWidget(label("Elige qué cede", "h1" if framed() else "noticeTitle"))
        self.opts = p.options()
        self.opt_group = QButtonGroup(w)
        self.opt_cards = []
        for i, o in enumerate(self.opts):
            f, fv = card()
            r_ = QHBoxLayout()
            b = QRadioButton(o["title"])
            b.setStyleSheet(f"font-weight: 600; color: {T.TEXT_STRONG};")
            b.setCursor(Qt.PointingHandCursor)
            self.opt_group.addButton(b, i)
            tx = QVBoxLayout()
            tx.addWidget(b)
            tx.addWidget(label(o["text"], "muted"))
            r_.addLayout(tx, 1)
            n = label(fmt(o["n"]), wrap=False)
            n.setStyleSheet(f"font-size: 15pt; font-weight: 700; color: {T.OK if not o['unmet'] else T.WARN};")
            r_.addWidget(n)
            fv.addLayout(r_)
            f.mousePressEvent = lambda _e, b=b: b.setChecked(True)
            self.opt_cards.append(f)
            box.addWidget(f)
        self.opt_group.idToggled.connect(lambda *_: self._opt_mark())
        if self.opts:
            self.opt_group.button(0).setChecked(True)
        box.addStretch(1)
        self.footer("Puedes volver a cambiarlo cuando quieras.", button("‹ Cambiar lo que pido", lambda: self.go("ask")),
                    button("Seguir", self._apply_option, "primary"))
        return w

    def _opt_mark(self) -> None:
        for i, f in enumerate(self.opt_cards):
            on = self.opt_group.checkedId() == i
            f.setStyleSheet(f"QFrame#{f.objectName()} {{ border: {2 if on and framed() else 1}px solid {pick_color(T.VIOLET_LIGHT) if on else T.LINE}; }}")

    def _apply_option(self) -> None:
        i = self.opt_group.checkedId()
        if not 0 <= i < len(self.opts):
            return
        o = self.opts[i]
        if o["id"] == "same":
            return self.go("missing" if self.pick.result.missing else "grid")
        self.after_proposal(self.pick.set_request(**o["request"]))

    # ================================================================ 8 · no hay bastantes
    def _page_missing(self) -> QWidget:
        p, res = self.pick, self.pick.result
        have, lack = len(p.sel), res.missing
        self.heading(f"No hay {fmt(res.target)} buenas", "Hay fotos dudosas que podrían completar. No meto ninguna sin que "
                                                        "la aceptes.")
        self.doubt = p.doubtful()
        left, v = self.side(f"No hay {fmt(res.target)} buenas", 270)
        for head, n, c, sub in (("Lo que hay", have, T.TEXT_STRONG, "fotos buenas y distintas en esta sesión"),
                                ("Lo que pediste", res.target, T.WARN, f"faltan {fmt(lack)}")):
            v.addWidget(title(head))
            lb = label(fmt(n))
            lb.setStyleSheet((T.ui_css(T.UI_TITLE) if framed() else "") + f"font-size: 24pt; font-weight: 700; color: {c};")
            v.addWidget(lb)
            v.addWidget(label(sub, "muted"))
        v.addStretch(1)
        fx = sum(p.by_key[k]["fixable"] for k in self.doubt)
        if fx:
            v.addWidget(notice(f"{fmt(fx)} se pueden arreglar" if fx > 1 else "Una se puede arreglar",
                               "«Mejorar con IA» enfoca y aclara: se elige en la revisión, y ves el resultado antes."))
        out = sum(1 for r in p.rows if not r["keep"])
        if out:
            v.addWidget(label(f"Las {fmt(out)} descartadas no salen aquí. Si quieres alguna, recupérala en la revisión.",
                              "muted"))
        box = QVBoxLayout()
        w = self.body(left, box)
        top = QHBoxLayout()
        shown = self.doubt[:60]
        top.addWidget(label(f"Las {fmt(len(self.doubt))} dudosas, de mejor a peor" if self.doubt else
                            "No quedan más fotos que proponer", "noticeTitle"), 1)
        self.n_marked = label("", "muted", wrap=False)
        top.addWidget(self.n_marked)
        box.addLayout(top)
        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        self.checks = {}
        cols, size = (3, QSize(268, 158)) if framed() and self.window().width() < 1400 else (4, QSize(210, 124))
        if cols == 3 and IN.mode_of(self) == "touch":            # la barra de desplazamiento es más ancha
            size = QSize(256, 151)
        for i, k in enumerate(shown):
            f, fv = card(9, 6)
            pic = Pic(self.thumb(k), size)
            fv.addWidget(pic)
            c = QCheckBox(", ".join(p.by_key[k]["doubts"]) or "Repetida de una ráfaga")
            c.toggled.connect(lambda _on: self._mark_sync())
            pic.clicked.connect(c.toggle)
            fv.addWidget(c)
            self.checks[k] = c
            g.addWidget(f, i // cols, i % cols)
        g.setColumnStretch(cols, 1)
        g.setRowStretch(99, 1)
        box.addWidget(scroll(grid), 1)
        if len(self.doubt) > len(shown):
            box.addWidget(label(f"y {fmt(len(self.doubt) - len(shown))} más", "muted"))
        self.b_more = button("", lambda: self._complete(self.marked()), "primary")
        first = self.doubt[:lack]
        extra = [button(f"Completar con las {fmt(len(first))} primeras" if len(first) > 1 else "Completar con la primera",
                        lambda: self._complete(first))] if first else []
        self.footer("", button("‹ Cambiar lo que pido", lambda: self.go("ask")),
                    *([button(f"Entregar solo las {fmt(have)}", lambda: self._complete([]))] if have else []), *extra,
                    self.b_more)
        self._mark_sync()
        return w

    def marked(self) -> list[str]:
        return [k for k, c in self.checks.items() if c.isChecked()]

    def _mark_sync(self) -> None:
        n = len(self.marked())
        self.n_marked.setText(f"{n} elegidas" if n != 1 else "1 elegida")
        self.b_more.setText(f"Seguir con {fmt(len(self.pick.sel) + n)}")
        self.b_more.setEnabled(n > 0)

    def _complete(self, keys: list[str]) -> None:
        self.pick.complete(keys)
        self.save_draft()
        self.go("grid")

    # ================================================================ 9 · aceptar
    def _page_accept(self) -> QWidget:
        p, r = self.pick, self.pick.request
        n = len(p.sel)
        self.heading(f"Las {fmt(n)}, listas", "Última mirada antes de guardar la entrega.")
        left, v = self.side("La entrega", 330)
        v.addWidget(title("Resumen"))
        mine = sum(1 for k in p.sel if p.hand.get(k) == "in")
        rows = [("Fotos", f"{fmt(n)} justas" if n == r["n"] else f"{fmt(n)} de {fmt(r['n'])}", T.OK if n == r["n"] else T.WARN),
                ("Las que propongo yo", fmt(n - mine), ""), ("Las que has elegido o fijado tú", fmt(mine), "")]
        rows += [(nm, fmt(p.count(("t", t))), "") for t, nm in p.team_names.items()]
        if p.names and r["person"]:
            t = [d for d in p.people_table() if d["want"]]
            ok = sum(1 for d in t if d["have"] >= d["want"])
            rows.append((f"Personas con {r['person']} o más", f"{ok} de {len(t)}", ""))
            for d in [d for d in t if d["have"] < d["want"]][:4]:
                rows.append((d["name"], f"{d['have']}" + (" (no hay más buenas)" if d["avail"] <= d["have"] else ""), T.WARN))
        doubts = sum(1 for k in p.sel if p.by_key[k]["doubts"])
        if doubts:
            rows.append(("Dudosas, por ser ★ o elegidas por ti", fmt(doubts), T.WARN))
        for a, b, c in rows:
            x = QHBoxLayout()
            x.addWidget(label(a), 1)
            lb = label(b, wrap=False)
            lb.setStyleSheet(f"font-weight: 600; color: {c or T.TEXT_STRONG};")
            x.addWidget(lb)
            v.addLayout(x)
        v.addStretch(1)
        v.addWidget(notice("No se borra nada", f"Las otras {fmt(len(p.rows) - n)} siguen en la sesión, como estaban."))
        box = QVBoxLayout()
        box.setSpacing(12)
        w = self.body(left, box)
        if framed():
            box.addWidget(self._all_of(p.sel), 1)
            f, fv = None, v
        else:
            grid = QWidget()
            g = QGridLayout(grid)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(8)
            for i, k in enumerate(p.sel):
                if i >= 240:
                    g.addWidget(label(f"y {fmt(n - i)} más", "muted"), i // 6, i % 6)
                    break
                g.addWidget(Pic(self.thumb(k), QSize(136, 86), "", self.name(k)), i // 6, i % 6)
            g.setColumnStretch(6, 1)
            g.setRowStretch(99, 1)
            box.addWidget(scroll(grid), 1)
            f, fv = card()
        fv.addWidget(title("Y ahora"))
        x = QHBoxLayout()
        x.addWidget(label("Guardar como", wrap=False))
        self.e_name = QLineEdit(P.free_name(P.load(self.wd), f"Entrega de {n}"))
        self.e_name.setMaxLength(80)
        x.addWidget(self.e_name, 1)
        fv.addLayout(x)
        self.c_export = QCheckBox("Exportarlas a su propia carpeta" if framed() else "Exportar solo estas, a su propia carpeta")
        self.c_export.setChecked(True)
        fv.addWidget(self.c_export)
        self.c_folders = QCheckBox("Además, una carpeta por persona")
        self.named = self._named()
        self.c_folders.setVisible(bool(self.named))
        self.c_folders.setToolTip("Solo las personas a las que has puesto nombre")
        self.c_export.toggled.connect(self.c_folders.setEnabled)
        self.c_export.toggled.connect(lambda on: self.b_ok.setText("Aceptar y exportar" if on else "Aceptar"))
        fv.addWidget(self.c_folders)
        fv.addWidget(label("Puedes hacer otra selección aparte, por ejemplo 20 para el club, sin perder esta.", "muted"))
        if f is not None:
            box.addWidget(f)
        self.b_ok = button("Aceptar y exportar", self.accept, "primary")
        self.footer("Se deshace con Ctrl+Z, también después de aceptar.",
                    button("Seguir revisando", lambda: self.go("grid")), self.b_ok)
        return w

    def _named(self) -> dict:
        """{persona: nombre} de las que tienen nombre puesto o aceptado (las reconocidas con «?» no)."""
        pp = self.m.people_bar.people if self.pick.names else None
        return {p: n for p, n in pp.names.items() if p not in pp.auto and p in self.pick.names} if pp else {}

    def accept(self) -> None:
        export = self.c_export.isChecked()
        folders = self.c_folders.isChecked() and export
        try:
            it = P.accept(self.wd, self.pick, self.e_name.text())
        except OSError as e:
            return self.say(f"No se pudo guardar la entrega: {claro(e)}")
        self.done_item = it
        if folders:
            it["by_person"] = {n: [k for k in it["keys"] if p in self.pick.people.get(k, ())] for p, n in self.named.items()}
        self.export_note = ""
        if export:
            self.export(it)
        self.go("done")

    # ---- exportar solo esas
    def export(self, it: dict) -> bool:
        """Revela las que falten (las que ya tienen su JPG no se repiten) y copia las de la entrega a su carpeta."""
        m = self.m
        if m._working():
            self.export_note = "Hay otro trabajo en marcha. Exporta esta entrega cuando termine, en «Entregas guardadas»."
            return False
        photos = [self.photos[k] for k in it["keys"] if k in self.photos]
        self._exporting = True
        self.export_note = f"Exportando las {fmt(len(photos))}…"
        self.reveal(photos, m.settings(), self.out, f"Exportando «{it['name']}»", lambda w: self._exported(w, it, photos))
        return True

    def reveal(self, photos: list, st, out: str, head: str, then) -> None:
        """El revelado de siempre, solo de esas fotos y en `out`. `then(worker)` al acabar."""
        import review
        m = self.m
        m.save()
        w = __import__("events_layout")._app_module(m).Worker("people", photos, st, self.folder, out, None)
        w.overrides = review.pending_studio_paths(self.folder)
        w.people_folders = {}
        w.finished.connect(lambda w=w: then(w))
        m.run(w)
        if m.prog_panel is not None:
            m.prog_panel.setWindowTitle(head)
            m.prog_panel.head.setText(head)

    def export_now(self) -> None:
        """«Exportar ahora», desde la página final."""
        self.export(self.done_item)
        self._note(self.export_note)

    def _exported(self, w, it: dict, photos: list) -> None:
        self._exporting = False
        if w.cancel:
            return self._note("Exportación cancelada. La entrega está guardada: puedes exportarla más tarde.")
        size, files, miss = E.delivery_size(w.st.sizes), [], 0
        base = P.delivery_folder(w.out, it)
        rel = {}
        for ph in photos:
            got = []
            for bw in (False, True):
                src = E.delivery_path(w.out, ph.name, size, bw, w.st.sizes)
                if os.path.exists(src):
                    got.append((src, os.path.join("Blanco y negro", ph.name + ".jpg") if bw else ph.name + ".jpg"))
            miss += not got
            rel[os.path.basename(ph.path)] = got
            files += [(s, os.path.join(base, d)) for s, d in got]
        from people import folder_name
        for nm, ks in (it.get("by_person") or {}).items():
            files += [(s, os.path.join(base, "Por persona", folder_name(nm), d)) for k in ks for s, d in rel.get(k, ())]
        if not files:
            return self._note("No se ha podido exportar ninguna. Mira el aviso de cada foto en EVENTS.")
        try:
            if any(x["id"] == it["id"] for x in P.load(os.path.join(w.out, ".phootflow"))["deliveries"]):
                P.set_folder(os.path.join(w.out, ".phootflow"), it["id"], it["folder"])
        except OSError:
            pass
        self._exporting = True                       # aún falta copiarlas a su carpeta
        th = self._copy = CopyThread(files)
        self.m._threads.add(th)
        th.finished.connect(lambda: self.m._threads.discard(th))
        th.progress.connect(lambda a, b: self._note(f"Copiando a su carpeta: {a} de {b}", a / max(1, b)))
        th.ended.connect(lambda n, bad: self._copied(it, base, len(photos) - miss, miss, bad))
        th.start()

    def _copied(self, it: dict, base: str, n: int, miss: int, bad: list) -> None:
        it["path"], self._exporting = base, False
        t = f"{fmt(n)} fotos en «{P.DELIVERIES_DIR}\\{it['folder']}»."
        if miss:
            t += f" {miss} no se han podido revelar."
        if bad:
            t += f" {len(bad)} no se han podido copiar: {', '.join(bad[:3])}."
        self._note(t, 1.0, warn=bool(miss or bad))

    def _note(self, text: str, f: float | None = None, warn: bool = False) -> None:
        self.export_note = text
        if self.pick is None or self.page != "done":
            self.m.status.setText(text)
            return
        self.done_note.setText(text)
        self.done_note.setStyleSheet(f"color: {T.WARN if warn else T.TEXT};")
        self.done_bar.setVisible(f is not None and f < 1)
        self.done_bar.setValue(int(100 * (f or 0)))
        self._done_buttons()

    def _done_buttons(self) -> None:
        there = bool(self.done_item and os.path.isdir(self.done_item.get("path") or ""))
        self.b_folder.setVisible(there)
        again = there and not self._exporting and self._stale() > 0
        self.b_export.setText("Poner al día" if again else "Exportar ahora")
        self.b_export.setToolTip("Has cambiado alguna de estas fotos después de exportarlas: rehace solo esas" if again else
                                 "Revela las que falten y las deja en su carpeta")
        self.b_export.setVisible((again or not there) and not self._exporting)

    def _stale(self) -> int:
        """Cuántas de la entrega han cambiado (o les falta su JPG) desde que se copiaron a su carpeta."""
        import export_state as ES
        it, st = self.done_item, self.m.settings()
        photos = [self.photos[k] for k in it["keys"] if k in self.photos]
        redo, size, n = {id(p) for p in ES.plan(photos, st, self.out).all}, E.delivery_size(st.sizes), 0
        for ph in photos:
            try:
                n += id(ph) in redo or os.stat(E.delivery_path(self.out, ph.name, size, False, st.sizes)).st_mtime_ns != \
                    os.stat(os.path.join(it["path"], ph.name + ".jpg")).st_mtime_ns
            except OSError:
                n += 1
        return n

    def _page_done(self) -> QWidget:
        it = self.done_item
        n = len(it["keys"])
        self.heading(f"«{it['name']}» guardada", f"{fmt(n)} fotos. Las marcas de la sesión no han cambiado.")
        c = framed()
        self.done_note = label(self.export_note or "No has pedido exportarlas ahora: las tienes en «Entregas guardadas».")
        if c:
            f, fv = self.side(f"«{it['name']}» guardada")
            r = QVBoxLayout()
            fv.addWidget(self.done_note)
        else:
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(12)
            f, fv = card(14, 8)
            r = QHBoxLayout()
            r.addWidget(self.done_note, 1)
        r.setSpacing(8)
        self.b_export = button("Exportar ahora", self.export_now, tip="Revela las que falten y las deja en su carpeta")
        self.b_folder = button("Abrir la carpeta", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(it["path"])))
        for b in (self.b_export, self.b_folder, button("Otra selección aparte", self.another)):
            r.addWidget(b)
        self._done_buttons()
        fv.addLayout(r)
        self.done_bar = self._progress()
        fv.addWidget(self.done_bar)
        self.done_bar.hide()
        if not c:
            v.addWidget(f)
        self.done_list = lw = self._all_of(it["keys"])
        if c:
            w = self.body(f, lw)
        else:
            v.addWidget(lw, 1)
        self.footer("Ctrl+Z quita la entrega de la lista y vuelve a la selección. Lo exportado se queda en su carpeta.",
                    button("Deshacer", self.undo), button("Volver a EVENTS", self.close_view, "primary"))
        return w

    def _all_of(self, keys) -> QListWidget:
        """Las de la entrega, enteras, en una lista que se desplaza (pueden ser cientos)."""
        lw = QListWidget()
        lw.setViewMode(QListView.IconMode)
        lw.setResizeMode(QListView.Adjust)
        lw.setMovement(QListView.Static)
        lw.setUniformItemSizes(True)
        lw.setSelectionMode(QListView.NoSelection)
        lw.setFocusPolicy(Qt.NoFocus)
        lw.setFrameShape(QFrame.NoFrame)
        lw.setVerticalScrollMode(QListView.ScrollPerPixel)
        lw.setItemDelegate(MiniDelegate(self))
        for k in keys:
            x = QListWidgetItem()
            x.setData(Qt.UserRole, k)
            x.setToolTip(self.photos[k].name if k in self.photos else k)
            lw.addItem(x)
        return lw

    def _progress(self) -> QProgressBar:
        b = QProgressBar()
        b.setTextVisible(False)
        b.setFixedHeight(6)
        if framed():
            b.setStyleSheet(f"QProgressBar {{ background: {T.EDGE_HOVER}; border: 0; border-radius: 3px; }} "
                            f"QProgressBar::chunk {{ background: {pick_color(T.ACCENT)}; border-radius: 3px; }}")
        return b

    def undo(self) -> None:
        if self.page == "done" and self.done_item is not None:
            if self._copy is not None:
                self._copy.stop = True
            P.remove_delivery(self.wd, self.done_item["id"])
            self.done_item = None
            return self.go("accept")
        super().undo()

    def back(self) -> None:
        if self.page == "done":
            return self.close_view()
        if self.page == "missing":
            return self.go("ask")
        super().back()

    def another(self) -> None:
        """Otra entrega de la misma sesión, desde cero; la aceptada se queda como está."""
        P.save_draft(self.wd, None)
        self.start()

    # ---- entregas guardadas
    def _page_ask(self) -> QWidget:
        w = super()._page_ask()
        ds = P.load(self.wd)["deliveries"]
        if ds:
            b = button(f"Entregas guardadas ({len(ds)})", lambda: self._saved_menu(b))
            self.foot.insertWidget(0, b)
        return w

    def _saved_menu(self, b) -> None:
        mn = QMenu(self)
        for it in reversed(P.load(self.wd)["deliveries"]):
            s = mn.addMenu(f"{it['name']} · {fmt(len(it['keys']))}")
            s.addAction("Exportarla", lambda it=it: self.export_saved(it))
            p = os.path.join(self.out, P.DELIVERIES_DIR, it.get("folder") or "?")
            if os.path.isdir(p):
                s.addAction("Abrir su carpeta", lambda p=p: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            s.addAction("Partir de esta selección", lambda it=it: self.from_saved(it))
            s.addAction("Quitarla de la lista", lambda it=it: self._forget(it))
        mn.exec(b.mapToGlobal(b.rect().topLeft()))

    def export_saved(self, it: dict) -> None:
        self.done_item, self.export_note = it, ""
        self.export(it)
        self.go("done")

    def from_saved(self, it: dict) -> None:
        d = self.pick.to_json()
        d.update(sel=list(it["keys"]), request=it.get("request") or d["request"], hand={})
        if self.pick.from_json(d):
            self.go("grid")

    def _forget(self, it: dict) -> None:
        if self._confirm("Quitar de la lista", f"«{it['name']}» sale de la lista. Las fotos y lo exportado se quedan "
                                               "donde están.", "Quitarla"):
            P.remove_delivery(self.wd, it["id"])
            self.go("ask")


class BigPic(QLabel):
    """La foto entera, tan grande como quepa."""

    def __init__(self, pm: QPixmap | None, border: str):
        super().__init__()
        self.pm = pm
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(200, 140)
        self.setStyleSheet(f"background: {T.BG}; border-radius: 10px;" + (f" border: 2px solid {border};" if border else ""))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.pm is not None:
            self.setPixmap(self.pm.scaled(self.width() - 8, self.height() - 8, Qt.KeepAspectRatio, Qt.SmoothTransformation))


def _mark(text: str, color: str, sign: str) -> QLabel:
    lb = QLabel()
    lb.setWordWrap(True)
    from html import escape
    lb.setText(f"<span style='color:{color}'>{sign}</span>&nbsp; {escape(text)}")
    return lb


def _iou(a, b) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0

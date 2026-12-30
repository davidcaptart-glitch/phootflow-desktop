"""Joyería › Entregar (Qt, lámina D-366): el archivo para imprimir en cera, la ficha del taller y la del cliente, vistas antes de guardarlas.

Lo que se guarda lo escriben `make` y `sheet`, y queda apuntado con su huella. En la del cliente no van costes ni avisos ni el nombre del taller.
"""
from __future__ import annotations

import hashlib
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK

from . import gems as G
from . import checks as C
from . import photos as P
from . import ui_kit as U
from . import versions as V
from .pages import Side, column

KINDS = {"print": ("Archivo para imprimir", "La pieza en cera"), "shop": ("Ficha del taller", "Medidas y avisos"), "client": ("Ficha del cliente", "Sin costes ni avisos")}


class DeliverPage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, self.kind, self.seen, self.pages, self.why = view, "shop", "", [], ""
        self.printed: QLabel | None = None                     # el dibujo de la pieza para imprimir
        self.whose = ()                                        # de qué joya y qué hoja es lo que se ve
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 0, 0)
        lay.setSpacing(0)
        left = QFrame()
        left.setObjectName("jwKinds")
        left.setFixedWidth(210)
        left.setStyleSheet(
            f"QFrame#jwKinds {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px; }}"
            f"QPushButton#jwKind {{ text-align: left; padding: 11px 12px; border-radius: 10px; border: 1px solid {T.LINE}; background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; font-weight: 600; }}"
            f"QPushButton#jwKind:hover, QPushButton#jwKind:focus {{ border-color: {T.EDGE_HOVER}; }}"
            f"QPushButton#jwKind:checked {{ border: 2px solid {view.color}; }}")
        v = QVBoxLayout(left)
        v.setContentsMargins(12, 14, 12, 12)
        v.setSpacing(8)
        v.addWidget(U.title("Qué se entrega"))
        self.by = {}
        for k, (t, sub) in KINDS.items():
            b = self.by[k] = QPushButton(t + "\n" + sub)
            b.setObjectName("jwKind")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setAccessibleName(f"{t}. {sub}")
            b.clicked.connect(lambda _=False, k=k: self.open_kind(k))
            v.addWidget(b)
        lay.addWidget(left, 0, Qt.AlignTop)
        self.view_area = QScrollArea()
        self.view_area.setWidgetResizable(True)
        self.view_area.setFrameShape(QFrame.NoFrame)
        self.hold, self.sheets = column(margins=(18, 16, 18, 16), spacing=14)
        self.sheets.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.view_area.setWidget(self.hold)
        lay.addWidget(self.view_area, 1)
        self.side = Side()

    def open_kind(self, kind: str) -> None:
        self.kind = kind
        self.refresh()

    # ------------------------------------------------------------------ qué se puede
    def blocked(self) -> str:
        """Por qué no se puede entregar el archivo para imprimir; vacío si se puede."""
        v = self.v
        if v.busy():
            return "Calculando la pieza: unos segundos."
        if not v.solid_ok():
            return v.trouble or "La pieza no sale entera: mira «Revisar»."
        if any(i.level == C.STOP for i in v.issues()):
            return "Hay un aviso en rojo: así no sale. Míralo en «Revisar»."
        lost = V.missing(v.ring, v.shop)
        if lost:
            return "Falta de tu taller: " + "; ".join(t.split(" (")[0].lower() for t in lost) + "."
        return ""

    def photo(self) -> str:
        """La foto de la ficha: la elegida o la que haya de este anillo."""
        got = P.album(self.v.cfg, self.v.doc)
        return got.get(self.v.doc["photo"]) or got.get("whole") or next(iter(got.values()), "")

    # ------------------------------------------------------------------ pintar
    def refresh(self) -> None:
        self.by[self.kind].setChecked(True)
        if self.kind == "print":
            self._print()
        else:
            self._sheet()
        {"print": self._print_side, "shop": self._shop_side, "client": self._client_side}[self.kind]()
        self.v.next_step()

    def _tell(self, text: str) -> None:
        VK.clear_layout(self.sheets)
        self.printed = None
        self.sheets.addWidget(VK.note(text, "empty"))

    def print_picture(self) -> None:
        if self.kind == "print" and self.printed is not None and self.v.page() == "deliver" and not self.blocked():
            self.printed.setPixmap(self.v.picture("print", 420, 440) or QPixmap())

    def _print(self) -> None:
        VK.clear_layout(self.sheets)
        self.seen, self.printed = "", None
        why = self.blocked()
        if why:
            self._tell(why)
            return
        self.printed = pic = QLabel()
        self.print_picture()
        pic.setAlignment(Qt.AlignCenter)
        self.sheets.addWidget(pic)
        self.sheets.addWidget(U.title("Lo que ya lleva hecho"))
        for t in V.applied(self.v.ring, self.v.shop):
            self.sheets.addWidget(VK.note("✓  " + t))

    def _key(self) -> str:
        d, ph = {k: v for k, v in self.v.doc.items() if k != "modified"}, self.photo()
        st = self.v.result().get("state")
        return hashlib.sha1(json.dumps([self.kind, d, self.v.shop, ph, os.path.getmtime(ph) if ph else 0, bool(st)], sort_keys=True, default=str).encode()).hexdigest()

    def _sheet(self) -> None:
        v = self.v
        st = v.result().get("state")
        if not st or not st[0]:
            self.seen = ""
            self._tell("Calculando la pieza: unos segundos." if v.busy() else v.trouble or "La pieza no sale entera: mira «Revisar».")
            return
        if not self.photo() and v.stage.r.ok and not v.photo.busy():
            self._auto_photo()
        key = self._key()
        if key == self.seen:
            return
        self.seen = key
        job, kind, ph, price = v.job(), self.kind, self.photo(), v.doc["price"]

        def run(_stop):
            from . import sheet as SE
            im = QImage(ph) if ph else None
            return SE.workshop(None, job, im) if kind == "shop" else SE.client(None, job, im, price)

        def bad(e):
            self._tell(v.says(e))
        now = (v.doc["id"], self.kind)
        if not self.sheets.count() or self.whose != now:       # nunca la hoja de otra joya mientras sale esta
            self.whose = now
            self._tell("Preparando la ficha…")
        v.work.go("sheet", run, lambda pages: self._pages(key, pages), "Preparando la ficha", bad)

    def _pages(self, key: str, pages: list) -> None:
        if key != self.seen or self.kind == "print":
            return
        self.pages = pages
        VK.clear_layout(self.sheets)
        wide = min(620, max(300, self.view_area.viewport().width() - 48))
        k = self.devicePixelRatioF()
        for i, im in enumerate(pages):
            pm = QPixmap.fromImage(im.scaledToWidth(round(wide * k), Qt.SmoothTransformation))
            pm.setDevicePixelRatio(k)
            lab = QLabel()
            lab.setPixmap(pm)
            lab.setAccessibleName(f"{KINDS[self.kind][0]}: página {i + 1} de {len(pages)}")
            self.sheets.addWidget(lab)

    def _auto_photo(self) -> None:
        """Si aún no hay foto de este anillo, se hace una."""
        v = self.v
        tmp = os.path.join(P.folder(v.cfg, v.doc["id"]), "_paso")
        t = P.task(v.ring, "whole", tmp, side=1200)

        v.shoot([t], lambda _i, path: os.remove(path), None, lambda _g: v.refresh(), lambda _e: None)

    # ------------------------------------------------------------------ la derecha
    def _three(self) -> QWidget:
        b = U.act("Guardar los tres juntos", self.save_all, tip="El archivo para imprimir y las dos fichas, en una carpeta")
        b.setEnabled(self.v.solid_ok())
        return b

    def next(self) -> tuple:
        """La acción principal, fija abajo a la derecha; nada si aún no se puede."""
        if self.kind == "print":
            return ("Guardar en 3MF", lambda: self.save("print", ".3mf")) if not self.blocked() else ("", None)
        return ("Guardar el PDF", lambda: self.save(self.kind, ".pdf")) if self.v.solid_ok() else ("", None)

    def _log(self) -> list[QWidget]:
        rows = [x for x in self.v.doc["log"] if x.get("kind") == self.kind][-3:]
        out = [U.title("Qué archivo se mandó"), VK.note("Al guardarlo se apunta el día y una huella del archivo, para saber siempre cuál se fundió.")]
        return out + [VK.note(f"{x['file']} · {x['sha256'][:8]}", "faint") for x in reversed(rows)]

    def _print_side(self) -> None:
        v, why = self.v, self.blocked()
        out = [U.strong("Archivo para imprimir", 17)]
        if why:
            out.append(U.Notice("bad" if not v.busy() else "info", "Aún no se puede", why, [] if v.busy() else [("Mi taller", v.open_shop)] if "taller" in why else [("Ver en Revisar", lambda: v.frame.go("check"))]))
        else:
            z = V.sizes(v.ring, v.shop)
            out += [U.line("Por dentro", f"{U.num(z['print'], 2)} mm"), U.line("Agrandada", f"{U.short(100 * (V.scale(v.ring, v.shop) - 1), 1)} %"),
                    U.Notice("warn", "No lo vuelvas a agrandar", "Ya lleva lo que encoge el metal. Lo que encoja la resina es de tu impresora."),
                    VK.note("Va sin soportes ni colocar: eso se hace en Impresión 3D o en el programa de tu impresora.")]
        out += self._log()
        s = U.act("Guardar en STL", lambda: self.save("print", ".stl"))
        s.setEnabled(not why)
        self.side.fill(*out, s, self._three())

    def _shop_side(self) -> None:
        v = self.v
        out = [U.strong("Ficha del taller", 17), U.title("Lleva")]
        out += [VK.note("✓  " + t) for t in ("Medidas y dibujo con cotas", "Metal y peso de cada versión", *(("Las piedras y cómo se engastan" if G.total(v.ring) > 1 else "La piedra y cómo se engasta",) if G.total(v.ring) else ()), "Lo que ya se ha agrandado",
                                              "Los avisos que dejaste pasar")]
        rows = v.issues()
        a, b = sum(i.level != C.MISSING for i in rows), sum(i.level == C.MISSING for i in rows)
        if a or b:
            parts = ([f"{a} aviso{'s' if a > 1 else ''}"] if a else []) + ([f"{b} dato{'s' if b > 1 else ''} sin comprobar"] if b else [])
            out.append(U.Notice("warn", f"Va{'n' if a + b > 1 else ''} {' y '.join(parts)}", "El taller los verá y podrá decir que no."))
        out += [*self._log(), self._three()]
        self.side.fill(*out)

    def _client_side(self) -> None:
        v = self.v
        out = [U.strong("Ficha del cliente", 17), U.title("Para quién")]
        who, price = QLineEdit(v.doc["client"]), QLineEdit(v.doc["price"])
        for e, k, t, hint in ((who, "client", "Nombre del cliente", "Nombre"), (price, "price", "Precio", "Sin precio")):
            e.setAccessibleName(t)
            e.setPlaceholderText(hint)
            e.editingFinished.connect(lambda e=e, k=k, t=t: self._write(k, e.text(), t))
        self.who, self.price = who, price
        out += [who, U.title("Precio"), price, VK.note("Lo escribes tú. Si lo dejas vacío, la ficha no habla de precio."), U.title("Foto")]
        got = P.album(v.cfg, v.doc)
        if got:
            U.art.cache_clear()
            pics = U.Picks(v.color, [(k, P.KINDS[k], p) for k, p in got.items()], max(2, len(got)), height=92)
            pics.set(next(k for k, p in got.items() if p == self.photo()))
            pics.picked.connect(self._pick)
            out.append(pics)
        else:
            out.append(VK.note("Haciendo la foto…" if v.photo.busy() else "Se hace sola en cuanto la pieza esté calculada."))
        out.append(U.act("Hacer otra foto ›", lambda: v.frame.go("photos")))
        out.append(U.Notice("ok", "Lo de dentro se queda dentro", "Ni costes, ni avisos, ni el nombre del taller."))
        send = U.act("Enviar para que lo apruebe…", self.send, tip="Sube la imagen de la ficha a tu Drive, con marca, y crea un enlace donde puede comentar")
        send.setEnabled(v.solid_ok())
        self.side.fill(*out, send, self._three())

    def _write(self, key: str, text: str, label: str) -> None:
        t = text.strip()[:120]
        if key == "price" and t and t.replace(".", "").replace(",", "").replace(" ", "").isdigit():
            t += " €"
        if t != self.v.doc[key]:
            self.v.doc[key] = t
            self.v.commit(label)

    def _pick(self, k: str) -> None:
        self.v.doc["photo"] = k
        self.v.commit("Foto de la ficha")

    # ------------------------------------------------------------------ guardar
    def _name(self, kind: str) -> str:
        return "".join(c for c in f"{self.v.doc['name']} - {KINDS[kind][0].lower()}" if c not in '<>:"/\\|?*').strip()

    def save(self, kind: str, ext: str) -> None:
        if self._denied(kind):
            return
        path = self.v.save_path(self._name(kind) + ext, ext)
        if path:
            self._write_files([(kind, path)])

    def _denied(self, kind: str) -> bool:
        """La versión gratuita no saca archivos de taller (D-274); lo dice."""
        import free_export as FE
        import free_export_ui as FEU
        return FEU.deny(self, "jewelry", FE.VECTOR if kind == "client" else FE.PRINT, KINDS[kind][0])

    def save_all(self) -> None:
        if self._denied("print"):
            return
        d = self.v.ask_folder("¿Dónde guardo los tres?")
        if not d:
            return
        rows = [(k, os.path.join(d, self._name(k) + e)) for k, e in (("print", ".3mf"), ("shop", ".pdf"), ("client", ".pdf"))]
        why = self.blocked()
        if why:
            rows = rows[1:]
        self._write_files(rows, "Falta el archivo para imprimir. " + why if why else "")

    def _write_files(self, rows: list, but: str = "") -> None:
        v, ph, price = self.v, self.photo(), self.v.doc["price"]
        job, pid = v.job(), v.doc["id"]

        def run(_stop):
            import export_visible  # noqa: F401 — la primera vez tarda: mejor aquí que en la ventana

            from . import sheet as SE
            im, out = QImage(ph) if ph else None, []
            for k, path in rows:
                try:
                    out.append((k, job.write_print(path)["path"] if k == "print" else SE.workshop(path, job, im) if k == "shop" else SE.client(path, job, im, price)))
                except Exception as e:                         # noqa: BLE001 - los que ya están, están: se apuntan y se dice cuál falta
                    if not out:
                        raise
                    return out, f"Falta «{KINDS[k][0].lower()}». " + v.says(e)
            return out, ""

        def end(made):
            got, fail = made
            if fail:
                v._warn("No se ha guardado todo. " + fail)
            if v.doc is None or v.doc["id"] != pid:
                return
            from . import project as PJ
            for k, p in got:
                PJ.note(v.doc, k, p)
            v.commit("Entregar")
            v.given([p for _k, p in got], but or ("Guardado: " + os.path.basename(got[0][1]) if len(got) == 1 else f"Guardados los {len(got)} en «{os.path.basename(os.path.dirname(got[0][1]))}»"))
        v.work.go("write", run, end, "Guardando", lambda e: v._warn("No se ha guardado. " + v.says(e)))

    def client_images(self, folder: str) -> list[str]:
        """Las páginas de la ficha del cliente en imágenes, para compartirlas."""
        from . import sheet as SE
        ph, out = self.photo(), []
        for i, im in enumerate(SE.client(None, self.v.job(), QImage(ph) if ph else None, self.v.doc["price"])):
            p = os.path.join(folder, f"ficha-{i + 1}.png")
            im.save(p)
            out.append(p)
        return out

    def send(self) -> None:
        import module_share_ui as MSU
        MSU.share(self.v, "jewelry", self.v.cfg, self.v)



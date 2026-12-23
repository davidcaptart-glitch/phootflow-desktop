"""Pestaña «Founders» del panel de licencias (D-272; solo para David, no va en el paquete de la app).

Invitar por correo eligiendo familias, espacios o todo, con fin o sin fin y una nota; reenviar, cambiar, retirar y ver
el historial. La lógica está en admin_licencias_founder.py; aquí solo hay formularios, con las piezas de
admin_licencias_comercial_gui (mismo estilo que Catálogo y Planes).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

import admin_licencias_comercial_gui as ACG
import admin_licencias_founder as AF
import derechos as D
import theme as T

ESTADO_TXT = {"pendiente": "invitado", "aceptada": "founder", "retirada": "retirado"}
ESTADO_COLOR = {"pendiente": T.WARN, "aceptada": T.OK, "retirada": T.FAINT}


def dia(s) -> str:
    """Fechas en UTC, como el correo (el fin de un founder es el final de ese día en UTC)."""
    if not s:
        return "—"
    import datetime as dt
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(dt.timezone.utc).strftime("%d/%m/%Y")


def estado(f: dict) -> str:
    if f.get("vencida"):
        return "invitación caducada"
    return ESTADO_TXT.get(f.get("estado"), f.get("estado", ""))


class Opciones(QWidget):
    """«Todo PhootFlow» o casillas con las familias y los espacios del catálogo."""

    def __init__(self, cat: dict | None, marcadas=()):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.todo = QCheckBox("Todo PhootFlow (lo que haya en el catálogo)")
        v.addWidget(self.todo)
        self.casillas: dict[str, QCheckBox] = {}
        prods = sorted((cat or {}).get("productos", {}).values(), key=lambda p: (p.get("categoria") != D.PRINCIPAL,
                                                                                p.get("orden", 0)))
        for titulo, cats in (("Familias", (D.PRINCIPAL,)), ("Espacios", (D.WORKSPACE,))):
            ps = [p for p in prods if p.get("categoria") in cats and p.get("activo", True)]
            if not ps:
                continue
            lab = QLabel(titulo)
            lab.setObjectName("muted")
            v.addWidget(lab)
            g = QGridLayout()
            g.setHorizontalSpacing(14)
            for i, p in enumerate(ps):
                c = QCheckBox(p.get("nombre") or p["codigo"])
                c.setToolTip(p["codigo"])
                self.casillas[p["codigo"]] = c
                g.addWidget(c, i // 2, i % 2)
            v.addLayout(g)
        self.todo.toggled.connect(self._todo)
        marcadas = list(marcadas)
        self.todo.setChecked(AF.TODO in marcadas)
        for k in marcadas:
            if k in self.casillas:
                self.casillas[k].setChecked(True)

    def _todo(self, on):
        for c in self.casillas.values():
            c.setEnabled(not on)

    def value(self) -> list[str]:
        if self.todo.isChecked():
            return [AF.TODO]
        return [k for k, c in self.casillas.items() if c.isChecked()]


class InvitarDialog(ACG.Dialogo):
    def __init__(self, parent, cat, f: dict | None = None):
        super().__init__(parent, "Cambiar founder" if f else "Invitar founder",
                         "Guardar" if f else "Crear invitación")
        self.setMinimumWidth(640)
        self.correo = QLineEdit(f["correo"] if f else "")
        self.correo.setPlaceholderText("correo de su cuenta PhootFlow")
        self.correo.setEnabled(f is None)
        self.opciones = Opciones(cat, f.get("opciones", []) if f else [])
        self.hasta = ACG.FechaFin(f.get("hasta") if f else None, "Indefinido", meses=12)
        self.nota_e = QLineEdit(f.get("nota", "") if f else "")
        self.nota_e.setPlaceholderText("solo para ti: quién es, por qué…")
        for lab, w in (("Correo", self.correo), ("Qué le das", self.opciones), ("Hasta", self.hasta),
                       ("Nota", self.nota_e)):
            self.form.addRow(lab, w)
        self.nota("Gratis, sin precio, tarjeta ni Stripe. La invitación vale 14 días, es de un solo uso y solo la "
                  "acepta una cuenta con ese correo verificado." if not f else
                  "Si ya la aceptó, el cambio vale desde ahora (lo de antes queda en el historial).")
        self.botones()

    def datos(self) -> dict:
        return {"correo": self.correo.text().strip(), "opciones": self.opciones.value(), "hasta": self.hasta.value(),
                "nota": self.nota_e.text().strip()}


class MensajeDialog(QDialog):
    """El correo para mandarlo a mano (aún no hay proveedor de correo): el enlace no se vuelve a ver."""

    def __init__(self, parent, m: dict):
        super().__init__(parent)
        self.setWindowTitle("Invitación founder")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        h = QLabel("Manda este correo")
        h.setObjectName("h1")
        v.addWidget(h)
        aviso = QLabel(f"Para {m['para']} · «{m['asunto']}». Aún no hay correo automático: cópialo y envíalo tú. "
                       "El enlace solo se ve ahora; si lo pierdes, «Reenviar» crea otro y anula este.")
        aviso.setObjectName("muted")
        aviso.setWordWrap(True)
        v.addWidget(aviso)
        t = QPlainTextEdit(m["texto"])
        t.setReadOnly(True)
        t.setMinimumHeight(220)
        v.addWidget(t)
        h2 = QHBoxLayout()
        h2.addStretch(1)
        c = QPushButton("Copiar el correo")
        c.setObjectName("primary")
        c.clicked.connect(lambda: QGuiApplication.clipboard().setText(m["texto"]))
        h2.addWidget(c)
        b = QPushButton("Cerrar")
        b.setObjectName("ghost")
        b.clicked.connect(self.accept)
        h2.addWidget(b)
        v.addLayout(h2)


class FoundersTab(QWidget):
    COLS = ["Correo", "Estado", "Qué tiene", "Hasta", "Invitado", "Nota"]

    def __init__(self, window, call, founders=None):
        super().__init__()
        self.win = window
        self.call = call
        self._f = founders
        self.cat = None
        self.rows: list[dict] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(10)
        top = QHBoxLayout()
        h = QLabel("Founders")
        h.setObjectName("h1")
        top.addWidget(h)
        self.resumen = QLabel("")
        self.resumen.setObjectName("muted")
        top.addWidget(self.resumen)
        top.addStretch(1)
        ACG.boton("＋  Invitar founder…", self.invitar, top, "primary")
        v.addLayout(top)
        self.vacio = QLabel("Aún no hay founders. Invita a alguien por su correo: lo usará gratis con lo que marques.")
        self.vacio.setObjectName("muted")
        v.addWidget(self.vacio)
        self.t = ACG.tabla(self.COLS)
        self.t.itemSelectionChanged.connect(self._sel)
        self.t.doubleClicked.connect(lambda *_: self.cambiar())
        v.addWidget(self.t, 1)
        self.detalle = QLabel("Selecciona un founder.")
        self.detalle.setObjectName("muted")
        self.detalle.setWordWrap(True)
        v.addWidget(self.detalle)
        a = QHBoxLayout()
        self.b_cambiar = ACG.boton("Cambiar…", self.cambiar, a)
        self.b_reenviar = ACG.boton("Reenviar invitación", self.reenviar, a)
        self.b_hist = ACG.boton("Historial", self.historial, a)
        a.addStretch(1)
        self.b_retirar = ACG.boton("Retirar", self.retirar, a)
        v.addLayout(a)
        self._sel()

    @property
    def founders(self) -> AF.Founders:
        if self._f is None:
            self._f = AF.Founders.de_admin(self.win.adm)
        return self._f

    def set_catalogo(self, cat):
        self.cat = cat
        self.reload()

    def disponible(self) -> bool:
        return self.call(self.founders.disponible) or False

    def reload(self):
        rows = self.call(self.founders.lista)
        if rows is None:
            return
        self.rows = rows
        filas, col = [], {}
        for i, f in enumerate(rows):
            filas.append((f["id"], [f["correo"], estado(f), ", ".join(f.get("nombres") or f.get("opciones") or []),
                                    dia(f["hasta"]) if f.get("hasta") else "indefinido",
                                    dia(f.get("creada")), f.get("nota") or ""]))
            col[(i, 1)] = T.WARN if f.get("vencida") else ESTADO_COLOR.get(f.get("estado"), T.TEXT)
        ACG.rellenar(self.t, filas, col)
        n = {k: sum(1 for f in rows if f.get("estado") == k) for k in ESTADO_TXT}
        self.resumen.setText(f"{n['aceptada']} founders · {n['pendiente']} invitaciones sin aceptar")
        self.vacio.setVisible(not rows)
        self._sel()

    def actual(self) -> dict | None:
        rid = ACG.elegida(self.t)
        return next((f for f in self.rows if f["id"] == rid), None)

    def _sel(self):
        f = self.actual()
        for b in (self.b_cambiar, self.b_hist, self.b_retirar):
            b.setEnabled(bool(f) and (b is self.b_hist or f.get("estado") != "retirada"))
        self.b_reenviar.setEnabled(bool(f) and f.get("estado") == "pendiente")
        if not f:
            self.detalle.setText("Selecciona un founder.")
            return
        partes = [f"{f['correo']} · {estado(f)}"]
        if f.get("estado") == "pendiente":
            partes.append(f"invitación enviada {f.get('envios', 1)} vez/veces, vale hasta el {dia(f.get('caduca'))}")
        if f.get("estado") == "aceptada":
            partes.append(f"aceptada el {dia(f.get('aceptada'))}")
        self.detalle.setText(" · ".join(partes))

    def _mensaje(self, m):
        MensajeDialog(self, m).exec()

    def invitar(self):
        d = InvitarDialog(self, self.cat)
        if d.exec() != QDialog.Accepted:
            return
        x = d.datos()
        r = self.call(self.founders.invitar, x["correo"], x["opciones"], x["hasta"], x["nota"])
        if r:
            self.reload()
            self._mensaje(r[1])

    def cambiar(self):
        f = self.actual()
        if not f or f.get("estado") == "retirada":
            return
        d = InvitarDialog(self, self.cat, f)
        if d.exec() != QDialog.Accepted:
            return
        x = d.datos()
        if self.call(self.founders.cambiar, f["id"], x["opciones"], x["hasta"], x["hasta"] is None, x["nota"]):
            self.reload()

    def reenviar(self):
        f = self.actual()
        if not f:
            return
        r = self.call(self.founders.reenviar, f["id"])
        if r:
            self.reload()
            self._mensaje(r[1])

    def retirar(self):
        f = self.actual()
        if not f:
            return
        txt = ("Deja de tener lo concedido desde ahora. Su cuenta y sus archivos no se tocan."
               if f.get("estado") == "aceptada" else "La invitación deja de valer.")
        if QMessageBox.question(self, "Retirar founder", f"¿Retirar a {f['correo']}?\n\n{txt}") != QMessageBox.Yes:
            return
        if self.call(self.founders.retirar, f["id"]):
            self.reload()

    def historial(self):
        f = self.actual()
        if not f:
            return
        r = self.call(self.founders.ver, f["id"])
        if r:
            ACG.HistorialDialog(self, r.get("historial") or [], "Historial · " + f["correo"]).exec()

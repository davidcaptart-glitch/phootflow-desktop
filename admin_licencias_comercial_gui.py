"""Ventana de administración comercial (solo para David; no va en el paquete de la app).

Piezas que usa admin_licencias_gui.AdminWindow:
- `ContratacionPanel`: bajo la tabla de licencias, lo contratado por la licencia elegida, sus derechos efectivos
  y avisos (redundantes, sugerir COMPLETE, latentes) y las acciones: añadir, cambiar, retirar, pasar a COMPLETE,
  conceder un derecho e historial.
- `CatalogoTab`: productos principales y Specialized Workspaces, lo que incluye cada uno (versionado),
  compatibilidades y pasar a los clientes a la versión actual.
- `PlanesTab`: precios y modalidades (los pone David; Stripe price opcional).
Toda la lógica está en admin_licencias_comercial.py; aquí solo hay formularios.
"""
from __future__ import annotations

import datetime as dt
import json

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import admin_licencias_comercial as AC
import derechos as D
import theme as T

ESTADO_TXT = {"activa": "activa", "impagada": "impagada (en gracia)", "suspendida": "suspendida",
              "terminada": "terminada"}
ESTADO_COLOR = {"activa": T.OK, "impagada": T.WARN, "suspendida": T.WARN, "terminada": T.FAINT}
CAT_TXT = {D.PRINCIPAL: "Producto", D.WORKSPACE: "Workspace", D.SERVICIO: "Servicio"}


def dia(s) -> str:
    if not s:
        return "—"
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone().strftime("%d/%m/%Y")


def fin_de_dia(d: dt.date) -> str:
    return dt.datetime(d.year, d.month, d.day, 23, 59, tzinfo=dt.timezone.utc).isoformat()


def euros(cent: int, moneda: str = "EUR") -> str:
    return f"{cent / 100:,.2f} {moneda}".replace(",", "X").replace(".", ",").replace("X", ".")


def tabla(cols: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setShowGrid(False)
    hh = t.horizontalHeader()
    hh.setSectionResizeMode(QHeaderView.ResizeToContents)
    hh.setSectionResizeMode(len(cols) - 1, QHeaderView.Stretch)
    t.setStyleSheet(
        f"QTableWidget {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 6px; }}"
        f"QTableWidget::item {{ padding: 5px 9px; border-bottom: 1px solid {T.LINE}; }}"
        f"QTableWidget::item:selected {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}"
        f"QHeaderView::section {{ background: {T.CHROME}; color: {T.MUTED}; border: none;"
        f" border-bottom: 1px solid {T.LINE}; padding: 5px 9px; font-weight: 600; }}")
    return t


def rellenar(t: QTableWidget, filas: list[tuple], colores: dict | None = None):
    """filas: (clave, [textos]); colores: {(fila, col): color}."""
    t.setRowCount(len(filas))
    for i, (clave, vals) in enumerate(filas):
        for c, v in enumerate(vals):
            it = QTableWidgetItem(str(v))
            it.setData(Qt.UserRole, clave)
            if colores and (i, c) in colores:
                it.setForeground(QColor(colores[(i, c)]))
            t.setItem(i, c, it)


def elegida(t: QTableWidget):
    it = t.item(t.currentRow(), 0) if t.selectedItems() else None
    return it.data(Qt.UserRole) if it else None


def boton(text, fn, lay, kind="ghost") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.clicked.connect(fn)
    lay.addWidget(b)
    return b


class Dialogo(QDialog):
    def __init__(self, parent, titulo: str, aceptar: str = "Guardar"):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(480)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(22, 20, 22, 18)
        self.lay.setSpacing(10)
        h = QLabel(titulo)
        h.setObjectName("h1")
        self.lay.addWidget(h)
        self.form = QFormLayout()
        self.form.setSpacing(9)
        self.lay.addLayout(self.form)
        self._aceptar = aceptar

    def botones(self):
        bb = QDialogButtonBox()
        ok = bb.addButton(self._aceptar, QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole).setObjectName("ghost")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.lay.addWidget(bb)

    def nota(self, texto: str):
        lab = QLabel(texto)
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        self.lay.addWidget(lab)


class FechaFin(QWidget):
    """«Sin fin» o una fecha (fin de ese día, UTC)."""

    def __init__(self, actual=None, sin_fin_txt="Sin fin", meses=1):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.sin = QCheckBox(sin_fin_txt)
        self.fecha = QDateEdit()
        self.fecha.setCalendarPopup(True)
        self.fecha.setDisplayFormat("dd/MM/yyyy")
        if actual:
            d = dt.datetime.fromisoformat(str(actual).replace("Z", "+00:00")).astimezone().date()
            self.fecha.setDate(QDate(d.year, d.month, d.day))
        else:
            self.fecha.setDate(QDate.currentDate().addMonths(meses))
        self.sin.setChecked(not actual)
        self.sin.toggled.connect(lambda on: self.fecha.setEnabled(not on))
        self.fecha.setEnabled(not self.sin.isChecked())
        h.addWidget(self.sin)
        h.addWidget(self.fecha, 1)

    def value(self) -> str | None:
        return None if self.sin.isChecked() else fin_de_dia(self.fecha.date().toPython())


# ------------------------------------------------------------------ licencia: contrataciones
class AnadirDialog(Dialogo):
    def __init__(self, parent, cat: dict, planes: list[dict], efectivos: dict):
        super().__init__(parent, "Añadir producto o workspace", "Contratar")
        self.planes = planes
        self.prod = QComboBox()
        for p in sorted(cat["productos"].values(), key=lambda p: p.get("orden", 0)):
            if not p.get("activo", True):
                continue
            ya = p["codigo"] in efectivos.get("productos", {})
            txt = f"{p['nombre']} ({p['codigo']}) · {CAT_TXT.get(p['categoria'], p['categoria'])}"
            if not p.get("vendible"):
                txt += " · no vendible"
            if ya:
                txt += " · ya contratado"
            self.prod.addItem(txt, p["codigo"])
        self.plan = QComboBox()
        self.prod.currentIndexChanged.connect(self._planes)
        self.fin = FechaFin(sin_fin_txt="Sin fin (manual)")
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("opcional: por qué (venta, regalo, prueba…)")
        self.form.addRow("Producto", self.prod)
        self.form.addRow("Plan", self.plan)
        self.form.addRow("Hasta", self.fin)
        self.form.addRow("Motivo", self.motivo)
        self.nota("Se contrata con lo que incluye ahora el producto (su versión actual). Los cobros con Stripe "
                  "crearán estas contrataciones solos; esto es para altas manuales.")
        self.botones()
        self._planes()

    def _planes(self):
        self.plan.clear()
        self.plan.addItem("Sin plan (manual)", None)
        for p in self.planes:
            if p["producto"] == self.prod.currentData() and p.get("activo", True):
                self.plan.addItem(f"{p.get('nombre') or p['periodo']} · {euros(p['precio_cent'], p['moneda'])} "
                                  f"/ {p['periodo']}", p["id"])

    def datos(self) -> dict:
        return {"producto": self.prod.currentData(), "plan_id": self.plan.currentData(),
                "fin_periodo": self.fin.value(), "motivo": self.motivo.text().strip()}


class CambiarDialog(Dialogo):
    def __init__(self, parent, c: dict):
        super().__init__(parent, f"Contratación de {c['producto']}")
        self.estado = QComboBox()
        for k, txt in ESTADO_TXT.items():
            self.estado.addItem(txt, k)
        self.estado.setCurrentIndex(max(0, self.estado.findData(c["estado"])))
        self.fin = FechaFin(c.get("fin_periodo"), "Sin fin")
        self.gracia = FechaFin(c.get("gracia_hasta"), "Sin gracia", meses=0)
        if not c.get("gracia_hasta"):
            self.gracia.fecha.setDate(QDate.currentDate().addDays(7))
        self.al_final = QCheckBox("Cancelar al final del periodo (no se renueva)")
        self.al_final.setChecked(bool(c.get("cancelar_al_final")))
        self.form.addRow("Estado", self.estado)
        self.form.addRow("Fin del periodo", self.fin)
        self.form.addRow("Gracia hasta", self.gracia)
        self.form.addRow("", self.al_final)
        self.nota("Impagada: conserva el acceso hasta el fin de la gracia. Suspendida o terminada: sin acceso. "
                  "La app lo notará en la próxima comprobación (al abrirla o cada 6 h).")
        self.botones()

    def datos(self) -> dict:
        return {"estado": self.estado.currentData(), "fin_periodo": self.fin.value(),
                "gracia_hasta": self.gracia.value(), "cancelar_al_final": self.al_final.isChecked()}


class ConcederDialog(Dialogo):
    def __init__(self, parent, derechos: list[dict]):
        super().__init__(parent, "Conceder un derecho suelto", "Conceder")
        self.derecho = QComboBox()
        for d in derechos:
            if d.get("activo", True):
                self.derecho.addItem(f"{d['codigo']} — {d.get('descripcion', '')}", d["codigo"])
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("obligatorio: heredado de…, cortesía, prueba de 15 días…")
        self.hasta = FechaFin(sin_fin_txt="Sin fin")
        self.form.addRow("Derecho", self.derecho)
        self.form.addRow("Motivo", self.motivo)
        self.form.addRow("Hasta", self.hasta)
        self.nota("Para casos sueltos (derechos heredados de una contratación anterior, cortesías). Lo normal es "
                  "contratar un producto.")
        self.botones()

    def datos(self) -> dict:
        return {"derecho": self.derecho.currentData(), "motivo": self.motivo.text().strip(),
                "hasta": self.hasta.value()}


class HistorialDialog(QDialog):
    def __init__(self, parent, filas: list[dict], titulo: str):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.resize(820, 460)
        lay = QVBoxLayout(self)
        t = tabla(["Cuándo", "Quién", "Acción", "Detalle"])
        datos = []
        for h in filas:
            det = h.get("despues") or h.get("antes") or {}
            if isinstance(det, dict):
                det = {k: v for k, v in det.items() if k not in ("id", "licencia_id", "creada", "cambiada")}
            datos.append((h.get("id"), [dia(h.get("cuando")), h.get("quien", ""), h.get("accion", ""),
                                        json.dumps(det, ensure_ascii=False)[:300]]))
        rellenar(t, datos)
        lay.addWidget(t)
        b = QPushButton("Cerrar")
        b.setObjectName("ghost")
        b.clicked.connect(self.accept)
        lay.addWidget(b, 0, Qt.AlignRight)


class ContratacionPanel(QGroupBox):
    """Lo contratado por la licencia elegida. `call(fn, *a)` gestiona los errores (lo pone AdminWindow)."""

    COLS = ["Producto", "Estado", "Desde", "Hasta", "Versión", "Origen", "Motivo"]

    def __init__(self, window, call):
        super().__init__("Contratación")
        self.win = window
        self.call = call
        self.lic = None
        self.cat = None
        self.rows: list[dict] = []
        self.ks: list[dict] = []
        self.ef: dict = {}
        v = QVBoxLayout(self)
        v.setSpacing(8)
        self.efectivos = QLabel("")
        self.efectivos.setWordWrap(True)
        self.efectivos.setTextFormat(Qt.RichText)
        v.addWidget(self.efectivos)
        self.t = tabla(self.COLS)
        self.t.setMaximumHeight(170)
        self.t.itemSelectionChanged.connect(self._sel)
        self.t.doubleClicked.connect(lambda *_: self.cambiar())
        v.addWidget(self.t)
        h = QHBoxLayout()
        self.b_add = boton("＋ Añadir producto…", self.anadir, h, "primary")
        self.b_cambiar = boton("Cambiar estado / fechas…", self.cambiar, h)
        self.b_retirar = boton("Retirar", self.retirar, h)
        self.b_all = boton("Pasar a COMPLETE", self.complete, h)
        h.addStretch(1)
        self.b_conc = boton("Conceder derecho…", self.conceder, h)
        self.b_hist = boton("Historial…", self.historial, h)
        v.addLayout(h)
        self.set_licencia(None)

    def set_catalogo(self, cat: dict | None):
        self.cat = cat

    def set_licencia(self, lic: dict | None):
        self.lic = lic if lic and (lic.get("producto") or "escritorio") == "escritorio" else None
        self.setEnabled(self.lic is not None and self.cat is not None)
        if self.lic is None or self.cat is None:
            self.rows, self.ks, self.ef = [], [], {}
            self.t.setRowCount(0)
            self.efectivos.setText("Elige una licencia de PC." if self.cat is not None else
                                   "La administración comercial necesita la migración 003 en Supabase.")
            self._sel()
            return
        self.reload()

    def reload(self):
        com = self.win.com
        rows = self.call(com.contrataciones, self.lic)
        ks = self.call(com.concesiones, self.lic)
        if rows is None or ks is None:
            return
        self.rows, self.ks = rows, ks
        self.ef = com.efectivos(self.lic, self.cat, contrataciones=rows, concesiones=ks)
        vers = {c["id"]: c["version"] for c in self.cat["composiciones"].values()}
        filas, colores = [], {}
        for i, c in enumerate(rows):
            hasta = dia(c.get("fin_periodo")) if c.get("fin_periodo") else "sin fin"
            if c.get("cancelar_al_final"):
                hasta += " (no se renueva)"
            if c["estado"] == "impagada":
                hasta = f"gracia hasta {dia(c.get('gracia_hasta'))}"
            nombre = self.cat["productos"].get(c["producto"], {}).get("nombre", c["producto"])
            filas.append((c["id"], [nombre, ESTADO_TXT.get(c["estado"], c["estado"]), dia(c.get("inicio")), hasta,
                                    f"v{vers.get(c['composicion_id'], '?')}", c.get("origen", ""),
                                    c.get("motivo", "")]))
            colores[(i, 1)] = ESTADO_COLOR.get(c["estado"], T.TEXT)
        rellenar(self.t, filas, colores)
        partes = [f"<b>Derechos efectivos:</b> {AC.resumen_derechos(self.ef)}"]
        if self.ks:
            vivas = [k for k in self.ks if k["derecho"] in self.ef["fuentes"]
                     and k["id"] in self.ef["fuentes"][k["derecho"]]]
            if vivas:
                partes.append("Concesiones: " + ", ".join(f"{k['derecho']} ({k['motivo']})" for k in vivas))
        avisos = []
        for rid in self.ef["redundantes"]:
            p = next((c["producto"] for c in rows if c["id"] == rid), rid)
            avisos.append(f"{p} no aporta nada que no den los demás: se puede retirar.")
        if self.ef["latentes"]:
            avisos.append("Sin producto compatible, sin efecto: " + ", ".join(self.ef["latentes"]))
        if self.ef["sugerir_complete"]:
            avisos.append("Ya tiene todos los entornos: ofrécele PHOOTFLOW COMPLETE.")
        if avisos:
            partes.append(f"<span style='color:{T.WARN}'>" + "<br>".join(avisos) + "</span>")
        self.efectivos.setText("<br>".join(partes))
        self._sel()

    def actual(self) -> dict | None:
        rid = elegida(self.t)
        return next((c for c in self.rows if c["id"] == rid), None)

    def _sel(self):
        c = self.actual()
        for b in (self.b_cambiar, self.b_retirar):
            b.setEnabled(c is not None and c["estado"] != "terminada")
        self.b_all.setEnabled(self.lic is not None and "PF-ALL" not in self.ef.get("productos", {}))

    # --- acciones
    def anadir(self):
        planes = self.call(self.win.com.planes) or []
        d = AnadirDialog(self, self.cat, planes, self.ef)
        if d.exec() != QDialog.Accepted:
            return
        x = d.datos()
        try:
            r = self.call(self.win.com.contratar, self.lic, x["producto"], plan_id=x["plan_id"],
                          fin_periodo=x["fin_periodo"], motivo=x["motivo"], reraise=AC.ErrorComercial)
        except AC.ErrorComercial as e:
            q = QMessageBox.question(self, "Contratar", f"{e}\n\n¿Contratar igualmente? Quedará anotado.")
            if q != QMessageBox.Yes:
                return
            r = self.call(self.win.com.contratar, self.lic, x["producto"], plan_id=x["plan_id"],
                          fin_periodo=x["fin_periodo"], motivo=x["motivo"], forzar=True)
        if r:
            self.reload()
            if r[1]:
                QMessageBox.information(self, "Contratar", "\n".join(r[1]))

    def cambiar(self):
        c = self.actual()
        if not c or c["estado"] == "terminada":
            return
        d = CambiarDialog(self, c)
        if d.exec() == QDialog.Accepted and self.call(self.win.com.cambiar_contratacion, c, **d.datos()):
            self.reload()

    def retirar(self):
        c = self.actual()
        if not c:
            return
        if c.get("fin_periodo"):
            q = QMessageBox.question(self, "Retirar", f"¿Retirar {c['producto']} al final del periodo "
                                     f"({dia(c['fin_periodo'])})?\n\nSí: sigue hasta esa fecha y no se renueva."
                                     "\nNo: se termina ahora.", QMessageBox.Yes | QMessageBox.No |
                                     QMessageBox.Cancel)
            if q == QMessageBox.Cancel:
                return
            al_final = q == QMessageBox.Yes
        else:
            if QMessageBox.question(self, "Retirar", f"¿Terminar ahora {c['producto']}? No tiene fecha de fin."
                                    ) != QMessageBox.Yes:
                return
            al_final = False
        if self.call(self.win.com.retirar, c, al_final=al_final):
            self.reload()

    def complete(self):
        if QMessageBox.question(self, "Pasar a COMPLETE",
                                "¿Contratar PHOOTFLOW COMPLETE (sin fin, manual) y retirar lo que ya cubre?\n\n"
                                "Lo que tenga fecha de fin sigue hasta ella y no se renueva; lo que no, se "
                                "termina ahora. Los workspaces que COMPLETE no incluye se quedan."
                                ) != QMessageBox.Yes:
            return
        if self.call(self.win.com.pasar_a_complete, self.lic):
            self.reload()

    def conceder(self):
        ds = self.call(self.win.com.derechos)
        if ds is None:
            return
        d = ConcederDialog(self, ds)
        if d.exec() == QDialog.Accepted:
            x = d.datos()
            if self.call(self.win.com.conceder, self.lic, x["derecho"], x["motivo"], hasta=x["hasta"]):
                self.reload()

    def historial(self):
        filas = self.call(self.win.com.historial, self.lic)
        if filas is not None:
            HistorialDialog(self, filas, f"Historial de {self.lic.get('titular') or self.lic['clave']}").exec()


# ------------------------------------------------------------------ catálogo
class ProductoDialog(Dialogo):
    def __init__(self, parent, cat: dict, p: dict | None = None):
        super().__init__(parent, "Editar" if p else "Nuevo producto o workspace")
        self.p = p
        self.codigo = QLineEdit(p["codigo"] if p else "")
        self.codigo.setPlaceholderText("PF-XXX, WS-XXX (workspace) o SV-XXX (servicio)")
        self.codigo.setEnabled(p is None)
        self.categoria = QComboBox()
        for k in AC.CATEGORIAS:
            self.categoria.addItem(CAT_TXT[k], k)
        if p:
            self.categoria.setCurrentIndex(self.categoria.findData(p["categoria"]))
            self.categoria.setEnabled(False)
        self.nombre = QLineEdit(p.get("nombre", "") if p else "")
        self.descripcion = QPlainTextEdit(p.get("descripcion", "") if p else "")
        self.descripcion.setMaximumHeight(70)
        self.vendible = QCheckBox("Se puede contratar en la página comercial")
        self.vendible.setChecked(bool(p and p.get("vendible")))
        self.activo = QCheckBox("Activo (desactivado: retirado del catálogo; lo contratado sigue)")
        self.activo.setChecked(bool(p is None or p.get("activo", True)))
        self.orden = QSpinBox()
        self.orden.setRange(0, 9999)
        self.orden.setValue(int(p.get("orden", 0)) if p else 100)
        self.stripe = QLineEdit((p or {}).get("stripe_product") or "")
        self.stripe.setPlaceholderText("prod_… (opcional)")
        for lab, w in (("Código", self.codigo), ("Categoría", self.categoria), ("Nombre", self.nombre),
                       ("Descripción", self.descripcion), ("", self.vendible), ("", self.activo),
                       ("Orden", self.orden), ("Stripe", self.stripe)):
            self.form.addRow(lab, w)
        # workspaces: entornos que necesita y dónde se puede comprar como añadido
        self.ws = QWidget()
        wl = QFormLayout(self.ws)
        wl.setContentsMargins(0, 0, 0, 0)
        self.req = {}
        req_box = QHBoxLayout()
        actuales = set((p or {}).get("requiere") or [])
        for e in D.ENVIRONMENTS:
            cb = QCheckBox(e.upper())
            cb.setChecked(D.env_grant(e) in actuales)
            self.req[D.env_grant(e)] = cb
            req_box.addWidget(cb)
        wl.addRow("Necesita", req_box)
        self.compat = {}
        cbox = QHBoxLayout()
        ya = set(cat["compatibles"].get(p["codigo"], [])) if p else set()
        for q in sorted(cat["productos"].values(), key=lambda x: x.get("orden", 0)):
            if q["categoria"] != D.PRINCIPAL:
                continue
            cb = QCheckBox(q["codigo"])
            cb.setChecked(q["codigo"] in ya)
            self.compat[q["codigo"]] = cb
            cbox.addWidget(cb)
        wl.addRow("Se añade a", cbox)
        self.lay.addWidget(self.ws)
        self.categoria.currentIndexChanged.connect(self._cat)
        self._cat()
        self.nota("Lo que concede se define aparte («Cambiar lo que incluye…»), por versiones. Que COMPLETE incluya "
                  "un workspace = añadir su derecho a lo que incluye COMPLETE.")
        self.botones()

    def _cat(self):
        self.ws.setVisible(self.categoria.currentData() == D.WORKSPACE)

    def datos(self) -> dict:
        d = {"codigo": self.codigo.text().strip().upper(), "categoria": self.categoria.currentData(),
             "nombre": self.nombre.text().strip(), "descripcion": self.descripcion.toPlainText().strip(),
             "vendible": self.vendible.isChecked(), "activo": self.activo.isChecked(), "orden": self.orden.value(),
             "stripe_product": self.stripe.text().strip() or None}
        if d["categoria"] == D.WORKSPACE:
            d["requiere"] = [g for g, cb in self.req.items() if cb.isChecked()]
            d["compatibles"] = [p for p, cb in self.compat.items() if cb.isChecked()]
        return d


class ComposicionDialog(Dialogo):
    def __init__(self, parent, producto: dict, actual: dict | None, derechos: list[dict]):
        v = actual["version"] if actual else 0
        super().__init__(parent, f"Lo que incluye {producto['nombre']}", f"Crear la versión {v + 1}")
        tiene = set(actual["derechos"]) if actual else set()
        self.cbs = {}
        for tipo, titulo in (("entorno", "Entornos"), ("workspace", "Specialized Workspaces"),
                             ("funcion", "Funciones")):
            grupo = [d for d in derechos if d["tipo"] == tipo and d.get("activo", True)]
            if not grupo:
                continue
            box = QGroupBox(titulo)
            bl = QVBoxLayout(box)
            for d in grupo:
                cb = QCheckBox(f"{d['codigo']}  —  {d.get('descripcion', '')}")
                cb.setChecked(d["codigo"] in tiene)
                self.cbs[d["codigo"]] = cb
                bl.addWidget(cb)
            self.lay.addWidget(box)
        self.nota_txt = QLineEdit()
        self.nota_txt.setPlaceholderText("Nota de la versión (qué cambia y por qué)")
        self.lay.addWidget(self.nota_txt)
        self.nota(f"Versión actual: v{v}. La nueva vale para las ventas nuevas. Los clientes actuales siguen con la "
                  "suya hasta que los pases con «Pasar clientes a la versión actual».")
        self.botones()

    def datos(self) -> tuple[list[str], str]:
        return [c for c, cb in self.cbs.items() if cb.isChecked()], self.nota_txt.text().strip()


class CatalogoTab(QWidget):
    COLS = ["Código", "Nombre", "Tipo", "Vendible", "Activo", "Versión", "Disponible", "Incluye"]

    def __init__(self, window, call):
        super().__init__()
        self.win = window
        self.call = call
        self.cat = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        self.t = tabla(self.COLS)
        self.t.doubleClicked.connect(lambda *_: self.editar())
        v.addWidget(self.t, 1)
        h = QHBoxLayout()
        boton("＋ Nuevo…", self.nuevo, h, "primary")
        boton("Editar…", self.editar, h)
        boton("Cambiar lo que incluye…", self.composicion, h)
        boton("Pasar clientes a la versión actual…", self.migrar, h)
        h.addStretch(1)
        boton("Historial del catálogo…", self.historial, h)
        v.addLayout(h)

    def set_catalogo(self, cat: dict | None):
        self.cat = cat
        if cat is None:
            self.t.setRowCount(0)
            return
        filas = []
        for p in sorted(cat["productos"].values(), key=lambda p: (p.get("orden", 0), p["codigo"])):
            try:
                comp = D.current_composition(cat, p["codigo"])
            except KeyError:
                comp = {"version": 0, "derechos": []}
            incluye = AC.resumen_derechos({"derechos": {g: None for g in comp["derechos"]}})
            if p["categoria"] == D.WORKSPACE:
                oferta = D.workspace_offer(cat, p["codigo"])
                disp = ", ".join(f"{k}: {v}" for k, v in oferta.items()) or "ninguno"
            else:
                disp = "—"
            filas.append((p["codigo"], [p["codigo"], p.get("nombre", ""), CAT_TXT.get(p["categoria"], "?"),
                                        "sí" if p.get("vendible") else "no", "sí" if p.get("activo", True) else "no",
                                        f"v{comp['version']}", disp, incluye]))
        rellenar(self.t, filas)

    def _p(self):
        cod = elegida(self.t)
        return self.cat["productos"].get(cod) if cod and self.cat else None

    def _guardar(self, x: dict):
        compat = x.pop("compatibles", None)
        codigo = x.pop("codigo")
        if not self.call(self.win.com.guardar_producto, codigo, **x):
            return
        if compat is not None:
            antes = set(self.cat["compatibles"].get(codigo, []))
            for p in set(compat) - antes:
                self.call(self.win.com.compatible, codigo, p, True)
            for p in antes - set(compat):
                self.call(self.win.com.compatible, codigo, p, False)
        self.win.reload_catalogo()

    def nuevo(self):
        d = ProductoDialog(self, self.cat)
        if d.exec() == QDialog.Accepted:
            self._guardar(d.datos())

    def editar(self):
        p = self._p()
        if p:
            d = ProductoDialog(self, self.cat, p)
            if d.exec() == QDialog.Accepted:
                self._guardar(d.datos())

    def composicion(self):
        p = self._p()
        if not p:
            return
        ds = self.call(self.win.com.derechos)
        if ds is None:
            return
        try:
            actual = D.current_composition(self.cat, p["codigo"])
        except KeyError:
            actual = None
        d = ComposicionDialog(self, p, actual, ds)
        if d.exec() == QDialog.Accepted:
            codigos, nota = d.datos()
            if self.call(self.win.com.nueva_composicion, p["codigo"], codigos, nota):
                self.win.reload_catalogo()

    def migrar(self):
        p = self._p()
        if not p:
            return
        v = D.current_composition(self.cat, p["codigo"])["version"]
        if QMessageBox.question(self, "Pasar clientes", f"¿Pasar a todos los clientes de {p['nombre']} a la "
                                f"versión {v}?\n\nSi la versión quita algo, te lo diré antes de hacerlo."
                                ) != QMessageBox.Yes:
            return
        try:
            n = self.call(self.win.com.migrar_clientes, p["codigo"], reraise=AC.ErrorComercial)
        except AC.ErrorComercial as e:
            if QMessageBox.warning(self, "Pasar clientes", f"{e}\n\n¿Hacerlo igualmente?",
                                   QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            n = self.call(self.win.com.migrar_clientes, p["codigo"], forzar=True)
        if n is not None:
            QMessageBox.information(self, "Pasar clientes", f"{n} contratación(es) pasadas a la versión {v}.")

    def historial(self):
        filas = self.call(self.win.com.historial, None)
        if filas is not None:
            HistorialDialog(self, filas, "Historial del catálogo").exec()


# ------------------------------------------------------------------ planes
class PlanDialog(Dialogo):
    def __init__(self, parent, cat: dict):
        super().__init__(parent, "Nuevo plan", "Crear plan")
        self.prod = QComboBox()
        for p in sorted(cat["productos"].values(), key=lambda p: p.get("orden", 0)):
            self.prod.addItem(f"{p['nombre']} ({p['codigo']})", p["codigo"])
        self.nombre = QLineEdit()
        self.nombre.setPlaceholderText("opcional: «Lanzamiento», «Anual con descuento»…")
        self.periodo = QComboBox()
        for k in AC.PERIODOS:
            self.periodo.addItem(k, k)
        self.precio = QDoubleSpinBox()
        self.precio.setRange(0, 100000)
        self.precio.setDecimals(2)
        self.moneda = QLineEdit("EUR")
        self.moneda.setMaxLength(3)
        self.stripe = QLineEdit()
        self.stripe.setPlaceholderText("price_… (opcional; el precio se crea en Stripe)")
        for lab, w in (("Producto", self.prod), ("Nombre", self.nombre), ("Periodo", self.periodo),
                       ("Precio", self.precio), ("Moneda", self.moneda), ("Stripe", self.stripe)):
            self.form.addRow(lab, w)
        self.nota("El precio de un plan no se cambia después: para otro precio, crea otro plan y desactiva este.")
        self.botones()

    def datos(self) -> dict:
        return {"producto": self.prod.currentData(), "nombre": self.nombre.text().strip(),
                "periodo": self.periodo.currentData(), "precio_cent": round(self.precio.value() * 100),
                "moneda": self.moneda.text().strip().upper() or "EUR", "stripe_price": self.stripe.text().strip()}


class PlanesTab(QWidget):
    COLS = ["Producto", "Nombre", "Periodo", "Precio", "Activo", "Stripe"]

    def __init__(self, window, call):
        super().__init__()
        self.win = window
        self.call = call
        self.cat = None
        self.rows: list[dict] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        self.vacio = QLabel("Aún no hay planes: los precios los pones tú (ninguno viene inventado).")
        self.vacio.setObjectName("muted")
        v.addWidget(self.vacio)
        self.t = tabla(self.COLS)
        v.addWidget(self.t, 1)
        h = QHBoxLayout()
        boton("＋ Nuevo plan…", self.nuevo, h, "primary")
        self.b_act = boton("Activar / desactivar", self.activar, h)
        boton("Stripe price…", self.stripe, h)
        h.addStretch(1)
        v.addLayout(h)

    def set_catalogo(self, cat):
        self.cat = cat
        self.reload()

    def reload(self):
        if self.cat is None:
            self.rows = []
            self.t.setRowCount(0)
            return
        rows = self.call(self.win.com.planes)
        if rows is None:
            return
        self.rows = rows
        nombres = {c: p.get("nombre", c) for c, p in self.cat["productos"].items()}
        rellenar(self.t, [(p["id"], [nombres.get(p["producto"], p["producto"]), p.get("nombre") or "—",
                                     p["periodo"], euros(p["precio_cent"], p["moneda"]),
                                     "sí" if p.get("activo", True) else "no", p.get("stripe_price") or "—"])
                          for p in rows])
        self.vacio.setVisible(not rows)

    def _p(self):
        rid = elegida(self.t)
        return next((p for p in self.rows if p["id"] == rid), None)

    def nuevo(self):
        d = PlanDialog(self, self.cat)
        if d.exec() == QDialog.Accepted:
            x = d.datos()
            if self.call(self.win.com.crear_plan, x.pop("producto"), x.pop("periodo"), x.pop("precio_cent"), **x):
                self.reload()

    def activar(self):
        p = self._p()
        if p and self.call(self.win.com.cambiar_plan, p, activo=not p.get("activo", True)):
            self.reload()

    def stripe(self):
        p = self._p()
        if not p:
            return
        d = Dialogo(self, "Stripe price")
        e = QLineEdit(p.get("stripe_price") or "")
        e.setPlaceholderText("price_…")
        d.form.addRow("Stripe price", e)
        d.botones()
        if d.exec() == QDialog.Accepted and self.call(self.win.com.cambiar_plan, p,
                                                      stripe_price=e.text().strip() or None):
            self.reload()

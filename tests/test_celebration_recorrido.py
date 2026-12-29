"""CELEBRATION de punta a punta, con la ventana real y un evento inventado: dos cámaras (la segunda con la hora cambiada y los
mismos nombres de archivo), personas, menores con y sin permiso, selección, galería, álbum, entrega, y lo que pasa después:
cerrar y abrir, repetir, retirar un permiso, editar lo aprobado y mover una carpeta. Fotos sintéticas analizadas con Events
de verdad y Drive simulado. El recorrido cortando la luz a mitad está en `tests/recorrido_espacios.py`."""
import datetime as dt
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from tests.test_celebration_final import Drive2

import numpy as np
from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QMenu

import celebration.album as CA
import celebration.delivery as CD
import celebration.model as CM
import celebration.photos as CPH
import celebration.profiles as CP
import celebration.store as CS
import celebration.view as V
import ratings as RT

app = QApplication.instance() or QApplication([])
LATE = 4620                                                  # la cámara de Eva va 1 h 17 min atrasada


def camera(folder: str, n: int, make: str, model: str, late: int, seed: int) -> None:
    os.makedirs(folder)
    rng = np.random.default_rng(seed)
    for i in range(n):
        im = Image.fromarray(rng.integers(30, 220, (6, 9, 3), dtype=np.uint8)).resize((480, 320), Image.BICUBIC)
        ex = im.getexif()
        t = dt.datetime(2027, 6, 12, 11) + dt.timedelta(seconds=i * 6 * 3600 // n - late)
        ex.get_ifd(0x8769)[0x9003] = t.strftime("%Y:%m:%d %H:%M:%S")
        ex[0x10F], ex[0x110] = make, model
        im.save(os.path.join(folder, f"DSC{i:04d}.jpg"), quality=90, exif=ex)


def analyze(folder: str) -> None:
    import engine as E
    from live.closing import events_pass
    st = E.Settings()
    st.workers = 2
    E.prepare_detectors(2)
    wd = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(wd)
    photos = E.list_photos(folder)
    events_pass(photos, st, wd)
    for p in photos:
        p.keep = True
    E.save_session(photos, st, wd)
    E.save_review(photos, wd)


class Recorrido(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.a, self.b = os.path.join(self.dir, "David"), os.path.join(self.dir, "Eva")
        camera(self.a, 12, "SONY", "ILCE-6700", 0, 1)
        camera(self.b, 9, "NIKON CORPORATION", "NIKON Z 6_2", LATE, 2)
        self.drive, self.bin, self.msgs, self.asked = Drive2(), [], [], []
        self.before = self.originals()
        self.v = None

    def tearDown(self):
        self.close()

    def originals(self) -> dict:
        out = {}
        for d in (self.a, self.b):
            for e in os.scandir(d):
                if e.is_file() and e.name.endswith(".jpg"):
                    with open(e.path, "rb") as f:
                        out[os.path.basename(d), e.name] = f.read()
        return out

    # -------------------------------------------------------------- la ventana
    def open(self):
        v = self.v = V.CelebrationView(self.cfg)
        v.qs = QSettings(os.path.join(self.dir, "c.ini"), QSettings.IniFormat)
        v._info = self.msgs.append
        v._ask = lambda t, *_: self.asked.append(t) or True
        v.gallery.drive_factory = v.final.drive_factory = lambda: self.drive
        v.gallery.share_dialog = lambda i: {"name": i["name"], "profile": "", "days": "default", "mark_scope": ""}
        v.final.share_dialog = lambda i: {"name": i["name"], "days": 30, "comments": True}
        v.final.trash = lambda ps: [self.bin.append(p) or os.remove(p) for p in ps]
        v.resize(1290, 700)
        v.show()
        self.until(lambda: True)
        return v

    def close(self):
        if self.v is not None:
            self.v.shutdown()
            self.v.close()
            self.v.deleteLater()
            self.v = None
            app.processEvents()

    def reopen(self):
        self.close()
        v = self.open()
        self.until(lambda: v.doc is not None)
        return v

    def until(self, ok, secs=90):
        end = time.time() + secs
        while time.time() < end:
            app.processEvents()
            if ok():
                return
            time.sleep(.005)
        self.fail("no acaba")

    def go(self, key):
        """Entra en una sección y espera a que lea lo suyo, como quien mira la pantalla."""
        v = self.v
        v.show_section(key)
        self.assertEqual(v.frame.current(), key)
        self.until(lambda: not v.selection.reading)
        if key == "delivery":
            v.final._look()
            self.until(lambda: v.final.reader is None and v.final.info)
        return {"gallery": v.gallery, "album": v.album, "delivery": v.final}.get(key, v)

    def done(self, sec):
        self.until(lambda: sec.job is None)
        self.until(lambda: getattr(sec, "reader", None) is None)

    def consent(self, pid, **c):
        """Privacidad › «Editar consentimiento…»."""
        class Dialog:
            Accepted = QDialog.Accepted

            def __init__(s, *_a, **_k):
                pass

            def exec(s):
                return QDialog.Accepted

            def values(s):
                return {"consent": c}
        with mock.patch.object(V, "RecordDialog", Dialog):
            self.v._edit_consent(pid)

    def tree(self, root):
        return sorted(os.path.relpath(os.path.join(b, f), root) for b, _d, fs in os.walk(root) for f in fs)

    def up(self):
        return [f["name"] for f in self.drive.files.values() if not f.get("folder") and not f.get("trashed")]

    # -------------------------------------------------------------- hasta la entrega
    def start(self):
        v = self.open()
        cfg = self.cfg

        class New:
            def __init__(s, *_a):
                pass

            def exec(s):
                return QDialog.Accepted

            def result_values(s):
                return "Comunión de Lucía", "comunion", "2027-06-12", CP.all_profiles(cfg)["comunion"]
        with mock.patch.object(V, "NewProjectDialog", New):
            v.new_project()
        d = v.doc
        for m in d["moments"][:]:
            CM.remove(d, "moments", m["id"])
        yes = {"image": "si", "publish": "si"}
        self.p = {n: CM.add(d, "participants", name=n, minor=minor, consent=c)["id"] for n, minor, c in (
            ("Marta", False, yes), ("Lucía", True, dict(yes, by="Marta (madre)")), ("Hugo", True, yes))}
        self.m = {n: CM.add(d, "moments", name=n, start=a, end=b, people=[self.p[x] for x in who])["id"] for n, a, b, who in (
            ("Ceremonia", "11:00", "13:00", ["Marta"]), ("Comida", "13:00", "15:00", ["Lucía"]),
            ("Tarta", "15:00", "17:00", ["Hugo"]))}
        v._changed("Preparar la ficha")
        v._refresh_all()
        self.go("photos")
        for f in (self.a, self.b):
            v.photos.link_session(f, "")
        self.assertIn("sin analizar", v.photos.warn.text())
        for f in (self.a, self.b):
            analyze(f)
        self.go("photos")
        ps = v.photos.photos
        self.assertEqual(len(ps), 21)
        first = {c: next(p for p in ps if c in p["camera"]) for c in ("SONY", "NIKON")}
        self.assertEqual(v.photos.sync(first["SONY"]["key"], first["NIKON"]["key"]), LATE)
        self.assertEqual({n: sum(x == i for x in v.photos.assigned.values()) for n, i in self.m.items()},
                         {"Ceremonia": 7, "Comida": 7, "Tarta": 7})
        g = v.photos.grid                                   # «Pasar a un momento…», con el botón y su menú
        g.clearSelection()
        g.item(0).setSelected(True)
        k = v.photos.selected_keys()[0]
        was = v.photos.assigned[k]
        for text in ("Tarta", "Por la hora"):
            class Menu(QMenu):                               # `QMenu.exec` no se deja cambiar
                def exec(self, *_a, t=text):
                    next(x for x in self.actions() if t in x.text()).trigger()
            with mock.patch("celebration.photos_view.QMenu", Menu):
                self.assertTrue(v.photos.b_assign.isEnabled())
                v.photos.b_assign.click()
            self.assertEqual(v.photos.assigned[k], self.m["Tarta"] if text == "Tarta" else was)
            v.photos.grid.item([v.photos.grid.item(i).data(256) for i in range(v.photos.grid.count())].index(k)).setSelected(True) if v.photos.selected_keys() != [k] else None
        self.go("selection")
        for i in self.m.values():
            v.selection.open_moment(i)
            v.selection.accept()
        n = sum(x == "in" for x in d["selection"].values())
        self.assertGreater(n, 8)
        return n

    def picked(self):
        return {k for k, x in self.v.doc["selection"].items() if x == "in"}

    def full(self):
        """El recorrido hasta tener la entrega subida. Deja a Hugo, menor sin firma, en una de las fotos."""
        n = self.start()
        v = self.reopen()                                    # se cierra con la selección recién hecha
        self.assertEqual(len(self.picked()), n)
        g = self.go("gallery")
        who, rs = g.plan["doubt"][0]
        self.assertEqual(who["name"], "Hugo")                # el «sí» de un menor sin quién firma no vale
        self.assertFalse(g.b_send.isEnabled())
        self.hugo = rs[0]["key"]
        g.shows[who["id"]] = {self.hugo}
        g.reviewed(who["id"], [r["key"] for r in rs])
        g.send()
        self.done(g)
        self.assertEqual(set(v.doc["galleries"][0]["photos"]), self.picked() - {self.hugo})
        a = self.go("album")
        a.create()
        self.done(a)
        self.assertEqual(set(a.a.used()), self.picked())
        v = self.reopen()                                    # y con el álbum recién hecho
        self.assertEqual(set(self.go("album").a.used()), self.picked())
        f = self.go("delivery")
        f.chips["picked"].setChecked(True)
        f.opts["pack"].setChecked(True)
        f._look()
        self.until(lambda: f.reader is None)
        f.prepare()
        self.done(f)
        e = f.entry()
        self.assertEqual({x["kind"] for x in e["files"]}, {"full", "web", "album", "zip"})
        self.assertEqual(self.tree(e["dest"]), sorted(os.path.relpath(x["path"], e["dest"]) for x in e["files"]))
        self.assertEqual(f.r_sub.text(), "Está al día")
        f.share()
        self.done(f)
        self.assertEqual(set(f.entry()["sent"]), self.picked() - {self.hugo})     # el álbum lleva a Hugo: tampoco sube
        self.assertEqual(self.originals(), self.before)
        return v

    # -------------------------------------------------------------- pruebas
    def test_recorrido(self):
        v = self.full()
        f = v.final
        dest = f.entry()["dest"]
        caps = {self.go("gallery")._cap(r) for r in self.go("gallery").plan["ok"]}       # dos cámaras, los mismos nombres
        self.assertTrue(any("DSC0001 · " in x for x in caps), caps)
        self.assertEqual(len(caps), len(v.gallery.plan["ok"]))

        # repetir la entrega sin cambios no toca nada
        was = {x: os.stat(os.path.join(dest, x)).st_mtime_ns for x in self.tree(dest) if x.endswith(".jpg")}
        f.prepare(update=True)
        self.done(f)
        self.assertEqual({x: os.stat(os.path.join(dest, x)).st_mtime_ns for x in self.tree(dest) if x.endswith(".jpg")}, was)
        self.assertEqual([x for x in self.bin if x.endswith(".jpg")], [])

        # una foto cambia después de que el cliente la eligiera: se dice, y al ponerla al día solo se hace esa
        g = self.go("gallery")
        row = next(r for r in g.plan["ok"])
        RT.write(row["path"], client=True)
        with open(RT.settings_path(row["path"]), encoding="utf-8") as h:
            s = json.load(h)
        with open(RT.settings_path(row["path"]), "w", encoding="utf-8") as h:
            json.dump(dict(s, exposure=0.8), h)
        g.refresh()
        self.assertIn("Has editado 1 foto después de enviarla, una con ♥", g.stale.text())
        self.assertIn("edición más nueva", self.go("album").warn.text())
        f = self.go("delivery")
        self.assertEqual([t.caption for t in f.changes()], ["Editada después"])
        f.prepare(update=True)
        self.done(f)
        now = {x: os.stat(os.path.join(dest, x)).st_mtime_ns for x in self.tree(dest) if x.endswith(".jpg")}
        self.assertEqual(set(now), set(was))                 # la copia para el móvil y el ZIP siguen
        self.assertEqual(sum(now[x] != was[x] for x in now), 2)
        self.assertEqual({x["kind"] for x in f.entry()["files"]}, {"full", "web", "album", "zip"})

        # Marta retira su permiso con todo ya compartido
        del self.msgs[:]
        self.consent(self.p["Marta"], image="no")
        self.assertIn("La galería compartida tiene", self.msgs[0])
        self.assertIn("La entrega compartida tiene", self.msgs[0])
        self.go("panel")
        self.assertIn("La galería compartida tiene", v.p_warn.text())
        self.assertIn("Marta no tiene permiso", self.go("album").warn.text())
        g = self.go("gallery")
        self.assertIn("ya no deberían", g.stale.text())
        who, rs = next(x for x in g.plan["doubt"] if x[0]["name"] == "Marta")
        g.reviewed(who["id"], [r["key"] for r in rs[1:]])
        bad = rs[0]["key"]
        g.shows[who["id"]] = {bad}
        g.reviewed(who["id"], [bad])
        g.send()
        self.done(g)
        self.assertNotIn(bad, v.doc["galleries"][0]["photos"])
        f = self.go("delivery")
        self.assertIn("En el enlace ya hay algo que hoy no podría salir: 1 foto", f.d_bad.t.text())
        f.share()
        self.done(f)
        self.assertNotIn(bad, f.entry()["sent"])
        f = self.go("delivery")
        self.assertTrue(f.d_bad.isHidden())
        self.assertEqual(len(self.up()), 2 * (len(self.picked()) - 2))     # galería y entrega, sin Hugo ni Marta
        v._info = self.msgs.append
        self.assertEqual(v.exposed(), [])

        # volver a una versión de antes no olvida lo que ya se entregó
        old = CM.normalize(dict(v.doc, deliverables=[], galleries=[]))
        with mock.patch.object(V.QInputDialog, "getItem", side_effect=lambda *a: (a[3][0], True)), \
                mock.patch.object(CS, "restore_version", lambda _p: old):
            CS.snapshot(self.cfg, v.doc, "Una")
            v.open_versions()
        self.assertTrue(v.doc["deliverables"] and v.doc["galleries"])
        self.assertEqual(self.originals(), self.before)

    def test_carpeta_movida(self):
        v = self.full()
        d, f = v.doc, v.final
        keep = json.dumps([d["selection"], d["who"], [s["offsets"] for s in d["sources"]]], sort_keys=True)
        dest, n, shared = f.entry()["dest"], len(self.tree(f.entry()["dest"])), len(self.up())
        self.assertTrue(dest.startswith(self.a))              # la entrega está dentro de la carpeta que se mueve
        self.go("panel")
        new = {x: os.path.join(self.dir, "Otro disco", x) for x in ("David", "Eva")}
        os.makedirs(os.path.join(self.dir, "Otro disco"))
        # falta solo la de Eva y la entrega sigue en su sitio: volver a subirla quitaría sus fotos del enlace
        os.rename(self.b, new["Eva"])
        f = self.go("delivery")
        self.assertTrue(f.b_share.isVisible())
        self.assertFalse(f.b_share.isEnabled() or f.b_update.isVisible())
        self.assertEqual(f.r_sub.text(), "Faltan fotos")
        f.share()
        self.assertIsNone(f.job)
        import celebration.final as CF
        with self.assertRaisesRegex(CD.NotAllowed, "No encuentro las fotos de «Eva»"):
            CF.publish(self.drive, self.cfg, d, f.entry(), f.info["rows"], every=f.info["every"])
        self.assertEqual(len(self.up()), shared)
        os.rename(self.a, new["David"])

        # mientras faltan: se dice, y nada de lo hecho se quita ni se da por sobrante
        self.go("panel")
        self.assertIn("No encuentro las fotos de «David» ni de «Eva»", v.p_warn.text())
        g = self.go("gallery")
        self.assertFalse(g.b_send.isEnabled())
        self.assertEqual(g.stale.text(), "")
        with self.assertRaises(CD.NotAllowed):
            CD.publish(self.drive, self.cfg, d, g.rows)
        self.assertEqual([x for x in self.go("album").notes if x["kind"] == "gone"], [])
        f = self.go("delivery")
        self.assertFalse(f.b_share.isVisible() or f.b_update.isVisible())
        f.edit()                                              # «Prepararla otra vez»: tampoco se puede todavía
        self.until(lambda: f.reader is None and f.info)
        self.assertTrue(f.b_make.isVisible())
        self.assertFalse(f.b_make.isEnabled())
        f.b_keep.click()
        f.prepare(update=True)
        self.assertIsNone(f.job)
        self.assertEqual(len(self.up()), shared)

        # decir dónde están: una con el botón y otra enlazándola como si fuera nueva
        self.go("photos")
        v.photos.t.selectRow(0)
        self.assertTrue(v.photos.b_find.isVisible())
        empty = os.path.join(self.dir, "Vacía")
        os.makedirs(empty)
        self.assertFalse(v.photos.find_source(empty))
        self.assertIn("solo están 0 de las", self.msgs[-1])
        self.assertTrue(v.photos.find_source(new["David"]))
        self.assertTrue(v.photos.b_find.isHidden())
        v.photos.link_session(new["Eva"], "")
        self.assertIn("¿Es la misma, en otro sitio?", self.asked[-1])
        self.assertEqual([s["folder"] for s in d["sources"]], [new["David"], new["Eva"]])
        self.assertEqual(json.dumps([d["selection"], d["who"], [s["offsets"] for s in d["sources"]]], sort_keys=True), keep)
        self.assertEqual(CPH.lost(d), [])

        # y todo sigue: ni fotos vacías en el álbum ni copias repetidas en la entrega
        v = self.reopen()
        a = self.go("album").a
        self.assertEqual([e["path"] for pg in a.d["pages"] for e in pg["elements"] if e["type"] == "image"
                          and not os.path.isfile(e["path"])], [])
        self.assertEqual(CA.Album.open(self.cfg, CA.entry_of(v.doc)).changes(v.doc, v.album.rows, v.album.by_key),
                         v.album.notes)
        g = self.go("gallery")
        self.assertEqual(g.stale.text(), "")
        f = self.go("delivery")
        self.assertTrue(f.entry()["dest"].startswith(new["David"]))
        self.assertEqual((f.r_sub.text(), f.changes()), ("Está al día", []))
        f.prepare(update=True)
        self.done(f)
        self.assertEqual(len(self.tree(f.entry()["dest"])), n)
        self.a, self.b = new["David"], new["Eva"]
        self.assertEqual(self.originals(), self.before)


if __name__ == "__main__":
    unittest.main()

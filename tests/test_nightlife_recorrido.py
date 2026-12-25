"""NIGHTLIFE de punta a punta, con la ventana real y una noche inventada: dos fotógrafos con los mismos nombres de archivo,
dos artistas, descarte, galería, entrega y retirada, y lo que pasa después: cerrar y abrir, repetir, quitar una foto, un menor
marcado tarde, editar lo enviado, mover una carpeta y volver a enlazarla. Fotos sintéticas analizadas con Events de verdad y
Drive simulado."""
import datetime as dt
import json
import os
import shutil
import tempfile
import time
import unittest

import tests._qt_env  # noqa: F401
from tests.test_celebration_final import Drive2
from tests.test_celebration_recorrido import analyze

import numpy as np
from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

import nightlife.delivery as ND
import nightlife.model as NM
import nightlife.photos as NP
import nightlife.privacy as NV
import nightlife.view as V
import ratings as RT

app = QApplication.instance() or QApplication([])


def camera(folder: str, n: int, make: str, model: str, seed: int) -> None:
    os.makedirs(folder)
    rng = np.random.default_rng(seed)
    for i in range(n):
        im = Image.fromarray(rng.integers(20, 220, (6, 9, 3), dtype=np.uint8)).resize((480, 320), Image.BICUBIC)
        ex = im.getexif()
        t = dt.datetime(2026, 11, 14, 23, 45) + dt.timedelta(seconds=i * 3 * 3600 // n)
        ex.get_ifd(0x8769)[0x9003] = t.strftime("%Y:%m:%d %H:%M:%S")
        ex[0x10F], ex[0x110] = make, model
        im.save(os.path.join(folder, f"DSC{i:04d}.jpg"), quality=90, exif=ex)


class Recorrido(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.a, self.b = os.path.join(self.dir, "Ana"), os.path.join(self.dir, "Leo")
        camera(self.a, 10, "SONY", "ILCE-6700", 1)
        camera(self.b, 6, "NIKON CORPORATION", "NIKON Z 6_2", 2)
        for f in (self.a, self.b):
            analyze(f)
        for f, n in ((self.a, 6), (self.b, 3)):
            for i in range(n):
                RT.write(os.path.join(f, f"DSC{i:04d}.jpg"), flag=1)
        self.drive, self.bin, self.msgs, self.asked = Drive2(), [], [], []
        self.before = self.originals()
        d = NM.new_event("Neón", "club", "2026-11-14")
        d["venue"]["name"], d["promoter"], d["photographers"] = "Sala Prisma", "Lunar Events", ["Ana", "Leo"]
        NM.add_artist(d, "Vera Lux", "dj", "00:00", "01:30")
        NM.add_artist(d, "Nico Sanz", "dj", "01:30", "03:00")
        for f in (self.a, self.b):
            NM.link_session(d, f)
        V.STORE.save(self.cfg, d)
        self.v = None
        self.open()
        self.v.open_event(d["id"])
        self.addCleanup(self.close)

    def originals(self):
        out = {}
        for d in (self.a, self.b):
            for e in os.scandir(d):
                if e.name.endswith(".jpg"):
                    with open(e.path, "rb") as f:
                        out[os.path.basename(d), e.name] = f.read()
        return out

    def open(self):
        v = self.v = V.NightlifeView(self.cfg)
        v.qs = QSettings(os.path.join(self.dir, "n.ini"), QSettings.IniFormat)
        v._info = self.msgs.append
        v._ask = lambda t: self.asked.append(t) or True
        v.hub.sync = True
        v.hub.drive_factory = lambda: self.drive
        v.hub.share_dialog = lambda i: {"name": i["name"]}
        v.hub.trash = lambda ps: [self.bin.append(p) or os.remove(p) for p in ps]
        v.resize(1290, 700)
        v.show()
        self.s = v.share
        app.processEvents()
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
        end = time.time() + 10
        while v.doc is None and time.time() < end:
            app.processEvents()
        self.assertIsNotNone(v.doc)
        return v

    def go(self, key):
        self.v.show_section(key)
        self.assertEqual(self.v.frame.current(), key)
        self.v.hub.reload()
        app.processEvents()
        if key in ("gallery", "delivery"):
            self.s.pick("promoter")

    def files(self):
        e = ND.delivery_for(self.v.doc, "promoter")
        return sorted(x for _b, _d, fs in os.walk(e["folder"]) for x in fs)

    def up(self):
        return sum(not f.get("folder") and not f.get("trashed") for f in self.drive.files.values())

    def full(self):
        """Hasta tener galería y entrega compartidas con la promotora: 9 fotos."""
        for k in ("panel", "event", "photos", "cull", "privacy"):
            self.go(k)
        self.go("gallery")
        self.assertEqual(len(self.s.rows), 9)
        self.s.send()
        self.reopen()                                          # se cierra con la galería recién enviada
        self.go("gallery")
        self.assertEqual((self.up(), self.s.stale.text()), (9, ""))
        self.go("delivery")
        self.s.make()
        self.assertEqual(len(self.files()), 9)
        self.s.share()
        self.assertEqual(self.up(), 18)
        self.assertEqual(self.originals(), self.before)

    # -------------------------------------------------------------- pruebas
    def test_recorrido(self):
        self.full()
        was = self.files()
        self.assertEqual(len({r["title"] for r in self.s.rows}), len(self.s.rows))     # se sabe de qué cámara es cada DSC0001
        self.s.make()
        self.assertEqual((self.files(), self.bin), (was, []))   # repetirla no duplica ni quita

        # una deja de ir: no se mezclan las viejas y las nuevas, y las demás conservan su número
        out = self.s.rows[2]
        RT.write(out["path"], flag=0)
        self.go("delivery")
        self.s.make()
        self.assertEqual(self.files(), [x for x in was if x != was[2]])
        self.assertEqual([os.path.basename(x) for x in self.bin], [was[2]])
        self.assertIn("1 copia de fotos que ya no van, a la Papelera", self.msgs[-1])
        self.s.share()
        self.go("gallery")
        self.s.send()
        self.assertEqual(self.up(), 16)

        # un menor marcado después de compartir
        d = self.v.doc
        self.v._set("privacy.minors", True, "Menores")
        kid = self.s.rows[0]
        self.go("privacy")
        self.v.priv.set_mode("minors")
        self.v.priv.toggle(kid["key"])
        self.v.priv.apply()
        self.assertIn("La galería compartida con Lunar Events tiene 1 foto", self.msgs[-1])
        self.assertIn("La entrega compartida con Lunar Events tiene 1 foto", self.msgs[-1])
        self.go("panel")
        self.assertIn("La entrega compartida", self.v.p_warn.text())
        self.go("delivery")
        self.assertIn("La entrega compartida", self.s.f_warn.text())
        self.s.make()
        self.s.share()
        self.go("gallery")
        self.s.send()
        self.go("panel")
        self.assertNotIn("compartida", self.v.p_warn.text())
        self.assertEqual(self.up(), 14)

        # editar lo enviado: se avisa (una estrella no es una edición)
        self.go("gallery")
        ed = self.s.rows[1]
        RT.write(ed["path"], rating=5)
        self.go("gallery")
        self.assertEqual(self.s.stale.text(), "")
        with open(RT.settings_path(ed["path"]), encoding="utf-8") as f:
            st = json.load(f)
        with open(RT.settings_path(ed["path"]), "w", encoding="utf-8") as f:
            json.dump(dict(st, exposure=0.7), f)
        self.go("gallery")
        self.assertIn("Has editado 1 foto después de enviarla", self.s.stale.text())
        self.assertEqual(len(d["galleries"]), 1)
        self.assertEqual(self.originals(), self.before)

    def test_carpeta_movida_y_retiradas(self):
        self.full()
        v, d = self.v, self.v.doc
        gone = next(p for p in self.s.rows if p["session"]["folder"] == self.a)
        NV.retire(self.cfg, d, [gone], "Alguien", self.drive, v.hub.trash)
        v.hub.keep(d, "Retirar fotos")
        self.assertEqual(self.up(), 16)
        old, self.a = self.a, os.path.join(self.dir, "Otro disco", "Ana")
        os.makedirs(os.path.dirname(self.a))
        os.rename(old, self.a)

        # mientras falta: se dice, y nada parece sobrar
        self.go("panel")
        self.assertIn("No encuentro las fotos de «Ana»", v.p_warn.text())
        self.go("gallery")
        self.assertEqual((self.s.stale.text(), self.s.b_send.isEnabled()), ("", False))
        with self.assertRaisesRegex(ND.NotAllowed, "No encuentro"):
            ND.publish(self.drive, self.cfg, d, self.s.r, self.s.rows)
        self.go("delivery")
        self.assertFalse(self.s.b_make.isEnabled() or self.s.b_share.isEnabled())
        with self.assertRaisesRegex(ND.NotAllowed, "No encuentro"):
            ND.export(self.cfg, d, self.s.r, self.s.rows, ["full"])
        self.assertEqual(self.up(), 16)

        # «Decir dónde está…»
        self.go("photos")
        v.t_sess.selectRow(0)
        self.assertTrue(v.b_find.isVisible())
        self.assertFalse(v.find_session(self.dir))
        self.assertTrue(v.find_session(self.a))
        self.assertEqual(NP.lost(d), [])
        v = self.reopen()
        d = v.doc
        self.go("gallery")
        self.assertEqual((len(self.s.rows), self.s.stale.text()), (8, ""))
        self.go("delivery")
        self.s.make()
        self.assertEqual(len(self.files()), 8)

        # quitar a otra persona sigue encontrando sus fotos en lo compartido antes de mover
        two = next(p for p in self.s.rows if p["session"]["folder"] == self.a)
        self.assertEqual(sum(n for _t, n in NV.where(self.cfg, d, [two])["links"]), 2)
        res = NV.retire(self.cfg, d, [two], "Otra", self.drive, v.hub.trash)
        self.assertEqual((len(res["links"]), res["done"], self.up()), (2, 1, 14))
        self.assertFalse(os.path.exists(old))                  # nadie ha vuelto a crear la carpeta de antes

        # quitar el enlace y ponerlo otra vez no devuelve a las retiradas
        self.go("photos")
        v.t_sess.selectRow(0)
        v.unlink_session()
        self.assertEqual(len(d["sessions"]), 1)
        NM.link_session(d, self.a)
        ps = NP.collect(NM.normalize(d))
        free = {p["name"] for p in ND.usable(d, ps) if p["session"]["folder"] == self.a}
        self.assertEqual(len(free), 8)
        self.assertFalse(free & {gone["name"], two["name"]})
        self.assertEqual(self.originals(), self.before)

    def test_otra_tarjeta_con_los_mismos_nombres_no_es_la_misma(self):
        d = self.v.doc
        d["withdrawn"][d["sessions"][0]["id"] + "/DSC0001.jpg"] = {"at": 1.0, "who": "X", "id": "w"}
        sid = d["sessions"][0]["id"]
        NM.unlink_session(d, sid)
        other = os.path.join(self.dir, "Otra")
        camera(other, 4, "SONY", "ILCE-6700", 9)
        self.assertNotEqual(NM.link_session(d, other)["id"], sid)
        self.assertEqual(NM.link_session(d, self.a)["id"], sid)


if __name__ == "__main__":
    unittest.main()

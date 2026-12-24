"""Galerías de Flow y privacidad de LIBRARY: lo que no se puede publicar no entra ni se sube, y se dice cuál y por
qué (la regla de `collab.transport.module_share.plan`). Archivos sintéticos, Drive en memoria."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

import flow_assets as FA     # noqa: E402
import flow_share as SH      # noqa: E402
from library import catalog as C  # noqa: E402
from tests.test_flow_share import FakeDrive  # noqa: E402


class GalleryPrivacy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.old = SH.cfg_dir
        SH.cfg_dir = self.cfg
        self.paths = []
        for n in ("a.jpg", "b.jpg", "c.jpg"):
            p = os.path.join(self.tmp, n)
            with open(p, "wb") as f:
                f.write(n.encode())
            self.paths.append(p)
        self.lib = FA.Library(self.tmp)
        self.lib.add_many([FA.asset_record(p, "events") for p in self.paths])
        self.cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        for p in self.paths:
            self.cat.add_asset(p)
        luis = self.cat.create_entity("person", "Luis")["ref"]          # persona sin consentimiento para publicar
        self.cat.relate(self.cat.by_path(self.paths[0])["ref"], "depicts", luis)
        self.cat.update_asset(self.cat.by_path(self.paths[1])["id"], perms={"share": False})
        self.cat.close()

    def tearDown(self):
        SH.cfg_dir = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_entran_y_se_dice_por_que(self):
        recs = self.lib.query()
        items = SH.gallery_items(recs, self.cfg)
        self.assertEqual([it["name"] for it in items], ["c.jpg"])
        out = dict(SH.blocked(recs, self.cfg))
        self.assertIn("Luis", out["a.jpg"])
        self.assertIn("no compartirse", out["b.jpg"])
        self.assertIn("2 fotos no entran", SH.blocked_text(list(out.items())))

    def test_al_publicar_se_vuelve_a_mirar(self):
        drive = FakeDrive()
        s = {"id": "s1", "kind": "gallery", "name": "G", "items": [], "comments": {}}
        items = [{"key": str(i), "name": os.path.basename(p), "src": p} for i, p in enumerate(self.paths)]
        st = SH.publish(drive, s, items, lambda it: it["src"])          # lista hecha antes de cambiar nada
        self.assertEqual(st["uploaded"], 1)
        self.assertEqual({n for n, _w in st["blocked"]}, {"a.jpg", "b.jpg"})
        self.assertEqual([it["name"] for it in s["items"]], ["c.jpg"])
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        cat.update_asset(cat.by_path(self.paths[2])["id"], perms={"share": False})
        cat.close()
        fid = s["items"][0]["file_id"]
        with self.assertRaises(ValueError):
            SH.publish(drive, s, items, lambda it: it["src"])
        self.assertIn(fid, drive.trashed)                               # la que ya estaba se retira del enlace
        self.assertEqual(s["items"], [])
        self.assertEqual(drive.visible(s["folder_id"]), [])             # y quien tiene el enlace ya no la ve

    def test_lo_que_no_se_puede_sacar_se_dice_y_queda_apuntado(self):
        drive = FakeDrive()
        s = {"id": "s2", "kind": "gallery", "name": "G", "items": [], "comments": {}}
        c = self.paths[2]
        items = [{"key": "c", "name": "c.jpg", "src": c}, {"key": "d", "name": "d.jpg", "src": c}]
        SH.publish(drive, s, items, lambda it: it["src"])
        drive.offline = True                                            # sin red al sacar «d»
        st = SH.publish(drive, s, items[:1], lambda it: it["src"])
        self.assertEqual(st["removed"], 0)
        self.assertTrue(st["still_shared"])
        self.assertEqual(sorted(it["name"] for it in s["items"]), ["c.jpg", "d.jpg"])   # sigue apuntada
        drive.offline = False
        st = SH.publish(drive, s, items[:1], lambda it: it["src"])
        self.assertEqual((st["removed"], st["still_shared"]), (1, []))
        self.assertEqual(drive.visible(s["folder_id"]), ["c.jpg"])


if __name__ == "__main__":
    unittest.main()

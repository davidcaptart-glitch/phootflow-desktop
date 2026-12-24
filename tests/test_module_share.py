"""«Compartir…» desde los módulos (C6, D-256): la pieza común. Drive simulado; nada sale del equipo."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeDrive:
    def __init__(self):
        self.files, self.n, self.links, self.notes = {}, 0, {}, {}

    def _id(self):
        self.n += 1
        return f"f{self.n}"

    def ensure_folder(self, name, parent):
        for k, f in self.files.items():
            if f["name"] == name and f["parent"] == parent:
                return k
        k = self._id()
        self.files[k] = {"name": name, "parent": parent, "folder": True}
        return k

    def upload(self, path, parent, progress=None):
        k = self._id()
        with open(path, "rb") as f:
            self.files[k] = {"name": os.path.basename(path), "parent": parent, "data": f.read()}
        return k

    def update_content(self, fid, path):
        with open(path, "rb") as f:
            self.files[fid]["data"] = f.read()
        return fid

    def share_link(self, fid, role="reader"):
        self.links[fid] = role
        return f"https://drive.google.com/drive/folders/{fid}"

    def comments(self, fid):
        return self.notes.get(fid, [])

    # lo justo para sacar algo de lo compartido (`drive_people.retire_file`)
    offline = False

    def permissions(self, fid):
        out, k = [], fid
        while k:                                               # el enlace de la carpeta lo heredan los de dentro
            if k in self.links:
                out.append({"id": "anyone", "type": "anyone", "role": self.links[k], "inherited": k != fid})
            k = self.files.get(k, {}).get("parent")
        return out

    def move(self, fid, new_parent=None, old_parent=None, new_name=None):
        if self.offline:
            raise OSError("Sin conexión")
        self.files[fid]["parent"] = new_parent
        return {}

    def trash(self, fid):
        self.files[fid]["trashed"] = True

    def metadata(self, fid):
        return {"id": fid, "name": self.files[fid]["name"], "parents": [self.files[fid]["parent"]]}

    def visible(self, folder):
        """Lo que ve quien tiene el enlace de `folder` (sin la papelera ni lo sacado de ella)."""
        return sorted(f["name"] for f in self.files.values()
                      if not f.get("folder") and f["parent"] == folder and not f.get("trashed"))


class ModuleShareTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.src = []
        for n in range(3):
            p = os.path.join(self.tmp, f"pag{n}.png")
            Image.new("RGB", (1600, 1000), (30 * n, 120, 200)).save(p)
            self.src.append(p)
        self.drive = FakeDrive()

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def items(self):
        from collab.transport import module_share as MS
        return [MS.Item(p, f"Página {n + 1}", key=str(n), source=p) for n, p in enumerate(self.src)]

    def test_protected_copy_link_and_listed(self):
        import share_core as SC
        from PIL import Image
        from collab.transport import module_share as MS
        out = MS.publish(self.drive, self.cfg, "graphics", "dis1", "Cartel", self.items(), days=7)
        self.assertEqual(out["uploaded"], 3)
        files = [f for f in self.drive.files.values() if not f.get("folder")]
        self.assertEqual(sorted(f["name"] for f in files), ["Página 1.jpg", "Página 2.jpg", "Página 3.jpg"])
        import io
        im = Image.open(io.BytesIO(files[0]["data"]))
        self.assertLessEqual(max(im.size), 2048)                        # copia reducida, no el original
        self.assertNotEqual(files[0]["data"], open(self.src[0], "rb").read())
        self.assertEqual(self.drive.links[out["folder_id"]], "commenter")
        rows = SC.rows(self.cfg, origin="graphics")                     # en «Enlaces compartidos»
        self.assertEqual([r["title"] for r in rows], ["Cartel"])
        self.assertIsNotNone(rows[0]["expires"])
        self.assertIn(any("no se sabe quién sale" in n for n in out["notes"]), [True])
        again = MS.publish(self.drive, self.cfg, "graphics", "dis1", "Cartel", self.items())
        self.assertEqual((again["uploaded"], again["updated"]), (0, 3))  # mismo enlace, sin duplicar
        self.assertEqual(again["url"], out["url"])

    def test_privacy_and_reference_stay_out(self):
        from collab.transport import module_share as MS
        from library import catalog as C
        from references import model as RM
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            kid = cat.create_entity("person", "Niño", data={"minor": True})
            a = cat.add_asset(self.src[0])
            cat.relate(a["ref"], "depicts", kid["ref"])
        finally:
            cat.close()
        b = RM.Board.open(self.tmp, self.cfg)
        r = b.add_file(self.src[1])
        b.save()
        self.assertTrue(r.get("ref_only", True))
        p = MS.plan(self.cfg, self.items())
        self.assertEqual([i.name for i in p["ok"]], ["Página 3"])
        whys = dict(p["out"])
        self.assertIn("Solo referencia", whys["Página 2"])
        self.assertTrue(whys["Página 1"])
        with self.assertRaises(ValueError):
            MS.publish(self.drive, self.cfg, "studio", "x", "Nada", self.items()[:2])

    def _says_no(self, path):
        from library import catalog as C
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            kid = cat.create_entity("person", "Niño", data={"minor": True})
            a = cat.by_path(path) or cat.add_asset(path)
            cat.relate(a["ref"], "depicts", kid["ref"])
        finally:
            cat.close()

    def test_a_no_after_sharing_is_taken_out_of_the_link(self):
        """Compartido y luego «no»: al volver a compartir se saca del enlace (no solo deja de subirse)."""
        from collab.transport import module_share as MS
        out = MS.publish(self.drive, self.cfg, "graphics", "dis1", "Cartel", self.items())
        self.assertEqual(len(self.drive.visible(out["folder_id"])), 3)
        self._says_no(self.src[0])
        self.assertEqual(len(MS.shared_blocked(self.cfg, "graphics", "dis1", MS.plan(self.cfg, self.items())["blocked"])), 1)
        again = MS.publish(self.drive, self.cfg, "graphics", "dis1", "Cartel", self.items())
        self.assertEqual(again["removed"], 1)
        self.assertEqual(self.drive.visible(out["folder_id"]), ["Página 2.jpg", "Página 3.jpg"])
        self.assertEqual(MS.shared_blocked(self.cfg, "graphics", "dis1", MS.plan(self.cfg, self.items())["blocked"]), {})

    def test_a_no_when_nothing_else_is_left_still_leaves_the_link(self):
        from collab.transport import drive_people as DP
        from collab.transport import module_share as MS
        one = self.items()[:1]
        out = MS.publish(self.drive, self.cfg, "studio", "foto", "Foto", one)
        self._says_no(self.src[0])
        self.drive.offline = True                              # sin red: no se puede sacar, y se dice
        with self.assertRaises(DP.Blocked):
            MS.publish(self.drive, self.cfg, "studio", "foto", "Foto", one)
        self.assertEqual(len(self.drive.visible(out["folder_id"])), 1)
        self.drive.offline = False
        with self.assertRaises(ValueError):                    # nada que subir, pero lo de antes ya no se ve
            MS.publish(self.drive, self.cfg, "studio", "foto", "Foto", one)
        self.assertEqual(self.drive.visible(out["folder_id"]), [])

    def test_comments_reach_the_inbox_on_the_original(self):
        from collab import inbox as IB
        from collab.transport import drive as LD
        from collab.transport import drive_inbox as DI
        from collab.transport import module_share as MS
        out = MS.publish(self.drive, self.cfg, "vector", "dib", "Logo", self.items()[:1], comments=True)
        fid = next(k for k, f in self.drive.files.items() if not f.get("folder"))
        self.drive.notes[fid] = [{"id": "c1", "content": "Me encanta, esta", "author": {"displayName": "Laura"}}]
        res = DI.collect(self.drive, self.cfg)
        self.assertEqual(res["new"], 1)
        links = LD.Links.for_cfg(self.cfg)
        try:
            it = IB.Inbox(links.st).items()[0]
        finally:
            links.close()
        self.assertEqual(os.path.normcase(it["path"]), os.path.normcase(os.path.abspath(self.src[0])))
        self.assertEqual(it["state"], IB.NEW)                          # propuesta: nada se aprueba solo
        self.assertTrue(out["link"])

    def test_editable_goes_as_is_with_warning(self):
        from collab.transport import module_share as MS
        stl = os.path.join(self.tmp, "pieza.stl")
        with open(stl, "wb") as f:
            f.write(b"solid x\nendsolid x\n")
        it = MS.Item(stl, "pieza.stl", editable=True, source=stl)
        p = MS.plan(self.cfg, [it])
        self.assertIn(MS.EDITABLE_WARN, p["notes"])
        MS.publish(self.drive, self.cfg, "forms", "p1", "Pieza", [it], comments=False)
        f = next(f for f in self.drive.files.values() if not f.get("folder"))
        self.assertEqual(f["data"], b"solid x\nendsolid x\n")



    def test_video_goes_reduced_and_marked(self):
        """El vídeo de Render sube como copia MP4 reducida y con la marca en cada fotograma; el original no sale."""
        import cv2
        import numpy as np
        from collab.transport import module_share as MS
        import share_core as SC
        mp4 = os.path.join(self.tmp, "giro.mp4")
        w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 30, (2560, 1440))
        for k in range(10):
            w.write(np.full((1440, 2560, 3), 40 + 10 * k, np.uint8))
        w.release()
        it = MS.Item(mp4, "Escena.mp4", key="video", source=mp4, video=True)
        out = MS.publish(self.drive, self.cfg, "render", mp4, "Escena", [it], days=30)
        self.assertEqual(out["uploaded"], 1)
        up = next(f for f in self.drive.files.values() if not f.get("folder"))
        self.assertEqual(up["name"], "Escena.mp4")
        with open(mp4, "rb") as f:
            self.assertNotEqual(up["data"], f.read())                     # nunca el original
        got = os.path.join(self.tmp, "subido.mp4")
        with open(got, "wb") as f:
            f.write(up["data"])
        cap = cv2.VideoCapture(got)
        ok, a = cap.read()
        n = 1
        while cap.read()[0]:
            n += 1
        cap.release()
        self.assertTrue(ok)
        self.assertLessEqual(max(a.shape[:2]), 2048)
        self.assertGreater(int(a.std()), 0)                                # la marca rompe el color liso
        self.assertEqual(n, 10)
        row = next(r for r in SC.rows(self.cfg) if r["origin"] == "render")
        self.assertEqual(row["status"]["days_left"], 30)              # la caducidad elegida

if __name__ == "__main__":
    unittest.main()

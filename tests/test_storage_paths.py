"""D-437: abrir en el otro equipo y que salgan las fotos. No basta con que el archivo llegue igual: cada módulo y
espacio lo abre con su cargador de verdad en el equipo B, con las fotos en otra letra y en otro usuario, y tiene que
encontrarlas. Sin red (Drive falso), sin los datos de David, y sin reescribir el archivo al leer."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import cloud_mode as CM  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import mirror as MR  # noqa: E402
from storage import originals as ORIG  # noqa: E402
from storage import paths as SP  # noqa: E402
from tests.test_storage_mirror import Base, write  # noqa: E402

# como las escribió el equipo A: fotos en otra letra y la carpeta de otro usuario
A_SESSION = r"E:\Fotos\Boda Ana"
A_FOLDER = r"E:\Producto\Camisetas"
A_WORK = r"C:\Users\Ana\PhootFlow"
A_CFG = r"C:\Users\Ana\AppData\Roaming\PhootFlow"


def png(p):
    return write(p, b"\x89PNG\r\n\x1a\n" + b"0" * 32)


class EveryLoader(unittest.TestCase):
    """Cada documento guardado en A se abre en B con su cargador real y encuentra sus fotos."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "B", "Roaming", "PhootFlow")
        self.home = os.path.join(self.tmp, "B", "Users", "Luis")
        self.sess = os.path.join(self.home, "PhootFlow", "Boda Ana")
        self.folder = os.path.join(self.home, "PhootFlow", "Camisetas")
        env = {"USERPROFILE": self.home, "APPDATA": os.path.dirname(self.cfg)}     # este es el equipo B
        self.old_env = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        os.makedirs(self.cfg)
        cfg = SC.default_config()
        MR.add_session(cfg, self.sess, "Boda Ana")
        MR.add_folder(cfg, self.folder, "Camisetas")
        SC.save(self.cfg, cfg)
        SP.remember(self.cfg, [{"machine": "PC-A", "sessions": {"Boda Ana": A_SESSION},
                                "folders": {"Camisetas": A_FOLDER}, "work_folder": A_WORK, "cfg_dir": A_CFG}])
        # lo que hay en B (llegó por el espejo, mismos bytes)
        self.photo = png(os.path.join(self.sess, "DSC0001.jpg"))
        self.capa = png(os.path.join(self.sess, ".phootflow", "edits", "capas", "logo.png"))
        self.shirt = png(os.path.join(self.folder, "Originales", "Camiseta", "frente.jpg"))
        self.res = png(os.path.join(self.cfg, "vectores", "recursos", "foto.png"))
        self.art = png(os.path.join(self.cfg, "fashion", "recursos", "arte.png"))
        self.doc_ref = png(os.path.join(self.home, "Documents", "referencia.png"))   # solo «otro usuario»

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def a(self, *parts):
        """Ruta de A (Windows) para lo que en B está en `parts`."""
        return "\\".join(parts)

    def save_json(self, path, d):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
        with open(path, "rb") as f:
            return f.read()

    def same(self, path, before):
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before, "leer no reescribe el archivo")

    # ---------------------------------------------------------------- módulos
    def test_events_session_and_edits_layers(self):
        import edits_engine as EE
        from workspaces import photo_sessions as PS
        s = PS.clean({"folder": A_SESSION})
        self.assertEqual(os.path.normcase(s["folder"]), os.path.normcase(self.sess))
        doc = {"layers": [{"kind": "image", "path": A_SESSION + r"\.phootflow\edits\capas\logo.png",
                           "link": {"orig": A_SESSION + r"\DSC0001.jpg", "sha": ""}}], "base": None}
        p = EE.doc_path(self.sess, self.photo)
        before = self.save_json(p, doc)
        d = EE.load(self.sess, self.photo)
        lay = d["layers"][0]
        self.assertTrue(os.path.isfile(lay["path"]), lay["path"])
        self.assertTrue(os.path.isfile(lay["link"]["orig"]))
        import edits_smart as ES
        self.assertNotEqual(ES.state(lay), "missing")
        self.same(p, before)

    def test_flow_library_and_document(self):
        import flow_assets as FA
        import flow_store as FS
        rec = FA.asset_record(self.photo, "events", "photo")
        rec["path"] = A_SESSION + r"\DSC0001.jpg"
        lib = os.path.join(self.cfg, "flow", "biblioteca.json")
        before = self.save_json(lib, {"assets": {rec["id"]: rec}})
        got = FA.Library(self.cfg).assets[rec["id"]]
        self.assertTrue(os.path.isfile(got["path"]), got["path"])
        self.same(lib, before)
        import flow_model as FM
        d = FM.new_document("Álbum")
        d["pages"][0]["elements"].append({"type": "image", "src": A_SESSION + r"\DSC0001.jpg", "x": 0, "y": 0,
                                          "w": 10, "h": 10})
        p = os.path.join(self.cfg, "flow", "documentos", "album.pfflow")
        before = self.save_json(p, d)
        el = [e for e in FS.read(p)["pages"][0]["elements"] if e.get("type") == "image"][0]
        self.assertTrue(os.path.isfile(el["src"]), el["src"])
        self.same(p, before)

    def test_flow_gallery_and_video_document(self):
        """Una galería de Flow y un documento con vídeo y tipografía, guardados en A, abiertos en B."""
        import cv2
        import numpy as np
        import flow_assets as FA
        import flow_media as FMD
        import flow_model as FM
        import flow_share as FSH
        import flow_store as FS
        clip = os.path.join(self.sess, "baile.mp4")
        w = cv2.VideoWriter(clip, cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
        for i in range(12):
            w.write(np.full((48, 64, 3), i * 20, np.uint8))
        w.release()
        font = os.path.join(self.sess, "letra.ttf")
        shutil.copyfile(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf"), font)
        recs = {}
        for path, kind in ((self.photo, "photo"), (clip, "video"), (font, "font")):
            r = FA.asset_record(path, "events", kind)
            r["path"] = A_SESSION + "\\" + os.path.basename(path)          # como la apuntó A
            recs[r["id"]] = r
        lib = os.path.join(self.cfg, "flow", "biblioteca.json")
        before = self.save_json(lib, {"assets": recs})
        got = list(FA.Library(self.cfg).assets.values())
        items = FSH.gallery_items(got, self.cfg)                        # la galería que se sube
        self.assertEqual([os.path.normcase(i["src"]) for i in items], [os.path.normcase(self.photo)])
        self.same(lib, before)
        vid = [r for r in recs.values() if r["kind"] == "video"][0]
        fnt = [r for r in recs.values() if r["kind"] == "font"][0]
        d = FM.new_document("Vídeo de la boda")
        d["assets"] = {vid["id"]: vid, fnt["id"]: fnt}
        d["fonts"] = {"Arial": fnt["id"]}
        d["pages"][0]["elements"].append({"id": "v1", "type": "image", "asset": vid["id"], "path": A_CFG + r"\flow\carteles\x.png",
                                          "video": dict(FMD.VIDEO_DEFAULTS, t=0.2), "x": 0, "y": 0, "w": 64, "h": 48})
        p = os.path.join(self.cfg, "flow", "documentos", "video.pfflow")
        before = self.save_json(p, d)
        doc = FS.read(p)
        el = [e for e in doc["pages"][0]["elements"] if FMD.is_video(e)][0]
        self.assertTrue(os.path.isfile(FMD.video_path(doc, el)), FMD.video_path(doc, el))
        self.assertEqual(FMD.refresh_posters(doc), 1)                  # el cartel se rehace en B
        self.assertTrue(os.path.isfile(el["path"]) and el["path"].startswith(self.cfg), el["path"])
        self.assertFalse([n for n in FMD.notices(doc) if "falta" in str(n).lower()])
        self.assertTrue(os.path.isfile(doc["assets"][fnt["id"]]["path"]))   # la tipografía, también
        self.same(p, before)

    def test_graphics_vector_fashion(self):
        import graphics_engine as G
        d = G.new_design(100, 100)
        d["elements"].append({"type": "image", "src": A_CFG + r"\vectores\recursos\foto.png", "x": 0, "y": 0,
                              "w": 10, "h": 10})
        p = os.path.join(self.cfg, "diseños", "cartel.json")
        before = self.save_json(p, d)
        src = [e for e in G.load(p)["elements"] if e.get("type") == "image"][0]["src"]
        self.assertTrue(os.path.isfile(src), src)
        self.same(p, before)
        import vector_model as VM
        v = VM.new_document()
        v["root"]["children"][0]["children"].append({"type": "image", "id": "i1", "href": A_CFG + r"\vectores\recursos\foto.png",
                                             "x": 0, "y": 0, "w": 10, "h": 10})
        p = os.path.join(self.cfg, "vectores", "logo.pfvector")
        before = self.save_json(p, v)
        node = VM.load(p)["root"]["children"][0]["children"][0]
        self.assertTrue(os.path.isfile(node["href"]), node["href"])
        self.same(p, before)
        import fashion_doc as FD
        f = FD.new_project("Camiseta")
        f["layers_test"] = [{"type": "image", "src": A_CFG + r"\fashion\recursos\arte.png",
                             "orig": A_FOLDER + r"\Originales\Camiseta\frente.jpg"}]
        p = os.path.join(self.cfg, "fashion", "proyectos", "c.pffashion")
        before = self.save_json(p, f)
        lay = FD.read(p)["layers_test"][0]
        self.assertTrue(os.path.isfile(lay["src"]) and os.path.isfile(lay["orig"]), lay)
        self.same(p, before)

    # ---------------------------------------------------------------- espacios
    def test_product_space(self):
        from product import model as PM
        from product import store as PST
        d = PM.new_project("Camisetas", folder=self.folder)
        p = PM.add_product(d, "Camiseta")
        PM.import_photos(d, p["id"], [self.shirt], copy_files=False)
        raw = json.loads(json.dumps(d))
        raw["folder"] = A_FOLDER
        for rec in raw["assets"].values():
            rec["path"] = A_FOLDER + "\\" + rec["rel"].replace("/", "\\")
        path = PST.STORE.path_of(self.cfg, d["id"])
        before = self.save_json(path, raw)
        got = PST.STORE.load(self.cfg, d["id"])
        self.assertEqual(os.path.normcase(got["folder"]), os.path.normcase(self.folder))
        im = got["products"][0]["images"][0]
        self.assertTrue(os.path.isfile(PM.image_path(got, im)))
        self.same(path, before)

    def test_spaces_with_linked_sessions(self):
        from nightlife import model as NM
        from nightlife import store as NS
        d = NM.new_event("Fiesta")
        d["sessions"].append({"id": "s1", "folder": A_SESSION})
        path = NS.STORE.path_of(self.cfg, d["id"])
        before = self.save_json(path, d)
        got = NS.STORE.load(self.cfg, d["id"])
        self.assertEqual(os.path.normcase(got["sessions"][0]["folder"]), os.path.normcase(self.sess))
        self.same(path, before)

    def test_tattoo_and_another_user(self):
        from tattoo import model as TM
        from tattoo import store as TS
        d = TM.new_project("Brazo")
        d["refs_test"] = [{"path": r"C:\Users\Ana\Documents\referencia.png"}]   # carpeta de otro usuario
        path = os.path.join(self.cfg, "tattoo", "proyectos", d["id"], "proyecto.pftattoo")
        before = self.save_json(path, d)
        got = TS.read(path)
        self.assertTrue(os.path.isfile(got["refs_test"][0]["path"]))
        self.same(path, before)

    def test_studio_and_events_lut(self):
        import luts as L
        import studio_engine as SE
        cube = write(os.path.join(self.cfg, "luts", "_comunes", "calido.cube"),
                     "LUT_3D_SIZE 2\n" + "0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n")
        p = SE.settings_file(self.sess, self.photo)
        before = self.save_json(p, {"lut": A_CFG + r"\luts\_comunes\calido.cube", "lut_strength": 80})
        s = SE.load(self.sess, self.photo)
        self.assertEqual(L.load(s["lut"])["size"], 2)              # el LUT de A, en B
        self.assertTrue(os.path.isfile(cube))
        self.same(p, before)

    def test_unknown_stays_as_it_was(self):
        self.assertEqual(SP.find(r"Q:\nada\x.jpg", self.cfg), r"Q:\nada\x.jpg")
        self.assertEqual(SP.find(self.photo, self.cfg), self.photo)


class TwoPCs(Base):
    """La cadena entera: A sincroniza un proyecto de PRODUCT con su carpeta de fotos y una sesión enlazada; B baja todo,
    aprende las rutas de A y lo abre con el cargador real."""

    def test_product_and_session_open_on_b(self):
        from nightlife import store as NS
        from product import model as PM
        from product import store as PST
        for k in ("A", "B"):
            cfg = SC.load(self.pc[k])
            ORIG.set_cloud(cfg, True, "drive")                   # aceptó subir originales
            SC.save(self.pc[k], cfg)
        fotos = os.path.join(self.tmp, "A", "Discos", "E", "Producto")
        shirt = png(os.path.join(fotos, "Originales", "Camiseta", "frente.jpg"))
        d = PM.new_project("Camisetas", folder=fotos)
        p = PM.add_product(d, "Camiseta")
        PM.import_photos(d, p["id"], [shirt], copy_files=False)
        PST.STORE.save(self.pc["A"], d)
        sess = os.path.join(self.tmp, "A", "Discos", "E", "Boda Ana")
        png(os.path.join(sess, "DSC0001.jpg"))
        write(os.path.join(sess, ".phootflow", "revision.json"), "{}")
        from nightlife import model as NM
        ev = NM.new_event("Fiesta")
        ev["sessions"].append({"id": "s1", "folder": sess})
        NS.STORE.save(self.pc["A"], ev)
        self.assertTrue(self.sync("A").ok)
        CM.publish_machine(self.pc["A"], self.prov(), "PC-A")
        os.rename(os.path.join(self.tmp, "A", "Discos"), os.path.join(self.tmp, "A", "fuera"))   # en B no existe
        self.assertTrue(self.sync("B").ok)
        self.assertEqual(CM.learn(self.pc["B"], self.prov(), "PC-B"), 1)
        old = os.environ.get("APPDATA")
        os.environ["APPDATA"] = os.path.dirname(self.pc["B"])               # se abre en B
        self.addCleanup(lambda: os.environ.__setitem__("APPDATA", old) if old else os.environ.pop("APPDATA", None))
        got = PST.STORE.load(self.pc["B"], d["id"])
        self.assertTrue(got["folder"].startswith(os.path.join(self.tmp, "B")), got["folder"])
        self.assertTrue(os.path.isfile(PM.image_path(got, got["products"][0]["images"][0])))
        s = NS.STORE.load(self.pc["B"], ev["id"])["sessions"][0]["folder"]
        self.assertTrue(s.startswith(os.path.join(self.tmp, "B")), s)
        self.assertTrue(os.path.isfile(os.path.join(s, "DSC0001.jpg")))


if __name__ == "__main__":
    unittest.main()

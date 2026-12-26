"""D-437, la prueba de cierre: dos equipos (dos carpetas de datos y dos carpetas de trabajo) con una sola nube simulada.
Se crea en A, se abre en B, se cambia en B, vuelve a A, en cada módulo y espacio; también con la red cortada a mitad,
la nube llena, el permiso retirado, un conflicto (se quedan los dos), lo quitado en un lado, las bases de datos, el
análisis sin caras y liberar sitio. Sin red: el Drive falso de S3. Nada de los datos de David."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import config as SC  # noqa: E402
from storage import home as H  # noqa: E402
from storage import mirror as MR  # noqa: E402
from storage import setup as SU  # noqa: E402
from storage.providers.base import Account  # noqa: E402
from storage.providers.gdrive import GoogleDriveProvider  # noqa: E402
from tests.test_storage_gdrive import FakeDrive  # noqa: E402


def write(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return p


def read(p):
    with open(p, "rb") as f:
        return f.read()


class BigDrive(FakeDrive):
    free = 10 ** 9

    def quota(self):
        return {"limit": str(self.free + 250), "usage": "250"}


class Cut:
    """Proveedor que se corta (sin red) tras `n` llamadas."""

    def __init__(self, prov, n):
        self.p, self.n = prov, n

    def __getattr__(self, name):
        f = getattr(self.p, name)

        def call(*a, **k):
            self.n -= 1
            if self.n < 0:
                raise OSError("sin red")
            return f(*a, **k)
        return call


# qué se escribe en cada área para probarla: (área, ruta relativa al cfg_dir, contenido)
def module_files():
    out = [("graphics", "diseños/cartel.json", '{"pages": []}'),
           ("work:diseños", "diseños/recortes/logo.png", b"PNG1"),
           ("vector", "vectores/logo.pfvector", "<vector/>"),
           ("work:vectores", "vectores/recursos/foto.jpg", b"JPG1"),
           ("flow", "flow/documentos/album.pfflow", '{"pages": 1}'),
           ("work:flow", "flow/biblioteca.json", "{}"),
           ("fashion", "fashion/proyectos/camiseta.pffashion", "{}"),
           ("work:fashion", "fashion/recursos/arte.png", b"ART"),
           ("tattoo", "tattoo/proyectos/t1/proyecto.pftattoo", "{}"),
           ("work:estilos", "estilos/boda.json", "{}"),
           ("work:presets_studio", "presets_studio/calido.json", "{}"),
           ("work:luts", "luts/_comunes/a.cube", "LUT"),
           ("work:pinceles", "pinceles/tinta.json", "{}"),
           ("work:academy", "academy/tutoriales/mio.json", "{}"),
           ("work:workspaces", "workspaces/perfiles/p.json", "{}"),
           ("work:edits_capas", "edits_capas/c.json", "{}"),
           ("ajustes", "ajustes.json", '{"history": {}}')]
    for root in H.SPACES + MR.OTHER_STORES:
        out.append((root, f"{root}/proyectos/p1/proyecto.x", "{}"))
        out.append((f"{root}:versiones", f"{root}/versiones/p1/v1.x", "{}"))
    out.append(("work:marcas", "marcas/paquetes/kit.zip", b"ZIP"))
    out.append(("work:dtf", "dtf/recetas/r.json", "{}"))
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.drive = BigDrive()
        self.pc = {}
        for k in ("A", "B"):
            cfg_dir = os.path.join(self.tmp, k, "Roaming", "PhootFlow")
            cfg = SC.default_config()
            cfg["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Mi Drive", "root": ""})
            SU.set_work_folder(cfg, os.path.join(self.tmp, k, "Usuario", "PhootFlow"))
            os.makedirs(cfg_dir)
            SC.save(cfg_dir, cfg)
            self.pc[k] = cfg_dir

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def prov(self):
        return GoogleDriveProvider(Account("drive", "gdrive", root="root"), drive=self.drive)

    def sync(self, k, prov=None, **kw):
        m = MR.Mirror(self.pc[k], prov or self.prov(), machine=f"PC-{k}", **kw)
        try:
            return m.sync()
        finally:
            m.close()

    def p(self, k, rel):
        return os.path.join(self.pc[k], *rel.split("/"))

    def cloud(self):
        return {f["name"]: self.drive.data.get(f["id"]) for f in self.drive.files.values() if f["id"] in self.drive.data
                and not f.get("trashed")}



class Mirror(Base):
    # ---------------------------------------------------------------- A → B → A, en cada módulo y espacio
    def test_round_trip_every_module_and_space(self):
        files = module_files()
        keys = {a.key for a in MR.areas(self.pc["A"])}
        for area, rel, data in files:
            self.assertIn(area, keys, area)
            write(self.p("A", rel), data)
        r = self.sync("A")
        self.assertTrue(r.ok, r.message)
        self.assertEqual(len(r.up), len(files))
        r = self.sync("B")                                         # abrir en B
        self.assertEqual(len(r.down), len(files), r.down)
        for _a, rel, data in files:
            self.assertEqual(read(self.p("B", rel)), data if isinstance(data, bytes) else data.encode(), rel)
        for _a, rel, _d in files:                                  # cambiar en B
            write(self.p("B", rel), b"cambiado en B " + rel.encode())
        self.assertEqual(len(self.sync("B").up), len(files))
        r = self.sync("A")                                         # volver a A
        self.assertEqual(len(r.down), len(files))
        for _a, rel, _d in files:
            self.assertEqual(read(self.p("A", rel)), b"cambiado en B " + rel.encode(), rel)
        self.assertFalse(self.sync("A").up or self.sync("B").down)  # ya iguales: nada más que hacer
        prev = os.path.join(self.pc["A"], "almacenamiento", "anteriores")
        self.assertTrue(os.path.isdir(prev))                       # lo de A de antes, apartado, no borrado

    def test_hook_layout_is_the_same(self):
        """La copia de seguridad al guardar y el espejo usan el mismo sitio: no se sube dos veces."""
        a = {x.key: x.remote for x in MR.areas(self.pc["A"])}
        self.assertEqual(a["graphics"], "PhootFlow/graphics")
        self.assertEqual(a["dtf"], "PhootFlow/dtf")
        self.assertEqual(a["sports"], "PhootFlow/Privado/sports")

    def test_personal_spaces_respect_the_switch(self):
        cfg = SC.load(self.pc["A"])
        SU.set_personal_cloud(cfg, False)
        SC.save(self.pc["A"], cfg)
        keys = {x.key for x in MR.areas(self.pc["A"])}
        self.assertFalse(keys & {"sports", "celebration", "portrait", "work:sports"})

    # ---------------------------------------------------------------- sesiones y caras
    def test_session_travels_without_faces(self):
        sess = os.path.join(self.tmp, "A", "Fotos", "Boda Ana")
        write(os.path.join(sess, "Entrega", "Color", "a.jpg"), b"JPG")
        write(os.path.join(sess, "DSC0001.ARW"), b"RAW")
        an = {"photos": [{"n": "DSC0001", "ev": 0.3, "people": {"e": "vectores"}}]}
        write(os.path.join(sess, ".phootflow", "analisis.json"), json.dumps(an))
        write(os.path.join(sess, ".phootflow", "revision.json"), "{}")
        write(os.path.join(sess, ".phootflow", "studio", "DSC0001.json"), "{}")
        write(os.path.join(sess, ".phootflow", "personas.json"), "{}")
        write(os.path.join(sess, ".phootflow", "caras", "x.bin"), b"vec")
        write(os.path.join(sess, "Descartadas", "b.jpg"), b"no")
        cfg = SC.load(self.pc["A"])
        MR.add_session(cfg, sess)
        SC.save(self.pc["A"], cfg)
        self.sync("A")
        names = self.cloud()
        self.assertNotIn("personas.json", names)
        self.assertNotIn("x.bin", names)
        self.assertNotIn("b.jpg", names)
        self.assertNotIn("DSC0001.ARW", names)                     # originales: solo si se aceptaron
        self.assertNotIn(b"vectores", names["analisis.json"])     # el análisis sube sin las caras
        self.sync("B")
        b_sess = os.path.join(self.tmp, "B", "Usuario", "PhootFlow", "Boda Ana")
        self.assertEqual(read(os.path.join(b_sess, "Entrega", "Color", "a.jpg")), b"JPG")
        self.assertTrue(os.path.isfile(os.path.join(b_sess, ".phootflow", "studio", "DSC0001.json")))
        self.assertEqual(json.loads(read(os.path.join(b_sess, ".phootflow", "analisis.json")))["photos"][0]["ev"], 0.3)
        self.assertFalse(self.sync("A").up)                        # el análisis con caras de A no vuelve a subir
        self.assertFalse(self.sync("B").up)

    # ---------------------------------------------------------------- conflictos y lo quitado
    def test_conflict_keeps_both(self):
        p = "diseños/cartel.json"
        write(self.p("A", p), "1")
        self.sync("A")
        self.sync("B")
        write(self.p("A", p), "de A")
        write(self.p("B", p), "de B")
        self.sync("A")
        r = self.sync("B")
        self.assertEqual(len(r.conflicts), 1)
        self.assertEqual(read(self.p("B", p)), b"de B")
        side = r.conflicts[0][2]
        self.assertEqual(read(side), b"de A")
        self.assertIn(b"de B", self.cloud().values())             # lo de B también está en la nube, al lado
        m = MR.Mirror(self.pc["B"], self.prov(), machine="PC-B")
        try:
            self.assertEqual(len(m.conflicts()), 1)
            m.resolve(m.conflicts()[0]["remote"], "mine")
            self.assertEqual(m.conflicts(), [])
        finally:
            m.close()
        self.sync("A")
        self.assertEqual(read(self.p("A", p)), b"de B")

    def test_removed_on_one_pc_is_set_aside_on_the_other(self):
        p = "dtf/proyectos/j1/proyecto.pfdtf"
        write(self.p("A", p), "{}")
        self.sync("A")
        self.sync("B")
        os.remove(self.p("A", p))
        r = self.sync("A")
        self.assertEqual(len(r.aside), 1)
        trashed = [f for f in self.drive.files.values() if f["name"] == "proyecto.pfdtf" and not f.get("trashed")]
        self.assertEqual(len(trashed), 1)                         # en «Papelera de PhootFlow», no borrado
        self.sync("B")
        self.assertFalse(os.path.exists(self.p("B", p)))
        kept = [os.path.join(d, f) for d, _x, fs in os.walk(os.path.join(self.pc["B"], "almacenamiento", "anteriores"))
                for f in fs]
        self.assertEqual(len(kept), 1)

    # ---------------------------------------------------------------- red cortada, cuenta llena, permiso retirado
    def test_cut_halfway_then_resume(self):
        files = module_files()
        for _a, rel, data in files:
            write(self.p("A", rel), data)
        r = self.sync("A", prov=Cut(self.prov(), 40))
        self.assertEqual(r.stopped, "offline")
        self.assertIn("Sin conexión", r.message)
        self.assertGreater(len(r.up), 0)
        r2 = self.sync("A")
        self.assertTrue(r2.ok)
        self.assertEqual(len(r.up) + len(r2.up), len(files))
        r3 = self.sync("B", prov=Cut(self.prov(), 30))
        self.assertEqual(r3.stopped, "offline")
        self.sync("B")
        for _a, rel, data in files:
            self.assertEqual(read(self.p("B", rel)), data if isinstance(data, bytes) else data.encode(), rel)
        leftovers = [f for d, _x, fs in os.walk(os.path.join(self.tmp, "B")) for f in fs if f.endswith(".part")]
        self.assertEqual(leftovers, [])

    def test_full_account_and_revoked(self):
        write(self.p("A", "diseños/cartel.json"), "x" * 100)
        self.drive.free = 10
        r = self.sync("A")
        self.assertEqual(r.stopped, "full")
        self.assertIn("llena", r.message)
        self.assertTrue(os.path.isfile(self.p("A", "diseños/cartel.json")))

        class Revoked(Exception):
            code = 401
        prov = self.prov()

        def boom(*a, **k):
            raise Revoked("Google Drive no está conectado")
        prov.list = prov.stat = boom
        r = self.sync("A", prov=prov)
        self.assertEqual(r.stopped, "revoked")
        self.assertIn("permiso", r.message)

    # ---------------------------------------------------------------- bases de datos
    def test_databases_travel_as_a_coherent_copy(self):
        db = self.p("A", "biblioteca/catalogo.db")
        os.makedirs(os.path.dirname(db))
        c = sqlite3.connect(db)
        c.execute("pragma journal_mode=wal")
        c.execute("create table t (x)")
        c.execute("insert into t values (1)")
        c.commit()                                                # abierta mientras se sube
        self.assertTrue(self.sync("A").ok)
        c.close()
        self.assertFalse(self.sync("A").up)                       # sin cambios no vuelve a subir
        self.sync("B")
        bdb = self.p("B", "biblioteca/catalogo.db")
        self.assertFalse(os.path.exists(bdb))                     # espera a que se abra PhootFlow
        self.assertEqual(MR.apply_pending(self.pc["B"]), [bdb])
        self.assertEqual(sqlite3.connect(bdb).execute("select x from t").fetchall(), [(1,)])
        self.assertFalse(self.sync("B").up)

    # ---------------------------------------------------------------- liberar sitio
    def test_damaged_database_is_left_alone(self):
        bad = write(self.p("A", "dtf/proyectos/j1/datos.db"), b"esto no es una base de datos")
        write(self.p("A", "diseños/cartel.json"), "bien")
        r = self.sync("A")
        self.assertTrue(r.ok, r.message)                          # lo demás sube
        self.assertEqual([rel for _k, rel in r.damaged], ["j1/datos.db"])
        self.assertNotIn("datos.db", {k for k in self.cloud()})
        self.assertEqual(read(bad), b"esto no es una base de datos")   # ni se toca

    def test_free_space_and_bring_back(self):
        p = self.p("A", "vectores/recursos/foto.jpg")
        write(p, b"JPG")
        self.sync("A")
        bin_ = os.path.join(self.tmp, "Papelera")
        os.makedirs(bin_)
        m = MR.Mirror(self.pc["A"], self.prov(), machine="PC-A")
        try:
            plan = m.free_plan([p])
            self.assertEqual(len(plan), 1)
            done = m.free(plan, lambda ps: [shutil.move(x, bin_) for x in ps])
            self.assertEqual(done, [p])
            self.assertFalse(m.sync().down)                       # liberado: no vuelve a bajar solo
            self.assertTrue(m.bring(p))
            self.assertEqual(read(p), b"JPG")
        finally:
            m.close()


class FromLibrary(Base):
    """D-437: las pantallas de la nube de LIBRARY (estado, Conflicto, Liberar espacio) con el modo Nube, por el mismo
    contrato que la cola (`storage.status`, `storage.conflicts`)."""

    def setUp(self):
        super().setUp()
        from storage import cloud_mode as CM
        from storage import mirror_status as MS
        for k in ("A", "B"):
            CM.enable(self.pc[k], "drive")
        MS.make_provider = lambda acc: self.prov()
        self.addCleanup(setattr, MS, "make_provider", None)
        self.bin = os.path.join(self.tmp, "Papelera")
        os.makedirs(self.bin)
        import storage.providers.local as LP
        old = LP._default_trash
        LP._default_trash = lambda ps: [shutil.move(x, os.path.join(self.bin, os.path.basename(x))) for x in ps]
        self.addCleanup(setattr, LP, "_default_trash", old)

    def sync(self, k, prov=None, **kw):
        return super().sync(k, prov, account="drive", **kw)        # la cuenta del modo Nube, como `cloud_mode.Loop`

    def storage(self, k):
        from storage import status as ST
        return ST.Storage.for_cfg(self.pc[k])

    def test_states_and_free_then_bring(self):
        from library import cloud as LC
        p = self.p("A", "vectores/recursos/foto.jpg")
        write(p, b"JPG")
        self.assertTrue(LC.active(self.pc["A"]))                   # LIBRARY enseña la nube en modo Nube
        st = self.storage("A")
        self.assertEqual(st.status(p).state, "upload")              # aún no ha subido
        self.sync("A")
        fs = st.status(p)
        self.assertEqual(fs.state, "both")
        self.assertTrue(fs.can("free_local"))
        est = st.estimate("free_local", [p])
        self.assertEqual((est.n, est.bytes), (1, 3))
        jid = st.request("free_local", [p], screen=True)
        self.assertEqual(st.job(jid)["state"], "done")
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(os.path.join(self.bin, "foto.jpg")))   # a la Papelera, no borrado
        self.assertEqual(st.status(p).state, "cloud")
        self.assertFalse(self.sync("A").down)                       # no vuelve solo
        jid = st.request("bring_local", [p], screen=True)
        self.assertEqual(st.job(jid)["state"], "done")
        self.assertEqual(read(p), b"JPG")

    def test_originals_and_databases_stay(self):
        st = self.storage("A")
        db = self.p("A", "dtf/proyectos/j1/datos.db")
        import sqlite3
        c = sqlite3.connect(db) if os.makedirs(os.path.dirname(db), exist_ok=True) is None else None
        c.execute("create table t (x)")
        c.commit()
        c.close()
        self.sync("A")
        self.assertIsNotNone(st.status(db).actions["free_local"])

    def test_conflict_page(self):
        from storage import conflicts as CF
        p = "diseños/cartel.json"
        write(self.p("A", p), "1")
        self.sync("A")
        self.sync("B")
        write(self.p("A", p), "de A")
        write(self.p("B", p), "de B")
        self.sync("A")
        self.sync("B")
        st = self.storage("B")
        fs = st.status(self.p("B", p))
        self.assertEqual(fs.state, "conflict")
        self.assertIsNotNone(fs.actions["free_local"])
        c = CF.info(st.queue, fs.file_ref)
        self.assertEqual(read(c.local.path), b"de B")
        self.assertEqual(read(CF.cloud_copy(st.queue, fs.file_ref)), b"de A")
        CF.resolve(st.queue, fs.file_ref, CF.CLOUD)                 # me quedo con la de la nube
        self.assertEqual(read(self.p("B", p)), b"de A")
        self.assertIsNone(CF.info(st.queue, fs.file_ref))
        prev = os.path.join(self.pc["B"], "almacenamiento", "anteriores")
        self.assertTrue(any(b"de B" == read(os.path.join(d, f)) for d, _s, fs_ in os.walk(prev) for f in fs_))
        self.assertEqual(st.status(self.p("B", p)).state, "both")

    def test_conflict_keep_both(self):
        from storage import conflicts as CF
        p = "diseños/cartel.json"
        write(self.p("A", p), "1")
        self.sync("A")
        self.sync("B")
        write(self.p("A", p), "de A")
        write(self.p("B", p), "de B")
        self.sync("A")
        r = self.sync("B")
        side = r.conflicts[0][2]
        st = self.storage("B")
        out = CF.resolve(st.queue, st.status(self.p("B", p)).file_ref, CF.BOTH)
        self.assertIn(side, out["both"])
        self.assertEqual(read(side), b"de A")                       # las dos se quedan
        self.assertEqual(read(self.p("B", p)), b"de B")
        self.sync("A")
        self.assertEqual(read(self.p("A", p)), b"de B")             # lo de aquí vale en los dos


class CloudMode(Base):
    def test_estimate_before_switching_on(self):
        from storage import cloud_mode as CM
        write(self.p("A", "diseños/cartel.json"), "x" * 1000)
        sess = os.path.join(self.tmp, "A", "Fotos", "Boda")
        write(os.path.join(sess, "Entrega", "Color", "a.jpg"), b"J" * 2000)
        write(os.path.join(sess, "DSC0001.ARW"), b"R" * 5000)
        cfg = SC.load(self.pc["A"])
        MR.add_session(cfg, sess)
        SC.save(self.pc["A"], cfg)
        e = CM.estimate(self.pc["A"], self.prov())
        self.assertEqual(e.groups["originales"], (1, 5000))
        self.assertEqual(e.groups["entregas"], (1, 2000))
        self.assertEqual(e.bytes, 8000)
        self.assertTrue(e.fits)
        self.assertIn("GB por subir", e.text())
        self.assertEqual(CM.estimate(self.pc["A"], originals=False).bytes, 3000)
        self.drive.free = 10
        self.assertIn("no cabe", CM.estimate(self.pc["A"], self.prov()).text())

    def test_originals_only_with_their_text(self):
        from storage import cloud_mode as CM
        cfg = CM.enable(self.pc["A"], "drive")
        self.assertTrue(CM.is_on(cfg))
        self.assertFalse(CM.originals_accepted(cfg))
        self.assertFalse(any(a.originals for a in MR.areas(self.pc["A"]) if a.kind == "session"))
        cfg = CM.enable(self.pc["A"], "drive", originals=True)
        self.assertTrue(CM.originals_accepted(cfg))

    def test_missing_on_the_other_pc_and_paths(self):
        from storage import cloud_mode as CM
        prov = self.prov()
        CM.publish_machine(self.pc["A"], prov)
        here = CM.inventory(self.pc["B"])
        other = dict(CM.inventory(self.pc["A"]), machine="PC-A", fonts=["RaraDeVerdad.ttf"], models=["x.onnx"])
        m = CM.missing(here, [other])
        self.assertEqual(m["fonts"], [("RaraDeVerdad.ttf", "PC-A")])
        self.assertTrue(any("Fuentes" in t for t in CM.missing_text(m)))
        self.assertEqual(len(CM.machines(prov)), 1)                # el inventario, en la nube, sin nada privado
        inv = CM.machines(prov)[0]
        self.assertFalse({"faces", "token", "license", "password"} & set(inv))
        cfg = SC.load(self.pc["B"])
        MR.add_session(cfg, os.path.join(self.tmp, "B", "Usuario", "PhootFlow", "Boda"), "Boda")
        other["sessions"] = {"Boda": r"D:\Fotos\2026\Boda"}
        self.assertEqual(CM.localize(r"D:\Fotos\2026\Boda\Entrega\a.jpg", cfg, [other]),
                         os.path.join(self.tmp, "B", "Usuario", "PhootFlow", "Boda", "Entrega", "a.jpg"))
        self.assertEqual(CM.localize(r"E:\otra\cosa.jpg", cfg, [other]), r"E:\otra\cosa.jpg")


class OtherPC(Base):
    """D-438: un equipo nuevo con la misma nube reconoce el trabajo y pregunta; nunca mezcla sin preguntar."""

    def test_nothing_there(self):
        from storage import other_pc as OP
        self.assertIsNone(OP.detect(self.prov()))

    def test_continue_with_this_work(self):
        from storage import other_pc as OP
        write(self.p("A", "diseños/cartel.json"), "de A")
        self.sync("A")
        OP.put_manifest(self.prov(), machine="PC-A")
        f = OP.detect(self.prov())
        self.assertEqual(f.machines, ["PC-A"])
        self.assertIn("graphics", f.content)
        self.assertIn("PC-A", f.text())
        self.assertNotIn("cartel", json.dumps(OP.read(self.prov())))     # el cartel no lleva nombres de archivo
        write(self.p("B", "diseños/cartel.json"), "de B")                 # B ya tenía uno distinto
        OP.join(self.pc["B"], "drive", f)
        self.assertTrue(OP.asked(SC.load(self.pc["B"])))
        r = self.sync("B")
        self.assertEqual(len(r.conflicts), 1)                            # se quedan los dos
        self.assertEqual(read(self.p("B", "diseños/cartel.json")), b"de B")
        self.assertEqual(read(r.conflicts[0][2]), b"de A")

    def test_start_apart(self):
        from storage import other_pc as OP
        write(self.p("A", "diseños/cartel.json"), "de A")
        self.sync("A")
        write(self.p("B", "diseños/otro.json"), "de B")
        name = OP.apart(self.pc["B"], "drive", self.prov(), machine="PC-B")
        self.assertEqual(name, "PhootFlow · PC-B")
        cfg = SC.load(self.pc["B"])
        SU.set_mode(cfg, "cloud", "drive")                               # cambiar luego el modo no lo pierde
        SC.save(self.pc["B"], cfg)
        self.assertEqual(MR.root_of(SC.load(self.pc["B"])), "PhootFlow · PC-B")
        self.sync("B")
        self.assertFalse(os.path.exists(self.p("B", "diseños/cartel.json")))   # lo de A no se ha mezclado
        self.assertEqual(self.drive_names("PhootFlow", "graphics"), ["cartel.json"])
        self.assertEqual(self.drive_names("PhootFlow · PC-B", "graphics"), ["otro.json"])

    def test_legacy_folder_without_manifest(self):
        from storage import other_pc as OP
        write(self.p("A", "diseños/cartel.json"), "de A")
        self.sync("A")
        f = OP.detect(self.prov())
        self.assertTrue(f.legacy)
        self.assertIn("graphics", f.content)

    def test_account_hint_never_carries_secrets(self):
        from storage import other_pc as OP

        class Acc:
            profile = {"cloud": {"provider": "gdrive", "hint": OP.mask_email("david@gmail.com"), "token": "X"}}
        h = OP.hint_from_account(Acc())
        self.assertEqual(h, {"provider": "gdrive", "hint": "d•••@gmail.com", "folder": "PhootFlow"})
        self.assertIsNone(OP.hint_from_account(object()))

    def drive_names(self, *path):
        parent = "root"
        for n in path:
            parent = next(f["id"] for f in self.drive.files.values() if f["name"] == n and parent in f["parents"])
        return sorted(f["name"] for f in self.drive.files.values() if parent in f["parents"] and not f.get("trashed")
                      and f["id"] in self.drive.data)


if __name__ == "__main__":
    unittest.main()

"""LIBRARY · «Mis modelos 3D» (D-244, fase 1): leer, ficha, licencia, vistas y recorrido. Archivos sintéticos."""
from __future__ import annotations

import json
import os
import shutil
import struct
import tempfile
import time
import unittest
import zipfile

import numpy as np

from tests import _qt_env  # noqa: F401  (offscreen)
from library import catalog as C
from library import models3d as M

CUBE_V = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
CUBE_T = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                   [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]], np.int64)


def cube_scene(size_mm=100.0, tex=False):
    from render3d import scene as SC
    sc = SC.new_scene()
    mats = {}
    if tex:
        from PIL import Image
        import io
        b = io.BytesIO()
        Image.new("RGB", (64, 32), (200, 10, 10)).save(b, "PNG")
        mats = {"base": SC.add_texture(sc, b.getvalue(), "image/png", "rojo")}
    mid = SC.add_material(sc, SC.material(name="Rojo", color="#C00000", maps=mats))
    from library import models3d as M          # un punto por esquina con su normal: aristas vivas, como exportan
    q, n, t, _uv = M.crease_normals(CUBE_V * size_mm, CUBE_T)
    SC.add_object(sc, SC.prim(q, t, n, mat=mid), "Cubo")
    return sc


def write_glb(path, **kw):
    from render3d import scene_glb as SG
    SG.export(path, cube_scene(**kw), "Cubo")


def write_gltf(folder, name="cubo", bin_uri=None, **kw):
    """El GLB partido en .gltf + .bin."""
    from render3d import glb as GLB
    from render3d import scene_glb as SG
    data = SG.glb_bytes(cube_scene(**kw), "Cubo")
    gl, binary = GLB.read(data)
    with open(os.path.join(folder, name + ".bin"), "wb") as f:
        f.write(binary)
    gl["buffers"] = [{"byteLength": len(binary), "uri": bin_uri or (name + ".bin")}]
    gl["asset"]["copyright"] = "Ana Pérez 2026"
    p = os.path.join(folder, name + ".gltf")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(gl, f)
    return p


def write_stl_binary(path, v=CUBE_V, t=CUBE_T):
    with open(path, "wb") as f:
        f.write(b"\0" * 80 + struct.pack("<I", len(t)))
        for tri in t:
            f.write(struct.pack("<3f", 0, 0, 0))
            for i in tri:
                f.write(struct.pack("<3f", *v[i]))
            f.write(b"\0\0")


def write_stl_ascii(path, v=CUBE_V, t=CUBE_T):
    with open(path, "w") as f:
        f.write("solid c\n")
        for tri in t:
            f.write(" facet normal 0 0 0\n  outer loop\n")
            for i in tri:
                f.write("   vertex %g %g %g\n" % tuple(v[i]))
            f.write("  endloop\n endfacet\n")
        f.write("endsolid c\n")


def write_ply(path, binary=False, faces=True):
    head = ["ply", "format %s 1.0" % ("binary_little_endian" if binary else "ascii"), "comment author Luis",
            "comment license CC0", "element vertex 8", "property float x", "property float y", "property float z"]
    if faces:
        head += ["element face 12", "property list uchar int vertex_indices"]
    head.append("end_header")
    with open(path, "wb") as f:
        f.write(("\n".join(head) + "\n").encode())
        if binary:
            f.write(CUBE_V.astype("<f4").tobytes())
            if faces:
                for t in CUBE_T:
                    f.write(struct.pack("<B3i", 3, *t))
        else:
            for p in CUBE_V:
                f.write(("%g %g %g\n" % tuple(p)).encode())
            if faces:
                for t in CUBE_T:
                    f.write(("3 %d %d %d\n" % tuple(t)).encode())


def write_3mf(path, unit="centimeter", evil_name=None):
    ns = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
    vs = "".join('<vertex x="%g" y="%g" z="%g"/>' % tuple(p) for p in CUBE_V * 2)
    ts = "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(t) for t in CUBE_T)
    model = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="{unit}" xmlns="{ns}">'
             '<metadata name="Designer">Marta</metadata><metadata name="LicenseTerms">CC BY 4.0</metadata>'
             f'<resources><basematerials id="9"><base name="r" displaycolor="#FF0000"/></basematerials>'
             f'<object id="1" type="model"><mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>'
             '<object id="2" type="model"><components><component objectid="1" transform="1 0 0 0 1 0 0 0 1 10 0 0"/>'
             '</components></object></resources>'
             '<build><item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 0 5"/></build></model>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="r0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)
        if evil_name:
            z.writestr(evil_name, "x")


STEP = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('pieza'),'2;1');
FILE_NAME('tapa.step','2026-01-01T00:00:00',('Ana Pérez'),('Taller'),'X','SolidWorks 2024','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));
ENDSEC;
DATA;
#1=MANIFOLD_SOLID_BREP('',#2);
#3=ADVANCED_FACE('',(#4),#5,.T.);
#6=ADVANCED_FACE('',(#4),#5,.T.);
#10=( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );
#11=( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) );
ENDSEC;
END-ISO-10303-21;
"""


def iges_text(unit_flag=2):
    def rec(text, sec, n):
        return f"{text:<72}{sec}{n:>7}\n"
    g = (f"1H,,1H;,4HTapa,8Htapa.igs,9HSolidWork,4H2024,32,38,6,308,15,4HTapa,1.,{unit_flag},2HMM,1,"
         f"0.01,15H20260101.000000,1E-08,100.,3HAna,6HTaller,11,0;")
    lines = [rec("Pieza de prueba", "S", 1)]
    for i in range(0, len(g), 72):
        lines.append(rec(g[i:i + 72], "G", i // 72 + 1))
    lines += [rec("     186       1       0       0       0       0       0       000000000", "D", 1),
              rec("     186       0       0       1       0                               0", "D", 2),
              rec("186,1,1,1;", "P", 1), rec("S      1G      2D      2P      1", "T", 1)]
    return "".join(lines)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.dir = os.path.join(self.tmp, "modelos")
        os.makedirs(self.dir)
        self.cat = C.Catalog(C.default_path(self.cfg), adapters=[])

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, name):
        return os.path.join(self.dir, name)


class TestRead(Base):
    def test_glb_con_metros(self):
        write_glb(self.p("cubo.glb"), size_mm=120, tex=True)
        m, sc = M.read(self.p("cubo.glb"), want_scene=True)
        self.assertEqual(m["error"], "")
        self.assertEqual((m["kind"], m["format"], m["units"]), ("mesh", "GLB", "mm"))
        np.testing.assert_allclose(m["size_mm"], [120, 120, 120], atol=1e-3)
        self.assertEqual(m["tris"], 12)
        self.assertTrue(m["closed"])
        self.assertEqual(m["materials"], 1)
        self.assertEqual(m["textures"], [{"name": "rojo", "w": 64, "h": 32}])
        self.assertIsNotNone(sc)

    def test_coincide_con_render(self):
        """La ficha mide lo mismo que la importación de RENDER (`model_import.probe`)."""
        from render3d import model_import as MI
        write_glb(self.p("c.glb"), size_mm=37.5)
        m, _ = M.read(self.p("c.glb"))
        info = MI.probe(self.p("c.glb"))
        np.testing.assert_allclose(m["size_mm"], info["size"], atol=1e-6)
        self.assertEqual(m["tris"], info["tris"])

    def test_gltf_con_su_bin(self):
        p = write_gltf(self.dir)
        m, _ = M.read(p)
        self.assertEqual(m["error"], "")
        self.assertEqual((m["format"], m["tris"]), ("glTF", 12))
        np.testing.assert_allclose(m["size_mm"], [100, 100, 100], atol=1e-3)
        self.assertEqual(m["declared"]["copyright"], "Ana Pérez 2026")

    def test_gltf_no_sale_de_su_carpeta(self):
        sub = os.path.join(self.dir, "sub")
        os.makedirs(sub)
        write_gltf(self.dir, "fuera")                       # el .bin queda una carpeta más arriba
        p = write_gltf(sub, "dentro", bin_uri="../fuera.bin")
        m, _ = M.read(p)
        self.assertTrue(m["error"])                          # sin búfer no hay malla
        p2 = write_gltf(sub, "red", bin_uri="https://ejemplo.com/a.bin")
        m2, _ = M.read(p2)
        self.assertTrue(m2["error"])

    def test_obj_sin_unidades_y_mtl_fuera(self):
        os.makedirs(os.path.join(self.tmp, "otro"), exist_ok=True)
        with open(os.path.join(self.tmp, "otro", "m.mtl"), "w") as f:
            f.write("newmtl a\nKd 1 0 0\n")
        with open(self.p("c.obj"), "w") as f:
            f.write("mtllib ../otro/m.mtl\n" + "".join("v %g %g %g\n" % tuple(v) for v in CUBE_V)
                    + "".join("f %d %d %d\n" % tuple(t + 1) for t in CUBE_T))
        m, _ = M.read(self.p("c.obj"))
        self.assertEqual(m["error"], "")
        self.assertIsNone(m["units"])
        self.assertIsNone(m["size_mm"])
        self.assertEqual(M.units_text(m), "sin unidades")
        self.assertIn("(sin unidades)", M.size_text(m))
        self.assertTrue(any("materiales" in n for n in m["notes"]))
        self.assertTrue(m["closed"])

    def test_stl_binario_y_texto(self):
        write_stl_binary(self.p("b.stl"))
        write_stl_ascii(self.p("a.stl"))
        for n in ("b.stl", "a.stl"):
            m, sc = M.read(self.p(n), want_scene=True)
            self.assertEqual(m["error"], "", n)
            self.assertEqual((m["tris"], m["closed"], m["units"]), (12, True, None))
            np.testing.assert_allclose(m["size"], [1, 1, 1])

    def test_stl_abierto(self):
        write_stl_binary(self.p("o.stl"), t=CUBE_T[:-1])
        self.assertFalse(M.read(self.p("o.stl"))[0]["closed"])

    def test_ply(self):
        write_ply(self.p("a.ply"))
        write_ply(self.p("b.ply"), binary=True)
        for n in ("a.ply", "b.ply"):
            m, _ = M.read(self.p(n))
            self.assertEqual(m["error"], "", n)
            self.assertEqual((m["tris"], m["closed"]), (12, True))
            self.assertIn("CC0", m["declared"]["note"])
        write_ply(self.p("nube.ply"), faces=False)
        self.assertIn("nube de puntos", M.read(self.p("nube.ply"))[0]["error"])

    def test_3mf_unidades_y_transformaciones(self):
        write_3mf(self.p("c.3mf"))
        m, _ = M.read(self.p("c.3mf"))
        self.assertEqual(m["error"], "")
        self.assertEqual((m["units"], m["units_file"]), ("mm", "cm"))
        np.testing.assert_allclose(m["size_mm"], [20, 20, 20], atol=1e-6)     # cubo de 2 cm
        self.assertEqual(m["declared"], {"author": "Marta", "license": "CC BY 4.0"})
        self.assertEqual(m["materials"], 1)

    def test_3mf_con_rutas_fuera(self):
        write_3mf(self.p("e.3mf"), evil_name="../../fuera.txt")
        self.assertIn("rutas", M.read(self.p("e.3mf"))[0]["error"])

    def test_step_e_iges_sin_motor(self):
        with open(self.p("t.step"), "w", encoding="utf-8") as f:
            f.write(STEP)
        with open(self.p("t.igs"), "w") as f:
            f.write(iges_text())
        with open(self.p("i.igs"), "w") as f:
            f.write(iges_text(1))
        m, _ = M.read(self.p("t.step"))
        self.assertEqual((m["error"], m["kind"], m["units"]), ("", "solid", "mm"))
        self.assertEqual(m["declared"], {"author": "Ana Pérez", "tool": "SolidWorks 2024"})
        self.assertEqual(m["solid"]["declared"]["solids"], 1)
        self.assertEqual(m["solid"]["declared"]["faces"], 2)
        self.assertIsNone(m["size"])                           # sin el motor no se miden: no se inventa
        self.assertTrue(any("motor de sólidos" in n for n in m["notes"]))
        g, _ = M.read(self.p("t.igs"))
        self.assertEqual((g["error"], g["units"]), ("", "mm"))
        self.assertEqual(g["declared"]["author"], "Ana")
        self.assertEqual(g["solid"]["declared"]["solids"], 1)
        self.assertEqual(M.read(self.p("i.igs"))[0]["units"], "in")

    def test_pfform(self):
        with open(self.p("p.pfform"), "w", encoding="utf-8") as f:
            json.dump({"format": "phootflow-form", "version": 2, "units": "mm", "name": "Placa",
                       "params": {"a": {"value": 1}}, "parts": [{"params": {"b": {"value": 2}}}]}, f)
        m, _ = M.read(self.p("p.pfform"))
        self.assertEqual((m["error"], m["kind"], m["units"], m["solid"]["params"]), ("", "solid", "mm", 2))

    def test_rotos_y_prohibidos_no_tumban_nada(self):
        cases = {"roto.glb": b"glTF\x02\x00\x00\x00garbage", "roto.stl": b"no soy nada" * 10,
                 "roto.3mf": b"PK\x03\x04roto", "roto.ply": b"ply\nformat ascii 1.0\nelement vertex 3\n",
                 "roto.gltf": b"{no json", "roto.step": b"hola", "roto.igs": b"x" * 100,
                 "x.fbx": b"FBX", "x.scad": b"cube(10);", "x.py": b"import os"}
        for n, data in cases.items():
            with open(self.p(n), "wb") as f:
                f.write(data)
            m, sc = M.read(self.p(n), want_scene=True)
            self.assertTrue(m["error"], n)
            self.assertIsNone(sc, n)
        self.assertIn("no se ejecuta", M.read(self.p("x.scad"))[0]["error"])
        self.assertIn("No se abre", M.read(self.p("x.fbx"))[0]["error"])

    def test_tope_de_tamano(self):
        write_stl_binary(self.p("g.stl"))
        old = M.MAX_BYTES
        M.MAX_BYTES = 100
        try:
            self.assertIn("como mucho", M.read(self.p("g.stl"))[0]["error"])
        finally:
            M.MAX_BYTES = old

    def test_tope_de_triangulos(self):
        write_stl_binary(self.p("g.stl"))
        old = M.MAX_TRIS
        M.MAX_TRIS = 5
        try:
            self.assertIn("triángulos", M.read(self.p("g.stl"))[0]["error"])
        finally:
            M.MAX_TRIS = old


class TestCatalog(Base):
    def fill(self):
        write_glb(self.p("silla.glb"))
        write_stl_binary(self.p("pieza.stl"))
        with open(self.p("tapa.step"), "w", encoding="utf-8") as f:
            f.write(STEP)
        with open(self.p("x.fbx"), "wb") as f:
            f.write(b"FBX")
        with open(self.p("notas.txt"), "w") as f:
            f.write("no es 3D")
        M.add_folder(self.cfg, self.dir)

    def test_recorrer_y_no_releer(self):
        self.fill()
        before = {n: os.path.getmtime(self.p(n)) for n in os.listdir(self.dir)}
        r = M.scan(self.cat, self.cfg)
        self.assertEqual((r["read"], r["failed"]), (4, 1))
        self.assertEqual(len(M.models(self.cat)), 4)
        self.assertEqual(M.scan(self.cat, self.cfg)["read"], 0)          # al volver a abrir no se releen
        self.assertEqual(before, {n: os.path.getmtime(self.p(n)) for n in os.listdir(self.dir)})
        time.sleep(0.01)
        write_stl_binary(self.p("pieza.stl"), v=CUBE_V * 2)
        os.utime(self.p("pieza.stl"), (time.time() + 5, time.time() + 5))
        self.assertEqual(M.scan(self.cat, self.cfg)["read"], 1)

    def test_dos_vistas(self):
        self.fill()
        M.scan(self.cat, self.cfg)
        forms = [a["name"] for a in M.models(self.cat, "forms")]
        sculpt = [a["name"] for a in M.models(self.cat, "sculpt")]
        self.assertEqual(forms, ["tapa.step"])
        self.assertEqual(sculpt, ["pieza.stl", "silla.glb"])
        self.assertEqual(self.cat.asset(C.asset_id(self.p("tapa.step")))["type"], M.SOLID_TYPE)

    def test_licencia_desconocida_no_se_comparte(self):
        self.fill()
        M.scan(self.cat, self.cfg)
        aid = C.asset_id(self.p("silla.glb"))
        a = self.cat.asset(aid)
        self.assertEqual((a["perms"]["share"], a["perms"]["portal"]), (False, False))
        st = M.share_state(a)
        self.assertFalse(st["ok"])
        self.assertIn("solo uso privado", st["why"])
        pv = self.cat.privacy(aid)
        self.assertTrue(pv["blocked"])
        self.assertIn(M.UNKNOWN_WHY, pv["reasons"])
        M.set_rights(self.cat, aid, "cc-by", author="Ana", url="https://ejemplo.com/silla")
        a = self.cat.asset(aid)
        self.assertTrue(a["perms"]["share"])
        self.assertFalse(self.cat.privacy(aid)["blocked"])
        self.assertIn("Ana", M.share_state(a)["credit"])
        M.set_rights(self.cat, aid, "cc-by-nc")
        self.assertIn(M.NC_WHY, self.cat.privacy(aid)["reasons"])
        with self.assertRaises(ValueError):
            M.set_rights(self.cat, aid, "cc0", url="javascript:alert(1)")

    def test_licencia_y_unidades_sobreviven_a_releer(self):
        self.fill()
        M.scan(self.cat, self.cfg)
        aid = C.asset_id(self.p("pieza.stl"))
        M.set_rights(self.cat, aid, "own")
        M.set_units(self.cat, aid, "cm")
        self.assertEqual(self.cat.asset(aid)["meta"]["m3d"]["size_mm"], [10.0, 10.0, 10.0])
        os.utime(self.p("pieza.stl"), (time.time() + 9, time.time() + 9))
        M.scan(self.cat, self.cfg)
        a = self.cat.asset(aid)
        self.assertEqual(M.rights_of(a)["license"], "own")
        self.assertTrue(a["perms"]["share"])
        self.assertEqual((a["meta"]["m3d"]["units"], a["meta"]["m3d"]["size_mm"]), ("cm", [10.0, 10.0, 10.0]))

    def test_compartir_lo_deja_fuera(self):
        """`collab.shares` (sin tocarlo): fuera por carpeta y también elegido a mano."""
        self.fill()
        M.scan(self.cat, self.cfg)
        from collab.core import Collab
        from collab.store import Store
        from storage import registry as RG
        reg = RG.Registry(RG.default_path(self.cfg))
        co = Collab(Store.for_cfg(self.cfg), self.cat, reg, self.cfg)
        aid = C.asset_id(self.p("silla.glb"))
        sp = co.spaces.create("session", "Prueba")
        sh = co.shares.create(sp["id"], "review", "asset", {"assets": [aid]})
        plan = co.shares.plan(sh["id"])
        self.assertEqual(plan["items"], [])
        self.assertIn(M.UNKNOWN_WHY, plan["excluded"][0]["reason"])
        co.shares.publish(sh["id"])
        self.assertEqual(co.shares.items(sh["id"]), [])
        M.set_rights(self.cat, aid, "cc0")
        self.assertEqual([i["asset_id"] for i in co.shares.plan(sh["id"])["items"]], [aid])
        reg.close()

    def test_quitar_no_borra(self):
        self.fill()
        M.scan(self.cat, self.cfg)
        files = sorted(os.listdir(self.dir))
        M.remove_folder(self.cfg, self.dir, self.cat)
        self.assertEqual(M.models(self.cat), [])
        self.assertEqual(sorted(os.listdir(self.dir)), files)
        self.assertEqual(M.folders(self.cfg), [])

    def test_abrir_en_su_modulo(self):
        from library import link as LK
        self.fill()
        M.scan(self.cat, self.cfg)
        self.assertEqual(LK.open_target(self.cat, C.asset_id(self.p("silla.glb"))).env, "render")
        self.assertEqual(LK.open_target(self.cat, C.asset_id(self.p("tapa.step"))).env, "forms")
        self.assertEqual(LK.open_target(self.cat, C.asset_id(self.p("pieza.stl"))).kind, "system")


class FakeEngine:
    """El motor de sólidos de FORMS, de mentira: `wait` s por archivo (cortables con `cancel`), 3 cuerpos y uno roto."""

    def __init__(self, wait=0.0):
        self.wait, self.calls, self.closed = wait, [], False
        self.dir = tempfile.mkdtemp()

    def call(self, op, data=None, seconds=None, progress=None, cancel=None):
        from forms.engine import EngineError
        self.calls.append((op, data.get("path")))
        end = time.monotonic() + self.wait
        while time.monotonic() < end:
            if cancel is not None and cancel.is_set():
                raise EngineError("cancelled")
            time.sleep(0.01)
        import hashlib
        d = tempfile.mkdtemp(dir=self.dir)
        if op == "rebuild":                     # la malla como la escribe `occt_ops.mesh`: un cubo por cuerpo
            refs, at = {}, 0
            with open(os.path.join(d, "ref.bin"), "wb") as f:
                for k in range(len(data["steps"])):
                    pos = (CUBE_V * 10 + [15 * k, 0, 0]).astype("<f4").tobytes()
                    raw = pos + np.zeros_like(CUBE_V).astype("<f4").tobytes() + CUBE_T.astype("<u4").tobytes()
                    f.write(raw)
                    refs[f"r{k}"] = {"faces": [{"at": at, "nodes": 8, "tris": 12}], "file": "ref.bin", "tris": 12}
                    at += len(raw)
            return {"refs": refs, "dir": d, "body": None, "failed": []}
        faces = [{"area": 1.0}] * 6
        body = {"name": "", "bbox": [[0, 0, 0], [40, 30, 10]], "valid": True, "volume": 12000.0, "faces": faces,
                "area": 3400.0, "free": 0, "tol": 0.0}
        bodies = [body, dict(body, bbox=[[50, 0, 0], [60, 10, 10]]), dict(body, valid=False, free=2, volume=None)]
        for i, b in enumerate(bodies):
            with open(os.path.join(d, f"{i}.brep"), "wb") as f:
                f.write(b"brep %d" % i)
            b["file"], b["sha256"] = f"{i}.brep", hashlib.sha256(b"brep %d" % i).hexdigest()
        return {"unit": "MM", "bodies": bodies, "dir": d}

    def close(self):
        self.closed = True


class TestSolids(Base):
    def fill(self, n=2):
        for k in range(n):
            with open(self.p(f"pieza{k}.step"), "w", encoding="utf-8") as f:
                f.write(STEP.replace("Ana", f"Ana{k}"))
        write_stl_binary(self.p("malla.stl"))
        M.add_folder(self.cfg, self.dir)

    def test_se_miden_despues_de_las_mallas(self):
        self.fill()
        eng = FakeEngine()
        seen = []
        r = M.scan(self.cat, self.cfg, engine=eng, measure_progress=lambda i, n, name: seen.append((i, n)))
        self.assertEqual((r["read"], r["measured"]), (3, 2))
        self.assertEqual(seen, [(0, 2), (1, 2)])
        m = next(a for a in M.models(self.cat) if a["name"] == "pieza0.step")["meta"]["m3d"]
        self.assertEqual((m["units"], m["size"], m["parts"]), ("mm", [60.0, 30.0, 10.0], 3))
        self.assertIsNone(m["closed"])                                   # 2 de 3: ni «sí» ni «no»
        self.assertEqual((m["solid"]["bodies"], m["solid"]["valid"]), (3, 2))
        self.assertFalse(any("elige cuál entra" in n or "Medidas y comprobación" in n for n in m["notes"]))
        self.assertEqual(M.scan(self.cat, self.cfg, engine=eng)["measured"], 0)   # medido: no se repite
        self.assertEqual([op for op, _ in eng.calls].count("import"), 2)

    def test_mientras_tanto_lo_dice(self):
        self.fill(1)
        stop = __import__("threading").Event()
        stop.set()                                                       # parado antes de medir
        M.scan(self.cat, self.cfg, engine=FakeEngine(), stop=stop)
        m = next(a for a in M.models(self.cat) if a["name"] == "pieza0.step")["meta"]["m3d"]
        self.assertIn(M.WAITING, m["notes"])
        self.assertFalse(m["solid"]["engine"])
        self.assertEqual(len(M.to_measure(self.cat)), 1)                 # queda pendiente

    def test_tope_de_tiempo(self):
        self.fill(1)
        eng = FakeEngine(wait=60)
        t = time.monotonic()
        M.scan(self.cat, self.cfg, engine=eng, seconds=0.2)
        self.assertLess(time.monotonic() - t, 30)
        m = next(a for a in M.models(self.cat) if a["name"] == "pieza0.step")["meta"]["m3d"]
        self.assertTrue(m["solid"]["timeout"])
        self.assertTrue(any("se ha dejado sin medir" in n for n in m["notes"]))
        self.assertEqual(M.to_measure(self.cat), [])                     # no se reintenta solo en cada lectura

    def test_parar_a_medias(self):
        import threading
        self.fill(2)
        eng, stop = FakeEngine(wait=60), threading.Event()

        def halt():
            while not eng.calls:                                         # con el primero ya empezado
                time.sleep(0.01)
            stop.set()
        threading.Thread(target=halt, daemon=True).start()
        t = time.monotonic()
        r = M.scan(self.cat, self.cfg, engine=eng, stop=stop)
        self.assertLess(time.monotonic() - t, 30)
        self.assertEqual((r["measured"], len(eng.calls)), (0, 1))          # ni la malla del que se paró
        self.assertEqual(len(M.to_measure(self.cat)), 2)                 # la próxima vez, otra vez

    def test_miniatura_de_cada_cuerpo(self):
        self.fill(1)
        scenes = []
        M.scan(self.cat, self.cfg, engine=FakeEngine(), thumb=lambda sc: scenes.append(sc))
        self.assertEqual(len(scenes), 2)                                   # el STL al leer; el STEP al medir
        tris = sum(len(p["tri"]) for me in scenes[1]["meshes"].values() for p in me["prims"])
        self.assertEqual(tris, 36)                                         # los 3 cuerpos, sin unirlos

    def test_pieza_de_forms(self):
        doc = {"format": "phootflow-form", "parts": [{"id": "p1", "name": "Placa", "params": {}, "features": [],
                                                      "sources": []}], "params": {}}
        with open(self.p("placa.pfform"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        M.add_folder(self.cfg, self.dir)
        M.scan(self.cat, self.cfg)
        m = M.models(self.cat)[0]["meta"]["m3d"]
        self.assertIn(M.PF_NOTE, m["notes"])                               # sin motor: lo dice
        self.assertEqual([a["name"] for a in M.to_measure(self.cat)], ["placa.pfform"])

    def test_sin_motor_sigue_igual(self):
        self.fill(1)
        M.scan(self.cat, self.cfg)
        m = next(a for a in M.models(self.cat) if a["name"] == "pieza0.step")["meta"]["m3d"]
        self.assertIn(M.NO_ENGINE, m["notes"])


class TestModuleDocs(unittest.TestCase):
    """Figuras de SCULPT y piezas de FORMS que ya cataloga su módulo: ficha, miniatura y licencia propia."""

    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        import vector_model as VM
        from sculpt import doc as SDOC
        from sculpt import source as SSRC
        from sculpt import store as SST
        from tests import sculpt_drawing as SD
        draw = VM.new_document(400, 400, "d")
        draw["root"]["children"] = [SD.layer("Base", VM.ellipse(200, 200, 120, 120, SD.fill("#88AA22")))]
        vp = os.path.join(self.tmp, "d.pfvector")
        VM.save(draw, vp)
        doc, tex = SDOC.from_drawing(SSRC.read(vp))
        doc["detail"] = 3.0
        self.fig = SST.save(self.cfg, SDOC.Model(doc, tex))
        from library import adapters as AD
        self.cat = C.Catalog(C.default_path(self.cfg), adapters=AD.default_adapters(self.cfg))
        self.cat.refresh()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_figura_con_ficha_y_miniatura(self):
        a = next(a for a in self.cat.find(types=["model3d.figure"]))
        self.assertEqual((a["module"], a["type"]), ("sculpt", "model3d.figure"))
        scenes = []
        r = M.scan(self.cat, self.cfg, thumb=lambda sc: scenes.append(sc))
        self.assertEqual(r["read"], 1)
        a = self.cat.asset(a["id"])
        m = a["meta"]["m3d"]
        self.assertEqual((m["format"], m["kind"], m["units"], m["error"]), ("PhootFlow SCULPT", "mesh", "mm", ""))
        self.assertGreater(m["tris"], 100)
        self.assertEqual(len(scenes), 1)
        self.assertEqual((a["module"], a["type"]), ("sculpt", "model3d.figure"))    # sigue siendo de SCULPT
        self.assertTrue(a["perms"]["share"])                                        # hecha aquí: propia
        self.assertEqual(M.rights_of(a)["license"], "own")
        self.assertEqual([x["id"] for x in M.models(self.cat, "sculpt")], [a["id"]])
        from library import link as LK
        self.assertEqual(LK.open_target(self.cat, a["id"]).env, "sculpt")
        self.cat.refresh()                                                          # el módulo vuelve a leer
        self.assertIn("m3d", self.cat.asset(a["id"])["meta"])
        self.assertEqual(M.scan(self.cat, self.cfg)["read"], 0)                     # y no se relee

    def test_ensamblaje_de_forms(self):
        from forms import assembly as FA
        from forms import doc as FD
        from forms import store as FS
        part = FD.new_form("Placa")
        FS.STORE.save(self.cfg, part)
        asm = FA.new("Mesa")                     # escrito como lo deja `add_form` (sin el motor de sólidos)
        asm["parts"].append({"id": "p1", "name": "Placa", "color": "#888888", "material": "",
                             "link": {"kind": "form", "id": part["id"], "name": "Placa", "sig": "0" * 64}})
        FA.add_copy(asm, "p1")
        FA.add_copy(asm, "p1")                                                      # dos copias de la misma pieza
        FA.STORE.save(self.cfg, asm)
        self.cat.refresh()
        a = next(a for a in self.cat.find(types=["model3d.assembly"]))
        self.assertEqual(a["module"], "forms")
        self.assertEqual((a["meta"]["parts"], a["meta"]["copies"]), (1, 2))
        from library import link as LK
        self.assertEqual(LK.open_target(self.cat, a["id"]).env, "forms")
        uses = {x["path"] for x in self.cat.usage(a["ref"])["uses"]}                # la pieza enlazada se usa en él
        self.assertIn(os.path.normcase(FS.STORE.path_of(self.cfg, part["id"])), {os.path.normcase(u) for u in uses})
        M.scan(self.cat, self.cfg)
        m = self.cat.asset(a["id"])["meta"]["m3d"]
        self.assertTrue(m["assembly"])
        self.assertIn(M.ASSEMBLY_NOTE, m["notes"])
        self.assertNotIn(a["id"], [x["id"] for x in M.to_measure(self.cat)])      # sin receta propia: no se mide

    def test_pieza_de_forms_del_modulo(self):
        from forms import doc as FD
        from forms import store as FS
        doc = FD.new_form("Placa")
        FS.STORE.save(self.cfg, doc)
        self.cat.refresh()
        a = next(a for a in self.cat.find(types=["model3d.part"]))
        M.scan(self.cat, self.cfg)
        m = self.cat.asset(a["id"])["meta"]["m3d"]
        self.assertEqual(m["format"], M.FORMS_FORMAT)
        self.assertIn(M.PF_NOTE, m["notes"])
        self.assertEqual([x["id"] for x in M.models(self.cat, "forms")], [a["id"]])


class TestCrease(unittest.TestCase):
    def test_caja_plana_esfera_suave(self):
        q, n, t, _ = M.crease_normals(CUBE_V, CUBE_T)
        self.assertEqual(len(q), len(CUBE_T) * 3)
        for tri in t:                                                    # cada cara del cubo, plana
            self.assertTrue(np.allclose(n[tri[0]], n[tri[1]]) and np.allclose(n[tri[0]], n[tri[2]]))
        self.assertTrue(np.allclose(np.abs(n).max(axis=1), 1))
        from render3d import scene as SC
        sc = SC.new_scene()
        # icosfera aproximada: un octaedro subdividido tiene ángulos de < 40°: queda suave (normales distintas)
        v = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
        f = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]])
        for _ in range(3):
            mid, nf, vv = {}, [], list(v)
            def m(a, b):
                k = (min(a, b), max(a, b))
                if k not in mid:
                    p = (vv[a] + vv[b]) / 2
                    vv.append(p / np.linalg.norm(p)); mid[k] = len(vv) - 1
                return mid[k]
            for a, b, c in f:
                ab, bc, ca = m(a, b), m(b, c), m(c, a)
                nf += [[a, ab, ca], [ab, b, bc], [ca, bc, c], [ab, bc, ca]]
            v, f = np.array(vv), np.array(nf)
        q, n, t, _ = M.crease_normals(v, f)
        self.assertTrue(np.allclose(n, q / np.linalg.norm(q, axis=1, keepdims=True), atol=0.08))


class TestThumbnail(Base):
    def test_miniatura_en_un_hilo(self):
        from PySide6.QtCore import QThread
        from PySide6.QtWidgets import QApplication
        from render3d import gl as RG
        QApplication.instance() or QApplication([])
        write_glb(self.p("silla.glb"))
        write_stl_binary(self.p("pieza.stl"))
        M.add_folder(self.cfg, self.dir)
        surface = RG.offscreen_surface()
        out = {}

        class T(QThread):
            def run(t):
                th = M.make_thumbnailer(surface)
                if th is None:
                    out["skip"] = True
                    return
                out["r"] = M.scan(self.cat, self.cfg, thumb=th)
                th.close()
        t = T()
        t.start()
        t.wait(60_000)
        if out.get("skip"):
            self.skipTest("sin OpenGL 3.3")
        self.assertEqual(out["r"]["read"], 2)
        for a in M.models(self.cat):
            p = M.thumb_path(self.cfg, a)
            self.assertTrue(os.path.isfile(p), a["name"])
            from PySide6.QtGui import QImage
            img = QImage(p)
            self.assertEqual((img.width(), img.height()), (M.THUMB_PX, M.THUMB_PX))


if __name__ == "__main__":
    unittest.main()

"""El lector CAD propio (D-517) con archivos inventados en `xt_maker`."""
import math
import os
import random
import sys
import tempfile
import struct
import unittest
import zlib
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cad_read import brep, cfb, geom, nx, seam, sldprt, solid, solidedge, xt
from cad_read.errors import CadError
from forms import engine as FE
from tests import xt_maker as M


class Base(unittest.TestCase):
    def fails(self, code, fn, *a):
        with self.assertRaises(CadError) as e:
            fn(*a)
        self.assertEqual(e.exception.code, code)


class TestContainer(Base):
    def test_finds_each_shape_once(self):
        a, b = M.box().data(), M.cylinder().data()
        self.assertEqual(sldprt.xt_streams(M.sldprt(a, b, a)), [a, b])

    def test_a_big_shape_comes_in_pieces(self):
        a, b = M.box().data(), M.cylinder().data()
        cut = [a[k:k + 300] for k in range(0, len(a), 300)]
        z = [zlib.compress(q) for q in cut]
        more = b"".join(struct.pack("<II", len(q), len(c)) + c for q, c in zip(cut[1:], z[1:]))
        whole = zlib.compress(b)
        file = M.sldprt() + M.record(b"\0" * 24 + z[0] + more + b"\1" * 16 + struct.pack("<II", len(b), len(whole)) + whole)
        self.assertEqual(sldprt.xt_streams(file), [a, b])

    def test_a_bad_checksum_is_skipped_and_other_files_are_refused(self):
        self.fails("not_sldprt", sldprt.xt_streams, b"hola" + M.record(b"x" * 100, crc=5))
        self.fails("not_sldprt", sldprt.xt_streams, b"")

    def test_an_old_file_opens_too(self):
        a, b = M.box().data(), M.cylinder().data()
        big = b"\0" * 40 + zlib.compress(a) + os.urandom(6000)          # en sectores
        small = b"\0" * 40 + zlib.compress(b)                           # en los pequeños
        file = M.old_sldprt({"Config-0-Partition": big, "Config-0-GhostPartition": small, "Header2": b"x"})
        self.assertEqual(sldprt.xt_streams(file), [a])
        file = M.old_sldprt({"Config-0-Partition": big, "Config-1-Partition": small, "Contents": b""})
        self.assertEqual(sldprt.xt_streams(file), [a, b])
        self.assertEqual([n for n, _ in cfb.streams(file)], ["Config-0-Partition", "Config-1-Partition", "Contents"])
        self.fails("not_sldprt", sldprt.xt_streams, M.old_sldprt({"WordDocument": b"hola" * 20}))

    def test_a_solid_edge_part(self):
        a, b, c = M.box().data(), M.cylinder().data(), M.half_ball().data()
        file = M.old_sldprt({"PSMroots": b"root", "SKETCH.P_B": c, "STREAM10.X_B": b, "STREAM0.X_B": a, "STREAM1.X_B": a, "Cache0": b"x"})
        self.assertEqual(solidedge.xt_streams(file), [a, b])                # por su número, sin repetir y sin los bocetos
        self.fails("not_solidedge", solidedge.xt_streams, M.old_sldprt({"PSMroots": b"root", "Cache0": b"x"}))
        self.fails("not_solidedge", solidedge.xt_streams, M.old_sldprt({"WordDocument": b"hola" * 20, "STREAM0.X_B": a}))
        self.fails("not_solidedge", solidedge.xt_streams, b"hola" * 50)
        with tempfile.TemporaryDirectory() as d:
            for name in ("a.par", "a.PSM"):
                p = os.path.join(d, name)
                with open(p, "wb") as f:
                    f.write(M.old_sldprt({"PSMroots": b"root", "STREAM0.X_B": a}))
                self.assertEqual(len(solid.read_configs(p)), 1)
            with open(p, "wb") as f:
                f.write(M.old_sldprt({"PSMroots": b"root"}))
            self.fails("not_solidedge", solid.read_configs, p)

    def test_an_nx_part(self):
        a, b = M.box().data(), M.cylinder().data()
        file = M.nx_prt(a, b, a)
        self.assertEqual(nx.xt_streams(file), [a, b])
        self.fails("damaged", nx.xt_streams, file[:-40])
        self.fails("no_shape", nx.xt_streams, file.replace(b"UG_PART/UG_PART", b"UG_PART/UG_OTRA"))
        self.fails("not_nx", nx.xt_streams, b"hola" * 50)
        self.fails("assembly", nx.xt_streams, M.nx_prt() + nx.PLACES)           # un conjunto se dice, no parece un archivo roto
        self.fails("no_reader", nx.xt_streams, b"#UGC:2 PART 1 2 3")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.prt")
            with open(p, "wb") as f:
                f.write(M.nx_prt(a))
            self.assertEqual(len(solid.read_configs(p)), 1)
            with open(p, "wb") as f:
                f.write(b"#UGC:2 PART 1 2 3")
            with self.assertRaises(CadError) as e:
                solid.read_configs(p)
            self.assertIn("Creo", str(e.exception))

    def test_a_broken_old_file_never_hangs(self):
        file = M.old_sldprt({"Config-0-Partition": b"\0" * 9000, "Config-1-Partition": b"\0" * 500})
        r = random.Random(4)
        for _ in range(400):
            q = bytearray(file)
            for _ in range(r.randint(1, 6)):
                k = r.randrange(512) if r.random() < .3 else r.randrange(len(q))
                q[k] = r.choice((0, 1, 2, 255, r.randrange(256)))
            q = bytes(q[:r.randrange(len(q))] if r.random() < .3 else q)
            try:
                sldprt.xt_streams(q)
            except CadError:
                pass

    def test_a_bomb_stops_at_the_limit(self):
        bomb = M.record(b"\0" * 3_000_000)
        with mock.patch.object(sldprt, "MAX_STREAM", 1_000_000):
            self.fails("too_big", sldprt.xt_streams, bomb)
        with mock.patch.object(sldprt.Budget.__init__, "__defaults__", (1_000_000,)):
            self.fails("too_big", sldprt.xt_streams, bomb)
        self.fails("not_sldprt", sldprt.xt_streams, M.record(b"\0" * 3_000_000, size=10))   # miente en el tamaño: no es una ficha

    def test_a_cut_shape_says_so(self):
        import zlib
        self.fails("damaged", sldprt.xt_streams, M.record(zlib.compress(M.box().data())[:-40]))


class TestXt(Base):
    def test_reads_every_node(self):
        x = xt.read(M.box().data())
        self.assertEqual((x.version, x.what), ("2800209", "partition"))
        kinds = [n.kind for n in x.nodes.values()]
        self.assertEqual([kinds.count(k) for k in ("FACE", "EDGE", "FIN", "VERTEX", "PLANE")], [6, 12, 24, 8, 6])

    def test_big_indices(self):
        for i in (0, 1, 32766, 32767, 100_000, 5_000_000):
            self.assertEqual(xt.Reader(M.index(i))._index(), i)

    def test_a_newer_schema_is_read_with_what_the_file_says(self):
        """POINT con un campo quitado y otro puesto en medio, y un tipo de nodo que la referencia no tiene."""
        d = M.Xt().data()[:-4]
        point = (b"\x00\x1d\x06" + b"CC" + b"D" + b"I\x03new" + b"\x00\x00" + M.index(0) + b"\x01d" + b"CCC" + b"Z")
        node = M.index(7) + M.value("d", 9) + M.index(0) + M.value("d", 42) + M.index(0) * 2 + M.value("v", (1, 2, 3))
        other = b"\x03\xe7\x01\x05extra\x04cosa" + b"\x01v\x00\x00" + M.index(1) + b"\x01n\x01" + M.value("d", 2) + M.index(8) + M.value("n", 5) * 2
        x = xt.read(d + point + node + other + b"\0\1\0\1")
        self.assertEqual((x.nodes[7]["new"], x.nodes[7]["pvec"], "owner" in x.nodes[7]), (42, (1, 2, 3), False))
        self.assertEqual((x.nodes[8].kind, x.nodes[8]["v"]), ("EXTRA", [5, 5]))

    def test_damage_is_always_a_clear_error(self):
        good = M.cylinder().data()
        for n in range(0, len(good) - 4, 7):
            with self.assertRaises(CadError):
                xt.read(good[:n])
        rng = np.random.default_rng(3)
        for _ in range(400):
            b = bytearray(good)
            for k in rng.integers(100, len(b), 3):
                b[k] = int(rng.integers(256))
            try:
                for s in brep.solids(xt.read(bytes(b))):
                    seam.sew(s)
            except CadError:
                pass

    def test_deltas_are_not_a_shape(self):
        self.fails("unknown", xt.read, M.box().data("(deltas) "))
        self.assertEqual(xt.what(M.box().data("(deltas) ")), "deltas")


class TestLooseText(Base):
    def same(self, a, b):
        self.assertEqual({i: (n.kind, dict(n)) for i, n in a.nodes.items()}, {i: (n.kind, dict(n)) for i, n in b.nodes.items()})

    def test_text_says_the_same_as_binary(self):
        for x in (M.box(), M.cylinder()):
            for width in (80, 33):
                self.same(xt.read(M.text(x, width=width)), xt.read(x.data(what="")))
        self.same(xt.read(M.text(M.box(), schema=b"SCH_1300000_13006", header=False)), xt.read(M.box().data(what="")))

    def test_values_that_are_not_there(self):
        r = xt.TextReader(b"? 1.5 ?? 2 ?TF-3 a\\nb")
        self.assertEqual((r._real(), r._real(), r._vector(3), r._take(""), r._take("")), (xt.NULL, 1.5, (xt.NULL,) * 3, -32764, 2))
        self.assertEqual((r._vector(3), r._flag(), r._flag(), r._take("")), ((xt.NULL,) * 3, True, False, -3))
        r.escapes = True
        self.assertEqual(r._text(3), "a\nb")

    def test_damaged_text_never_breaks_the_program(self):
        good = M.text(M.box())
        for k in range(0, len(good) - 6, 97):
            for bad in (good[:k], good[:k] + b"#" + good[k + 1:], good[:k] + good[k + 7:]):
                try:
                    brep.solids(xt.read(bad))
                except CadError:
                    pass
        for bad in (b"", b"**ABC", b"B\0\0", b"T9999999 x", b"PS"):
            with self.assertRaises(CadError):
                xt.read(bad)


class TestGeometry(Base):
    def test_a_spline_goes_through_its_points(self):
        t = np.linspace(0, 3, 40)
        p = np.column_stack([np.cos(t), np.sin(t), t / 5])
        c = {"type": "bspline", **geom.interpolate(p, t)}
        self.assertLess(np.abs(geom.curve_points(c, t) - p).max(), 1e-12)
        m = (t[1:] + t[:-1]) / 2
        self.assertLess(np.abs(geom.curve_points(c, m) - np.column_stack([np.cos(m), np.sin(m), m / 5])).max(), 1e-5)
        self.assertLess(np.abs(geom.nearest(c, geom.curve_points(c, m)) - m).max(), 1e-6)

    def test_crossing_two_cylinders(self):
        a = {"type": "cylinder", "p": (0, 0, 0), "axis": (0, 0, 1), "x": (1, 0, 0), "r": 5.0}
        b = {"type": "cylinder", "p": (0, 0, 0), "axis": (1, 0, 0), "x": (0, 1, 0), "r": 3.0}
        p = geom.onto_both(a, b, [(4.2, 2.0, 2.2), (4.9, 0.1, 3.1)])
        self.assertLess(max(np.abs(geom.signed(s, p)[0]).max() for s in (a, b)), 1e-9)

    def surface(self, weights=None):
        rng = np.random.default_rng(5)
        x, y = np.meshgrid(np.linspace(0, 10, 6), np.linspace(0, 8, 5), indexing="ij")
        poles = np.stack([x, y, rng.uniform(-1, 1, x.shape)], -1)
        return {"type": "bspline", "udegree": 3, "vdegree": 2, "poles": poles.tolist(), "weights": weights and rng.uniform(0.7, 1.4, x.shape).tolist(),
                "uknots": [0.0, 0.3, 0.6, 1.0], "umults": [4, 1, 1, 4], "vknots": [0.0, 0.5, 0.7, 2.0], "vmults": [3, 1, 1, 3]}

    def test_derivatives_of_free_surfaces(self):
        turned = {"type": "revolution", "p": (1, 0, 0), "axis": (0, 0, 1), "curve": {"type": "circle", "p": (10, 0, 0), "axis": (0, 1, 0), "x": (1, 0, 0), "r": 2.0}}
        uv, h = np.array([[0.2, 0.3], [0.45, 0.6], [0.9, 1.7]]), 1e-4
        for s in (self.surface(), self.surface(True), turned):
            j = geom.jet(s, uv)
            np.testing.assert_allclose(j[0, 0], geom.surface_points(s, uv), atol=1e-12)
            for (a, b), e in (((1, 0), [h, 0]), ((0, 1), [0, h])):
                p, m = geom.jet(s, uv + e), geom.jet(s, uv - e)
                np.testing.assert_allclose(j[a, b], (p[0, 0] - m[0, 0]) / (2 * h), atol=1e-4)
                np.testing.assert_allclose(j[2 * a, 2 * b], (p[a, b] - m[a, b]) / (2 * h), atol=1e-3)
                np.testing.assert_allclose(j[1, 1], (p[b, a] - m[b, a]) / (2 * h), atol=1e-3)

    def test_past_the_edge_a_surface_goes_on_straight(self):
        s = self.surface(True)
        edge = geom.jet(s, np.array([[1.0, 0.7]]))
        out = geom.jet(s, np.array([[1.3, 0.7]]))
        np.testing.assert_allclose(out[0, 0], edge[0, 0] + 0.3 * edge[1, 0], atol=1e-12)
        np.testing.assert_allclose(out[2, 0], 0, atol=1e-12)

    def test_a_longer_surface_is_the_same_one_going_on_straight(self):
        plain = self.surface()
        even = {**plain, "weights": np.outer([1, 1.2, 0.8, 1, 1.1, 0.9], [1, 0.7, 1, 1.3, 1]).tolist()}
        for s in (plain, even):
            more = geom.longer(s, np.array([[-0.2, 0.5], [1.3, 2.4]]))
            uv = np.array([[-0.1, 0.4], [0.4, 0.9], [1.25, 1.0], [0.7, 2.3], [1.2, 2.2]])
            np.testing.assert_allclose(geom.surface_points(more, uv), geom.jet(s, uv)[0, 0], atol=1e-9)
            self.assertEqual(sum(more["umults"]), len(more["poles"]) + 4)
        self.assertIsNone(geom.longer(self.surface(True), np.array([[1.3, 0.5]])))

    def test_the_nearest_point_far_away_and_past_the_edge(self):
        s = self.surface()
        uv = np.array([[0.2, 0.3], [0.5, 1.0], [0.8, 1.9]])
        j = geom.jet(s, uv)
        n = geom.unit(np.cross(j[1, 0], j[0, 1]))
        for far in (1.5, -1.5, 0.0):
            np.testing.assert_allclose(geom.signed(s, j[0, 0] + far * n)[0], far, atol=1e-9)
        flat = {**s, "poles": [[[*p[:2], 0.0] for p in row] for row in s["poles"]]}
        np.testing.assert_allclose(geom.signed(flat, [(10.5, 8.2, 0.4)])[0], [0.4], atol=1e-9)       # el plano sigue

    def test_distance_to_a_turned_profile(self):
        s = {"type": "revolution", "p": (0, 0, 0), "axis": (0, 0, 1), "curve": {"type": "circle", "p": (10, 0, 0), "axis": (0, 1, 0), "x": (1, 0, 0), "r": 2.0}}
        d, _ = geom.signed(s, [(13, 0, 0), (0, 10, 2.5)])
        np.testing.assert_allclose(np.abs(d), (1, 0.5), atol=1e-8)


class TestPart(Base):
    def test_the_seam_joins_both_rings_and_shares_its_vertices(self):
        s = seam.sew(brep.solids(xt.read(M.cylinder().data()))[0])
        side = next(f for f in s["faces"] if f["surface"]["type"] == "cylinder")
        self.assertEqual([len(q) for q in side["loops"]], [4])
        self.assertEqual(len(s["edges"]), 3)
        self.assertTrue(all(e["a"] is not None for e in s["edges"]))

    def test_an_edge_with_one_face_is_refused(self):
        x = M.box()
        i = next(i for i, (k, f) in enumerate(x.nodes, 1) if k == "FIN" and f.get("loop"))
        x.set(i, loop=0)
        self.fails("mismatch", brep.solids, xt.read(x.data()))

    def test_an_unknown_surface_is_refused(self):
        x = M.box()
        i = next(i for i, (k, _) in enumerate(x.nodes, 1) if k == "FACE")
        x.set(i, surface=x.add("PE_SURF", type="E", internal_geom=[]))
        self.fails("unknown", brep.solids, xt.read(x.data()))


@unittest.skipUnless(FE.find(), "sin motor de sólidos")
class TestSolid(Base):
    def open(self, *streams):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pieza.sldprt")
            with open(p, "wb") as f:
                f.write(M.sldprt(*streams))
            out = solid.open_part(p, d)
            self.assertEqual([os.path.isfile(s.get("path", "")) for s in out["solids"]], [s["ok"] for s in out["solids"]])
            return out["solids"]

    def test_box_cylinder_and_half_ball(self):
        a, b, c = self.open(M.box().data(), M.cylinder().data(), M.half_ball().data())
        for s, vol, area, faces in ((a, 6000, 2200, 6), (b, 500 * math.pi, 250 * math.pi, 3), (c, 2000 / 3 * math.pi, 300 * math.pi, 2)):
            self.assertTrue(s["ok"], s)
            self.assertAlmostEqual(s["volume"], vol, delta=1e-4)
            self.assertAlmostEqual(s["area"], area, delta=1e-4)
            self.assertEqual((s["faces"], s["open"]), (faces, 0))

    def test_the_same_shape_twice_is_one_part(self):
        self.assertEqual(len(self.open(M.box().data(), M.box().data().replace(b"2800209 ", b"2800208 ").replace(b"version 2800209", b"version 2800208"))), 1)

    def test_a_part_that_does_not_fit_is_never_given(self):
        x = M.box()
        i = next(i for i, (k, _) in enumerate(x.nodes, 1) if k == "PLANE")
        x.set(i, pvec=(0.005, 0, 0))                   # una cara en otro sitio
        self.assertFalse(self.open(x.data())[0]["ok"])


if __name__ == "__main__":
    unittest.main()

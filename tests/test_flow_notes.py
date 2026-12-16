"""Flow: notas al pie (llamada volada en el texto, notas al pie del marco donde cae, renumerar, Graphics igual)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_model as FM      # noqa: E402
import flow_notes as FN      # noqa: E402
import flow_text as FT       # noqa: E402
import graphics_engine as G  # noqa: E402

LONG = "\n".join(f"Párrafo {i}. " + "Texto de prueba para maquetar en columnas con palabras normales. " * 5
                 for i in range(40))


def _frames(doc, s):
    idx = FT._frame_index(doc)
    return [idx[f][1] for f in s["frames"]]


def _notes_of(doc, fid):
    return [e for pg in doc["pages"] for e in pg["elements"] if e.get("fn_of") == fid and not e.get("fn_rule")]


def _two_frames(text):
    d = FM.new_document("Libro", FM.MULTIPAGE, "Revista A4", pages=2)
    s, f1 = FT.new_story(d, 0, text, 100, 100, 800, 600)
    f2 = FT._new_frame(d, 1, s, 100, 100, 800, 600)
    FT.reflow(d)
    return d, s, f1, f2


class NotesTest(unittest.TestCase):
    def test_add_renumber_remove(self):
        d, s, f1, f2 = _two_frames("Uno dos tres. Cuatro cinco seis.")
        n2 = FN.add_note(d, s["id"], 13, "Segunda")
        n1 = FN.add_note(d, s["id"], 3, "Primera")
        self.assertEqual(FN.notes_list(s), [(1, n1, "Primera"), (2, n2, "Segunda")])
        self.assertEqual(s["text"], "Uno1 dos tres.2 Cuatro cinco seis.")
        sup = [r for r in s["runs"] if r.get("fn")]
        self.assertTrue(all(r.get("sup") for r in sup))
        notes = _notes_of(d, f1["id"])
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["text"], "1 Primera\n2 Segunda")
        self.assertAlmostEqual(notes[0]["y"] + notes[0]["h"], f1["y"] + f1["h"])
        self.assertTrue(notes[0]["locked"])
        rid = notes[0]["id"]
        FN.set_note(d, s["id"], n2, "Cambiada")
        self.assertEqual(_notes_of(d, f1["id"])[0]["id"], rid, "se actualiza el mismo elemento")
        FN.remove_note(d, s["id"], n1)
        self.assertEqual(s["text"], "Uno dos tres.1 Cuatro cinco seis.")
        self.assertEqual(FN.notes_list(s), [(1, n2, "Cambiada")])
        FN.remove_note(d, s["id"], n2)
        self.assertNotIn("notes", s)
        self.assertEqual([e for pg in d["pages"] for e in pg["elements"] if e.get("fn_of")], [])
        self.assertEqual(f1["text"], "Uno dos tres. Cuatro cinco seis.")

    def test_notes_take_space_and_follow_call(self):
        d, s, f1, f2 = _two_frames(LONG)
        before = len(f1["text"])
        FN.add_note(d, s["id"], before // 2, "Nota corta.")
        self.assertLess(len(f1["text"]), before, "las notas quitan sitio al texto del marco")
        note = _notes_of(d, f1["id"])[0]
        lays, h = G._text_layout(f1)
        self.assertLessEqual(h, note["y"] - f1["y"] + 0.5, "el texto no pisa las notas")
        # una llamada en el segundo marco lleva su nota a ese marco
        FN.add_note(d, s["id"], len(f1["text"]) + 50, "En el segundo")
        self.assertEqual([n[2] for n in FN.notes_list(s)], ["Nota corta.", "En el segundo"])
        self.assertIn("En el segundo", _notes_of(d, f2["id"])[0]["text"])
        self.assertNotIn("En el segundo", _notes_of(d, f1["id"])[0]["text"])
        # el texto sigue entero: nada se pierde entre marcos
        joined = "".join(f["text"] for f in _frames(d, s)).replace("\n", "")
        self.assertTrue(s["text"].replace("\n", "").startswith(joined))

    def test_long_note_pushes_call(self):
        d, s, f1, f2 = _two_frames(LONG)
        at = len(f1["text"]) - 20          # al final del primer marco
        FN.add_note(d, s["id"], at, "Nota larga. " * 60)
        notes1 = _notes_of(d, f1["id"])
        self.assertLessEqual(sum(e["h"] for e in notes1), f1["h"] * FN.MAX_SHARE + 0.5)
        placed = notes1 or _notes_of(d, f2["id"])
        self.assertEqual(len(placed), 1, "la nota está en el marco de su llamada")
        call = FN.refs(s)[0][0]
        n1 = len(f1["text"])
        if placed[0]["fn_of"] == f1["id"]:
            self.assertLess(call, n1)
        else:
            self.assertGreaterEqual(call, n1, "la llamada pasó al segundo marco")
            self.assertEqual(n1, at, "el primer marco se llena hasta la llamada")
            self.assertLess(call, n1 + 1 + len(f2["text"]))

    def test_orphans_and_preflight(self):
        d, s, f1, f2 = _two_frames("Texto con nota.")
        nid = FN.add_note(d, s["id"], 5, "Nota")
        FT.set_story_text(d, s, "Texto reescrito sin la llamada.")
        self.assertEqual(FN.orphans(s), [nid], "la nota no se borra sola")
        self.assertTrue(FN.preflight(d))
        self.assertEqual(_notes_of(d, f1["id"]), [], "sin llamada no se pinta")

    def test_graphics_unchanged_without_notes(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4", pages=2)
        s, fr = FT.new_story(d, 0, LONG, 100, 100, 800, 600)
        FT._new_frame(d, 1, s, 100, 100, 800, 600)
        FT.reflow(d)
        snap = json.dumps(d["pages"], sort_keys=True)
        FT.reflow(d)
        self.assertEqual(json.dumps(d["pages"], sort_keys=True), snap)
        self.assertFalse(any(e.get("fn_of") for pg in d["pages"] for e in pg["elements"]))
        self.assertNotIn("sup", json.dumps(d["pages"]))

    def test_superscript_run_is_raised(self):
        el = G.base_el("text", 0, 0, 600, 100, text="H2O", font="Arial", size=40, line=1.2, align="left")
        G.set_runs(el, [{"t": "H"}, {"t": "2", "sup": True}, {"t": "O"}])
        lays, h = G._text_layout(el)
        plain = G.base_el("text", 0, 0, 600, 100, text="H2O", font="Arial", size=40, line=1.2, align="left")
        lays2, h2 = G._text_layout(plain)
        self.assertNotEqual(lays[0].lineAt(0).naturalTextWidth(), lays2[0].lineAt(0).naturalTextWidth())
        self.assertEqual(G.clean_runs([{"t": "a"}, {"t": "b", "sup": False}]), None)


if __name__ == "__main__":
    unittest.main()

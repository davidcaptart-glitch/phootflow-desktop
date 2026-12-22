"""Carpeta en directo: el guardado propio aguanta cierres y apagones (`live/store.py`)."""
import tests._qt_env  # noqa: F401
import os
import tempfile
import unittest
from unittest import mock

from live import store as S


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.s = S.Store(self.d).open()
        self.addCleanup(lambda: self.s.close())

    def crash(self):
        """El programa muere: nada de cerrar bien. Lo que hay en el disco es lo que queda."""
        self.s._drop_lock()
        self.s = S.Store(self.d).open()
        return self.s

    def p(self, suffix):
        return os.path.join(self.d, S.NAME + suffix)

    def fill(self, a, b):
        for i in range(a, b):
            self.s.put("fotos", f"f{i}", {"n": i})
        self.s.flush()

    def test_reopen_after_close_and_after_crash(self):
        self.fill(0, 5)
        self.s.put("fotos", "f0", None)
        self.s.put("meta", "estado", "pausa")
        self.s.flush()
        for again in (self.crash, lambda: (self.s.close(), self.crash())[1]):
            s = again()
            self.assertEqual(sorted(s.section("fotos")), ["f1", "f2", "f3", "f4"])
            self.assertEqual(s.get("meta", "estado"), "pausa")

    def test_broken_tail_only_loses_that_line(self):
        for tail in (b"\0" * 4096, b'1234abcd ["fotos","mal",{"n":', b"\xff\xfe basura \n\n"):
            self.fill(0, 3)
            with open(self.p(".jsonl"), "ab") as f:
                f.write(tail)
            self.assertEqual(self.crash().section("fotos"), {f"f{i}": {"n": i} for i in range(3)})
            self.fill(0, 4)                                  # y se sigue escribiendo detrás
            self.assertEqual(len(self.crash().section("fotos")), 4)
            self.s.put("fotos", "f3", None)

    def test_full_copy_zeroed_goes_back_to_previous_without_loss(self):
        self.fill(0, 3)
        self.s.compact()
        self.fill(3, 6)
        n = os.path.getsize(self.p(".json"))
        with open(self.p(".json"), "wb") as f:
            f.write(b"\0" * n)
        s = self.crash()
        self.assertEqual(len(s.section("fotos")), 6)
        self.assertTrue(s.recovered)
        self.assertFalse(self.crash().recovered)

    def test_crash_at_every_step_of_compact(self):
        """Se corta justo antes de cada cambio de nombre o borrado: nunca se pierde nada."""
        real_replace, real_remove = os.replace, os.remove
        for stop in range(5):
            self.fill(0, 4)
            self.s.compact()
            self.fill(4, 8)
            count = [0]

            def step(fn):
                def run(*a):
                    if count[0] == stop:
                        raise KeyboardInterrupt
                    count[0] += 1
                    return fn(*a)
                return run
            with mock.patch.object(S.os, "replace", step(real_replace)), \
                    mock.patch.object(S.os, "remove", step(real_remove)):
                try:
                    self.s.compact()
                except KeyboardInterrupt:
                    pass
            self.assertEqual(len(self.crash().section("fotos")), 8, stop)

    def test_no_space_keeps_changes_for_later(self):
        self.s.put("fotos", "a", {"n": 1})
        with mock.patch.object(S.os, "fsync", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OSError):
                self.s.flush()
        self.s.flush()
        self.assertEqual(self.crash().get("fotos", "a"), {"n": 1})

    def test_two_programs_cannot_share_a_folder(self):
        with self.assertRaises(S.InUse):
            S.Store(self.d).open()
        self.s.close()
        other = S.Store(self.d).open()
        other.close()

    def test_values_are_copies(self):
        v = {"l": [1]}
        self.s.put("x", "a", v)
        v["l"].append(2)
        self.s.get("x", "a")["l"].append(3)
        self.assertEqual(self.s.get("x", "a"), {"l": [1]})


if __name__ == "__main__":
    unittest.main()

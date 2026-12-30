"""Leer un archivo desde la parte común: el mismo resultado y la misma caché para VIDEO y MUSIC, y cada uno con su error."""
import os
import tempfile
import unittest

import tests._qt_env as QE
from sound_core import files, levels, read_qt
from tests import video_media as V
from video import sound, sound_qt
from video.model import VideoError


class Files(unittest.TestCase):
    def test_one_cache_and_the_old_names_are_the_same(self):
        QE.app()
        d = tempfile.mkdtemp()
        song = V.tone(os.path.join(d, "c.wav"), 1)
        out = read_qt.decode(song, d)
        self.assertEqual(out, files.cache_path(d, song))
        when = os.stat(out).st_size
        self.assertEqual(sound_qt.decode(song, d), out)
        self.assertEqual(os.stat(out).st_size, when)
        self.assertEqual(os.listdir(files.cache_dir(d)), [os.path.basename(out)])
        self.assertAlmostEqual(len(files.peaks(out)), 100, delta=3)
        for n in ("cache_dir", "cache_path", "name_of", "prune", "peaks"):
            self.assertIs(getattr(sound, n), getattr(files, n))
        self.assertIs(sound.limit, levels.limit)
        self.assertIs(sound_qt.Cancelled, read_qt.Cancelled)

    def test_each_one_tells_it_its_way(self):
        from unittest import mock
        with mock.patch.object(read_qt, "decode", side_effect=files.SoundError("No se puede leer.")):
            with self.assertRaisesRegex(VideoError, "No se puede leer."):
                sound_qt.decode("x", "y")
        self.assertFalse(issubclass(files.SoundError, VideoError))


if __name__ == "__main__":
    unittest.main()

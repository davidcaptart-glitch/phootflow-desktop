"""El altavoz y el micrófono con la Qt que haya: que un «sin error» se entienda como tal. No suena nada ni se abre ningún micrófono."""
import enum
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from sound_core import mic_qt


class Error(enum.Enum):                                   # la de otra parte de Qt: mismo nombre, otra clase
    NoError = 0
    OpenError = 1


class Working(unittest.TestCase):
    def test_by_name_whatever_the_enum(self):
        self.assertTrue(mic_qt.working(mock.Mock(error=lambda: Error.NoError)))
        self.assertFalse(mic_qt.working(mock.Mock(error=lambda: Error.OpenError)))

    def test_the_real_qt_says_no_error(self):
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        app = QCoreApplication.instance() or QCoreApplication([])
        d = QMediaDevices.defaultAudioOutput()
        if d.isNull():
            self.skipTest("sin altavoz")
        s = QAudioSink(d, QAudioFormat(d.preferredFormat()), app)      # sin arrancar: no suena
        self.assertTrue(mic_qt.working(s))


if __name__ == "__main__":
    unittest.main()

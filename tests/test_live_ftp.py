"""PhootFlow en directo: la cámara manda por FTP (`live/ftp.py`) y las fotos entran en la sesión. La cámara es `ftplib`; todo en este PC."""
import tests._qt_env  # noqa: F401
import ftplib
import io
import os
import shutil
import socket
import time
import unittest
from unittest import mock

from live import ftp as F
from tests import live_camera as C
from tests import test_live_session as TS


def read(path):
    with open(path, "rb") as f:
        return f.read()


class Camera(TS.Base):
    def setUp(self):
        super().setUp()
        self.s = self.session()
        self.seen = []
        self.r = F.Receiver(self.s.inbox(), "12345678", lambda k, d: self.seen.append((k, d)), address="127.0.0.1", port=0, min_free=0)
        self.r.start()
        self.addCleanup(self.r.stop)
        self.roll = os.path.join(self.root, "tarjeta")
        os.makedirs(self.roll)
        self.shots = C.Camera(self.roll, size=(240, 160))

    def dial(self, ip="127.0.0.1", password="12345678", user="phootflow"):
        f = ftplib.FTP(encoding="utf-8")
        self.addCleanup(f.close)
        f.connect("127.0.0.1", self.r.port, timeout=10, source_address=(ip, 0))
        f.login(user, password)
        return f

    def shot(self, n=1):
        out = []
        for _ in range(n):
            out += self.shots.take(jpg_file=False)
        return [p if os.path.isabs(p) else os.path.join(self.roll, p) for p in out]

    def send(self, f, path, name="", **kw):
        with open(path, "rb") as b:
            return f.storbinary("STOR " + (name or os.path.basename(path)), b, **kw)

    def inbox(self):
        return sorted(n for _d, _s, names in os.walk(self.s.inbox()) for n in names)

    def test_what_the_camera_sends_ends_up_developed_and_the_tray_empty(self):
        f = self.dial()
        f.mkd("/DCIM/100MSDCF")
        f.cwd("/DCIM/100MSDCF")
        paths = self.shot(2)
        for p in paths:
            self.send(f, p)
        self.assertEqual(f.size(os.path.basename(paths[0])), os.path.getsize(paths[0]))
        self.run_all(self.s)
        self.assertEqual(sorted(self.s.photos), sorted(os.path.basename(p) for p in paths))
        self.assertEqual(len(self.out(self.s)), 2)
        for p in paths:
            self.assertEqual(read(p), read(os.path.join(self.folder, os.path.basename(p))))
        self.look(self.s)
        self.assertEqual(self.inbox(), [])
        self.send(f, paths[0])                                  # la repite: ni doble ni atascada
        self.run_all(self.s)
        self.run_all(self.s)
        self.assertEqual((len(self.s.photos), self.inbox()), (2, []))
        self.assertEqual([k for k, _d in self.seen], ["on"] + ["photo"] * 3)
        self.assertEqual((self.r.cameras["127.0.0.1"]["photos"], self.r.cameras["127.0.0.1"]["online"]), (3, 1))

    def test_two_cameras_with_the_same_names(self):
        a, = self.shot()
        self.send(self.dial("127.0.0.1"), a, "DSC0001.ARW")
        b, = self.shot()
        self.send(self.dial("127.0.0.2"), b, "DSC0001.ARW")
        self.run_all(self.s)
        self.assertEqual(sorted(self.s.photos), ["DSC0001-2.ARW", "DSC0001.ARW"])

    def test_cut_halfway_goes_on_where_it_was(self):
        p, = self.shot()
        data = read(p)
        f = self.dial()
        d = f.transfercmd("STOR X.ARW")
        d.sendall(data[:3000])
        time.sleep(0.3)
        d.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\1\0\0\0")   # corte de verdad, no un final limpio
        d.close()
        self.assertRaises(ftplib.error_temp, f.voidresp)
        self.run_all(self.s)
        self.assertEqual(len(self.s.photos), 0)
        f = self.dial()
        n = f.size("X.ARW")
        self.assertEqual(n, 3000)
        f.storbinary("STOR X.ARW", io.BytesIO(data[n:]), rest=n)
        self.run_all(self.s)
        self.assertEqual(read(os.path.join(self.folder, "X.ARW")), data)
        with self.assertRaises(ftplib.error_perm):
            f.storbinary("STOR X.ARW", io.BytesIO(data), rest=999999)

    def test_a_short_photo_never_gets_in_and_a_new_try_fixes_it(self):
        p, = self.shot()
        data, f = read(p), self.dial()
        f.storbinary("STOR X.ARW", io.BytesIO(data[:len(data) // 2]))
        self.run_all(self.s)
        self.assertEqual(len(self.s.photos), 0)
        f.storbinary("STOR X.ARW", io.BytesIO(data))
        self.run_all(self.s)
        self.assertEqual(list(self.s.photos), ["X.ARW"])

    def test_active_mode_temporary_names_and_the_test_file(self):
        p, = self.shot()
        f = self.dial()
        f.set_pasv(False)
        self.send(f, p, "upload.tmp")
        f.rename("upload.tmp", "X.ARW")
        f.storbinary("STOR prueba.txt", io.BytesIO(b"hola"))
        f.delete("prueba.txt")
        self.assertRaises(ftplib.error_perm, f.storbinary, "STOR notas.txt", io.BytesIO(b"x" * 9000))
        self.assertRaises(ftplib.error_perm, f.storbinary, "STOR clip.MP4", io.BytesIO(b"x"))
        self.assertEqual(self.inbox(), ["X.ARW"])
        self.assertEqual((f.nlst(), f.pwd()), ([], "/"))         # no enseña nada
        self.assertRaises(ftplib.error_perm, f.retrbinary, "RETR X.ARW", lambda b: None)

    def test_only_with_the_password(self):
        f = ftplib.FTP()
        f.connect("127.0.0.1", self.r.port, timeout=10)
        self.assertRaises(ftplib.error_perm, f.sendcmd, "STOR a.jpg")
        self.assertRaises(ftplib.error_perm, f.sendcmd, "PASV")
        f.close()
        self.assertRaises(ftplib.error_perm, self.dial, user="anonymous")
        with mock.patch.object(F.time, "sleep"):
            for _ in range(F.STRIKES):
                try:
                    self.dial(ip="127.0.0.9", password="0")
                except (ftplib.Error, EOFError, OSError):
                    pass
        self.assertRaises((ftplib.Error, EOFError, OSError), self.dial, ip="127.0.0.9")     # ni con la buena, hasta que pase el rato
        self.dial()                                                                         # a las demás no les afecta

    def test_never_outside_the_tray_nor_towards_others(self):
        p, = self.shot()
        f = self.dial()
        for n in ("../../../../X.ARW", "..\\..\\Y.ARW", "/C:/Z.ARW", "/a/../../W.ARW", "NUL.ARW"):
            self.send(f, p, n)
        tray = os.path.realpath(self.s.inbox())
        found = [os.path.join(d, n) for d, _s, names in os.walk(self.root) for n in names if n.endswith((".ARW",)) and "tarjeta" not in d]
        self.assertEqual(len(found), 5)
        self.assertTrue(all(os.path.realpath(x).startswith(tray) for x in found))
        for bad in ("PORT 8,8,8,8,10,10", "PORT 127,0,0,1,0,22", "EPRT |1|10.0.0.1|5000|", "PORT 1,2"):
            self.assertRaises(ftplib.Error, f.sendcmd, bad)

    def test_the_data_only_from_the_same_camera(self):
        f = self.dial()
        host, port = f.makepasv()
        thief = socket.create_connection((host, port), 5, source_address=("127.0.0.5", 0))
        self.addCleanup(thief.close)
        f.putcmd("STOR X.jpg")
        self.assertTrue(f.getresp().startswith("150"))
        good = socket.create_connection((host, port), 5)
        good.sendall(b"x" * 10)
        good.close()
        self.assertTrue(f.voidresp().startswith("226"))

    def test_no_room(self):
        p, = self.shot()
        f = self.dial()
        self.r.min_free = 1 << 60
        self.assertRaises(ftplib.error_temp, self.send, f, p)
        self.assertEqual((self.inbox(), self.seen[-1][0]), ([], "full"))

    def test_stopping_does_not_wait_for_the_camera(self):
        f = self.dial()
        d = f.transfercmd("STOR X.ARW")
        self.addCleanup(d.close)
        d.sendall(b"abc")
        t = time.monotonic()
        self.r.stop()
        self.assertLess(time.monotonic() - t, 4)
        self.assertRaises((OSError, EOFError), f.voidcmd, "NOOP")

    def test_what_arrived_just_before_a_crash_gets_in_on_reopening(self):
        p, = self.shot()
        self.send(self.dial(), p)
        self.r.stop()
        self.crash(self.s)
        self.s = self.session()
        self.run_all(self.s)
        self.assertEqual(len(self.s.photos), 1)
        shutil.rmtree(os.path.join(self.s.wd, "entrada"))

    def test_never_on_the_internet(self):
        self.assertRaises(OSError, F.Receiver(self.root, "1", address="8.8.8.8").start)


if __name__ == "__main__":
    unittest.main()

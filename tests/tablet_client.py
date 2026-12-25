"""Una tablet simulada: habla el mismo protocolo que `assets/tablet/tablet.html`, pinta los JPEG que llegan y mide el retraso."""
import base64
import json
import os
import socket
import struct
import threading
import time


class TabletClient:
    def __init__(self, port, token, address="127.0.0.1", size=(1920, 1200), origin=None, host=None, slow=0.0):
        self.host = host or f"{address}:{port}"
        self.c = socket.create_connection((address, port), 5)
        self.c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        k = base64.b64encode(os.urandom(16)).decode()
        self.c.sendall((f"GET /ws HTTP/1.1\r\nHost: {self.host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {k}\r\n"
                        f"Sec-WebSocket-Version: 13\r\nOrigin: {origin or 'http://' + self.host}\r\n\r\n").encode())
        self.r = self.c.makefile("rb")
        self.status = int(self.r.readline().split()[1])
        while self.r.readline().strip():
            pass
        self.texts, self.pic, self.sent, self.lat, self.at, self.sizes = [], None, {}, [], [], []
        self.id, self.slow, self.closed, self.lk = 0, slow, False, threading.Lock()
        if self.status == 101:
            self.send(k=token, n="Tab M11", w=size[0], h=size[1])
            threading.Thread(target=self._read, daemon=True).start()
            threading.Thread(target=self._ping, daemon=True).start()

    def _ping(self):
        while not self.closed:
            time.sleep(1)
            try:
                self.send(t="ping", c=0)
            except OSError:
                return

    def raw(self, op, d):
        m = os.urandom(4)
        n = len(d)
        h = bytes([0x80 | op, 0x80 | n]) if n < 126 else struct.pack(">BBH", 0x80 | op, 0x80 | 126, n)
        with self.lk:
            self.c.sendall(h + m + bytes(b ^ m[i & 3] for i, b in enumerate(d)))

    def send(self, **m):
        self.raw(1, json.dumps(m).encode())

    def pen(self, kind, x, y, p=.5, tx=0, ty=0, b=1, e=0):
        self.id += 1
        self.sent[self.id] = time.perf_counter()
        self.send(t="pen", i=self.id, k=kind, a=[[x, y, p, tx, ty]], b=b, e=e)

    def said(self, t):
        return next((m for m in self.texts if m.get("t") == t), None)

    def _read(self):
        try:
            while True:
                a, n = self.r.read(2)
                if n == 126:
                    n = struct.unpack(">H", self.r.read(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self.r.read(8))[0]
                d = self.r.read(n)
                if a & 15 == 1:
                    self.texts.append(json.loads(d))
                elif a & 15 == 2:
                    self._draw(d)
        except (OSError, ValueError, struct.error):
            pass
        self.closed = True

    def _draw(self, d):
        import cv2
        import numpy as np
        f, echo, W, H, n, _ = struct.unpack_from("<IIHHHH", d)
        o, at = 16, 16 + 12 * n
        if self.pic is None or self.pic.shape[:2] != (H, W):
            self.pic = np.zeros((H, W, 3), np.uint8)
        for _i in range(n):
            x, y, w, h, size = struct.unpack_from("<HHHHI", d, o)
            j = cv2.imdecode(np.frombuffer(d, np.uint8, size, at), 1)
            self.pic[y:y + h, x:x + w] = j if j.shape[:2] == (h, w) else cv2.resize(j, (w, h))
            o, at = o + 12, at + size
        if self.slow:
            time.sleep(self.slow)
        now, lat = time.perf_counter(), None
        if echo in self.sent and n:
            lat = (now - self.sent[echo]) * 1000
            self.lat.append(lat)
        self.at.append(now)
        self.sizes.append(len(d))
        self.send(t="ack", f=f, lat=lat)

    def close(self):
        try:
            self.c.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.r.close()
        self.c.close()

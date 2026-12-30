"""Quién habla y a quién enseñar, en vivo y sin Qt. **No reconoce ninguna voz ni guarda nada de ellas**: compara lo que oye cada micrófono.

`Ears` dice quién habla: cada micrófono oye sobre todo al suyo, y a los demás más bajo y un poco después. Compara tres cosas: cuánto suena cada uno
(contando con lo alto que habla cada persona en su micrófono, si se hizo la prueba «que hable Ana»), y si dos micrófonos oyen **lo mismo** corrido
unos milisegundos (se cuela uno en el otro) o cosas **distintas** (hablan dos). Los golpes en la mesa se notan por graves y cortos.
`Live` decide el plano: espera un poco para que un «sí» o una tos no cambien la cámara, y tiene en cuenta quién presenta, de quién es el turno y quién
lleva mucho sin salir. `python tools/medir_voces.py` da las cifras."""
from __future__ import annotations

import math

import numpy as np

STEP = .05                               # decide 20 veces por segundo
WIDE = -1
OVER = 9.0                               # dB por encima de su propio ruido para contar como que suena
SAME = .7                                # parecido a partir del cual dos micrófonos oyen lo mismo
NEAR = 14.0                              # dB: más abajo que esto, el segundo no cuenta
LOW, KEEP, LAG = 8000, 2048, 480         # se compara a 8 kHz, con un cuarto de segundo y hasta 60 ms de diferencia
FADE = .93                               # la memoria: unas siete décimas
_db = lambda p: 10 * math.log10(p + 1e-9)          # noqa: E731


class Ears:
    """`hear([sonido de cada micrófono])` cada `STEP` → (quién habla o `WIDE`, cuántos a la vez). `level` = dB de cada persona en su micrófono (la prueba guiada)."""

    def __init__(self, n: int, rate: int = 48000, level: list | None = None):
        self.n, self.k = n, rate // LOW
        have = [x for x in level or () if x is not None]
        mid = sum(have) / len(have) if have else 0.0
        self.ref = [x - mid if x is not None else 0.0 for x in (level or [None] * n)]
        self.x = np.zeros((n, KEEP), np.float32)
        self.lev, self.floor = np.zeros(n), np.full(n, 1e-6)
        self.on: list[int] = []                                        # todos los que suenan ahora
        self.win = np.hanning(KEEP).astype(np.float32)
        f = np.fft.rfftfreq(KEEP * 2, 1 / LOW)
        self.band = ((f > 200) & (f < 3400)).astype(np.float32)
        self.voice, self.deep = (f > 200) & (f < 3400), f < 160

    def hear(self, xs: list) -> tuple[int, int]:
        for i, x in enumerate(xs):
            m = len(x) // self.k
            y = x[:m * self.k].reshape(m, self.k).mean(1)
            self.x[i] = np.concatenate([self.x[i][m:], y])
        m = len(xs[0]) // self.k if xs else 0
        spec = np.fft.rfft(self.x * self.win, KEEP * 2, axis=1)
        now = np.fft.rfft(self.x[:, -m:], KEEP * 2, axis=1) if m else spec
        pw = np.abs(now) ** 2
        p = pw[:, self.voice].sum(1) / (KEEP * max(m, 1))
        deep = pw[:, self.deep].sum(1) / (KEEP * max(m, 1))
        p = np.where(deep > 4 * p, 0, p)                               # un golpe: casi todo graves
        self.lev += .4 * (p - self.lev)
        self.floor = np.where(self.lev < self.floor, self.lev, np.minimum(self.floor * 1.0015, 1e-4))
        db = [_db(v) for v in self.lev]
        on = [d > max(_db(f) + OVER, -68) for d, f in zip(db, self.floor)]
        self.on = []
        if not any(on):
            return WIDE, 0
        self.own = own = [d - r if o else -999 for d, r, o in zip(db, self.ref, on)]
        order = sorted(range(self.n), key=lambda i: -own[i])
        top, others = order[0], 0
        self.on = [top]
        for i in order[1:]:
            if own[i] > own[top] - NEAR and self.same(spec, top, i) < SAME:
                others += 1
                self.on.append(i)
        return top, 1 + others

    def same(self, spec, a: int, b: int) -> float:
        """0…1: cuánto se parece lo que oyen, corrido lo que haga falta."""
        u, v = spec[a] * self.band, spec[b] * self.band
        e = math.sqrt(float((np.abs(u) ** 2).sum() * (np.abs(v) ** 2).sum())) + 1e-20
        c = np.fft.irfft(u * np.conj(v))
        return float(max(np.abs(c[:LAG]).max(), np.abs(c[-LAG:]).max()) * KEEP * 2 / 2 / e)


class Live:
    """`step(quién suena, cuántos, segundos)` → a quién enseñar: índice de la persona, o `WIDE` (todos). `why` = el motivo.

    `host` = quien presenta (o `WIDE`). `follow` = a quién se sigue, puesto a mano (None = a nadie)."""

    def __init__(self, n: int, wait: float = .6, least: float = 2.5, wide_every: float = 45.0, host: int = WIDE):
        self.n, self.wait, self.least, self.wide_every, self.host = n, wait, least, wide_every, host
        self.score = [0.0] * n
        self.quiet = self.multi = 0.0
        self.now, self.since, self.rest, self.t = WIDE, 0.0, 0.0, 0.0
        self.talking, self.turn, self.began = WIDE, WIDE, 0.0          # quien suena ahora; de quién es el turno y desde cuándo
        self.seen = [0.0] * n
        self.spoke = [-99.0] * n
        self.swaps: list[float] = []
        self.follow: int | None = None
        self.why = "start"

    def reset(self, who: int) -> None:
        """Alguien ha elegido a mano: se sigue desde ahí."""
        self.now, self.since, self.rest = who, self.t, 0.0

    def patience(self, who: int) -> float:
        """Lo que tiene que hablar para salir."""
        w = self.wait
        if who == self.host:
            w *= .8
        if self.host != WIDE and who == self.host and self.turn not in (WIDE, who) and self.t - self.began > 6:
            w *= 2.2                                                   # el invitado está contando algo: un «ajá» no se lo quita
        if self.t - self.seen[who] > 90:
            w *= .6                                                    # lleva mucho sin salir
        return max(.25, min(w, 2.0))

    def pair(self) -> list[int]:
        """Si los que han hablado hace nada son justo dos, cuáles: para enseñar a los dos a la vez."""
        r = [i for i in range(self.n) if self.t - self.spoke[i] < 6]
        return r if len(r) == 2 and self.why in ("many", "fast") else []

    def step(self, who: int, many: int, t: float, on: list | None = None) -> int:
        self.t = t
        if not self.n:
            return WIDE
        for i in on or ([who] if many else []):
            self.spoke[i] = t
        self.talking = who if many == 1 else WIDE
        self.score = [s * FADE for s in self.score]
        if many == 1:
            self.score[who] += 1 - FADE
        elif many > 1:
            self.score[who] += (1 - FADE) * .5
        self.quiet = 0.0 if many else self.quiet + STEP
        self.multi = self.multi + STEP if many > 1 else max(0.0, self.multi - 1.5 * STEP)
        if self.now >= 0:
            self.seen[self.now] = t
        top = max(range(self.n), key=lambda i: self.score[i])
        full = self.score[top] > (1 - FADE ** (self.patience(top) / STEP)) * .95
        if full and top != self.turn:
            self.turn, self.began = top, t
            self.swaps = [x for x in self.swaps if t - x < 8] + [t]
        self.swaps = [x for x in self.swaps if t - x < 8]
        want, why = self.now, self.why
        if t < 3:
            want, why = WIDE, "start"
        elif self.multi > 1.2:
            want, why = WIDE, "many"
        elif len(self.swaps) >= 4:
            want, why = WIDE, "fast"
        elif self.quiet > 2:
            want, why = WIDE, "quiet"
        elif full:
            want, why = top, "talk"
        if self.wide_every and self.now >= 0 and want == self.now and t - self.since > self.wide_every:
            want, why, self.rest = WIDE, "breath", t + 4               # de vez en cuando, todos
        if t < self.rest and self.now == WIDE and want >= 0:
            want = WIDE
        if self.follow is not None:
            self.now, self.why = self.follow, "follow"
        elif want != self.now and t - self.since >= self.least:
            self.now, self.since, self.why = want, t, why
        elif want == self.now and t >= self.rest:
            self.why = why
        return self.now


def words(why: str, name: str) -> str:
    """Por qué se ve lo que se ve, para la pantalla."""
    return {"talk": f"Habla {name}", "many": "Hablan varios", "fast": "Se contestan muy rápido", "quiet": "Nadie habla", "breath": "Un respiro con todos",
            "follow": f"Sigues a {name}", "start": "Empezando con todos"}.get(why, "")

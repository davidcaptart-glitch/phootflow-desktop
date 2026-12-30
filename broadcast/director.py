"""Quién sale ahora, en vivo y sin Qt: solo compara cuánto suena cada micrófono. No reconoce ni guarda ninguna voz.

Medido con charlas inventadas de dos a cuatro voces (30/12/2026): enseña a quien habla el 92–94 % del tiempo y tarda unas 0,7 s. Al revés que en
`video.podcast`, aquí no se conoce lo que viene: hay que esperar un poco para que una tos no cambie la cámara."""
from __future__ import annotations

import math

STEP = .05                       # decide 20 veces por segundo
CLEAR, OVER = 4.0, 9.0           # dB que saca a los demás quien habla, y por encima de su propio ruido
FADE = .93                       # la memoria: unas siete décimas
WIDE = -1


class Live:
    """`step(potencias, segundos)` → a quién enseñar: índice de la persona, o `WIDE` (todos)."""

    def __init__(self, n: int, wait: float = .6, least: float = 2.5, wide_every: float = 45.0):
        self.n, self.wait, self.least, self.wide_every = n, wait, least, wide_every
        self.lev, self.floor, self.score = [0.0] * n, [1e-5] * n, [0.0] * n
        self.quiet = self.multi = 0.0
        self.now, self.since, self.rest = WIDE, 0.0, 0.0
        self.t = 0.0
        self.talking = WIDE                                      # quien suena claramente en este instante

    def reset(self, who: int) -> None:
        """Alguien ha elegido a mano: se sigue desde ahí."""
        self.now, self.since, self.rest = who, self.t, 0.0

    def step(self, power, t: float) -> int:
        self.t = t
        if not self.n:
            return WIDE
        for i in range(self.n):
            self.lev[i] += .35 * (power[i] - self.lev[i])
            self.floor[i] = self.lev[i] if self.lev[i] < self.floor[i] else min(self.floor[i] * 1.0015, 1e-3)
        db = [10 * math.log10(x + 1e-9) for x in self.lev]
        on = [d > 10 * math.log10(f + 1e-9) + OVER for d, f in zip(db, self.floor)]
        order = sorted(range(self.n), key=lambda i: -db[i])
        first = order[0]
        clear = on[first] and (self.n == 1 or db[first] - db[order[1]] >= CLEAR)
        self.talking = first if clear else WIDE
        self.score = [s * FADE for s in self.score]
        if clear:
            self.score[first] += 1 - FADE
        self.quiet = 0.0 if any(on) else self.quiet + STEP
        near = sum(o and d > db[first] - CLEAR for o, d in zip(on, db))
        self.multi = self.multi + STEP if near >= 2 else max(0.0, self.multi - 2 * STEP)
        want, need = self.now, 1 - FADE ** (self.wait / STEP)
        top = max(range(self.n), key=lambda i: self.score[i])
        if t < 3 or self.multi > 1.2 or self.quiet > 2:         # al empezar, todos; también si hablan o ríen varios, o si nadie habla
            want = WIDE
        elif self.score[top] > need * .95:
            want = top
        if self.wide_every and self.now >= 0 and want == self.now and t - self.since > self.wide_every:
            want, self.rest = WIDE, t + 4                        # de vez en cuando, todos
        if t < self.rest and self.now == WIDE and want >= 0:
            want = WIDE
        if want != self.now and t - self.since >= self.least:
            self.now, self.since = want, t
        return self.now

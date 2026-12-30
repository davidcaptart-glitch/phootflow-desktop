"""¿Acierta el cambio automático de Broadcast a quien habla? Charlas inventadas: voces dibujadas que se cuelan en el micrófono del otro (con su retraso y el eco
de la sala), «sí» cortos, risas, dos a la vez, toses, golpes en la mesa y micrófonos con distinto volumen. No usa ninguna voz real.

    python tools/medir_voces.py [--rapido]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np

import broadcast.director as D

SR = 8000


def voice(r, n, p):
    f = 105 + 48 * p + 6 * np.sin(np.arange(n) / SR * 2 * np.pi * r.uniform(.2, .6) + r.uniform(0, 6))
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = sum(np.sin(h * ph + r.uniform(0, 6)) * np.exp(-((h * 140 - r.uniform(400, 1200)) / 900) ** 2) for h in range(1, 20)) + .5 * r.normal(size=n)
    e = np.interp(np.arange(n), np.arange(0, n + 1400, 1400), r.uniform(.1, 1, len(np.arange(0, n + 1400, 1400))))
    return .05 * s * e


def talk(r, n, secs, leak, gains):
    """Devuelve los micrófonos, los turnos y los ratos de varios a la vez."""
    N = secs * SR
    own, turns, many = np.zeros((n, N)), [], []
    knocks = np.zeros(N)
    t, who = 3.0, int(r.integers(n))
    while t < secs - 6:
        k = r.random()
        if k < .05:
            t += 3.5
            continue
        if k < .12:                                                    # risas: todos a la vez
            for p in range(n):
                a = int(t * SR)
                own[p, a:a + 3 * SR] += voice(r, 3 * SR, p) * (1 + np.sign(np.sin(np.arange(3 * SR) / SR * 2 * np.pi * 5)))
            many.append((t, t + 3))
            t += 3.2
            continue
        d = min(secs - t - 1, r.uniform(3, 20))
        a, b = int(t * SR), int((t + d) * SR)
        own[who, a:b] += voice(r, b - a, who)
        for _ in range(r.poisson(d / 6)):                              # «sí», toses
            q = int(r.choice([x for x in range(n) if x != who]))
            u, m = int(r.uniform(a, max(a + 1, b - SR))), int(r.uniform(.2, .6) * SR)
            own[q, u:u + m] += voice(r, m, q) * r.uniform(.8, 1.6)
        for _ in range(r.poisson(d / 15)):                             # golpes en la mesa: los oyen todos
            u, m = int(r.uniform(a, b - SR // 2)), SR // 5
            knocks[u:u + m] += .5 * np.sin(2 * np.pi * 70 * np.arange(m) / SR) * np.exp(-np.arange(m) / (SR * .04))
        turns.append((who, t, t + d))
        t += d + r.uniform(-.4, .5)
        who = int(r.choice([x for x in range(n) if x != who]))
    g, mic = 10 ** (-leak / 20), np.empty_like(own)
    for i in range(n):
        mic[i] = own[i] + knocks
        for j in range(n):
            if j != i:
                lag = 20 + 9 * abs(i - j)                              # 2–5 ms de aire
                mic[i] += g * (np.roll(own[j], lag) + .35 * np.roll(own[j], lag + 90) + .2 * np.roll(own[j], lag + 210))
        mic[i] = np.roll(mic[i], int(r.integers(0, 160))) * 10 ** (gains[i] / 20) + .0004 * r.normal(size=N)      # cada aparato llega cuando llega
    return mic.astype(np.float32), turns, many


def run(mic, level=None, **kw):
    n, hop = len(mic), int(D.STEP * SR)
    e, live, out = D.Ears(n, SR, level), D.Live(n, **kw), []
    for k in range(mic.shape[1] // hop):
        out.append(live.step(*e.hear([m[k * hop:(k + 1) * hop] for m in mic]), k * D.STEP))
    return np.array(out)


def judge(out, turns, many):
    T = np.arange(len(out)) * D.STEP
    ok = tot = 0
    delay = []
    for w, a, b in turns:
        m = (T >= a) & (T < b)
        tot += m.sum()
        ok += (m & (out == w)).sum()
        h = np.flatnonzero(m & (out == w))
        if b - a >= 5 and len(h):
            delay.append(T[h[0]] - a)
    cuts = np.flatnonzero(np.diff(out)) + 1
    bad = sum(out[c] >= 0 and not any(w == out[c] and a - .3 <= T[c] < b + .5 for w, a, b in turns) for c in cuts)
    wrong = sum((((T >= a) & (T < b)) & (out >= 0) & (out != w)).sum() for w, a, b in turns)
    both = sum((((T >= a + 1.5) & (T < b)) & (out == D.WIDE)).sum() for a, b in many) / sum(((T >= a + 1.5) & (T < b)).sum() for a, b in many) if many else np.nan
    return ok / tot, wrong / tot, float(np.median(delay)) if delay else 9, len(cuts) / (T[-1] / 60), bad / max(1, len(cuts)), both


def table(secs=240, seeds=3):
    rows = []
    for n in (2, 3):
        for leak in (18, 12, 6):
            for gap in (0, 8):
                got = []
                for s in range(seeds):
                    r = np.random.default_rng(100 * n + s)
                    gains = [0, -gap, -gap / 2][:n]
                    mic, *true = talk(r, n, secs, leak, gains)
                    got.append(judge(run(mic, [float(g) for g in gains]), *true))
                rows.append(((n, leak, gap), np.nanmean(got, 0)))
    return rows


if __name__ == "__main__":
    print("personas  se cuela  volumen distinto | enseña a quien habla  a otro  retraso  cambios/min  de más  varios a la vez → todos")
    for (n, leak, gap), m in table(*((90, 1) if "--rapido" in sys.argv else ())):
        print(f"{n:5d} {-leak:9d} dB {gap:9d} dB      | {m[0]:12.0%} {m[1]:15.0%} {m[2]:9.1f} s {m[3]:9.1f} {m[4]:9.0%} {m[5]:14.0%}", flush=True)

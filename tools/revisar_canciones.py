"""Revisión técnica de canciones de MUSIC, sin oído: solo lo que se puede medir. No dice si una canción gusta ni si «suena bien».

    python tools/revisar_canciones.py                    10 canciones de partida por estilo, siempre las mismas (un minuto)
    python tools/revisar_canciones.py --desde 500 -n 20  otras veinte
    python tools/revisar_canciones.py mia.pfmusic        una canción guardada
    python tools/revisar_canciones.py --instrumentos     solo los sonidos, nota a nota

Mira: notas fuera del tono, choques entre pistas, el bajo con su acorde, graves que se tapan, pistas que no se oyen, golpes fuera de la rejilla o que llegan
tarde, chasquidos, lo que se pierde en mono, finales cortados y el volumen de cada parte. Los límites están en `LIMITS`, cada uno con su motivo."""
from __future__ import annotations

import argparse
import os
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np

import music.harmony as H
import music.mix as X
import music.model as M
import music.starts as MS
import music.synth as Y
import sound_core.levels as SL
from sound_core import RATE

LIMITS = {
    "tono": .02,            # parte del tiempo de una pista con notas que no son ni del tono ni del acorde
    "choque": .02,          # parte del tiempo con dos notas a un semitono que el acorde no pide, medio pulso o más
    "bajo": .0,             # pulsos fuertes en los que el bajo toca algo que no es de su acorde
    "barro": .05,           # parte del tiempo con dos notas por debajo de 130 Hz a menos de una quinta: se emborronan
    "bombo": -6.0,          # dB del bombo frente al bajo entre 40 y 120 Hz, en su golpe
    "graves": -6.0,         # dB de otra pista frente al bajo por debajo de 120 Hz
    "se_oye": .5,           # parte de su tiempo en que una pista sobresale en alguna banda
    "tarde": .5,            # parte de la nota que se va en llegar a la mitad de su fuerza
    "rejilla": 1,           # muestras de más o de menos frente a donde toca
    "chasquido": 12.0,      # veces por encima de lo de alrededor, lejos de cualquier nota que empiece
    "mono": -6.0,           # dB que pierde una pista entera al juntar los dos lados
    "mono_nota": -9.0,      # y la nota fundamental de un sonido suelto
    "cola": .004,           # lo que queda en los últimos 2 ms
    "limitador": 3.0,       # dB que tiene que bajar el limitador
    "parte": 10.0,          # LUFS entre dos partes seguidas
    "estribillo": 1.0}      # LUFS del estribillo por encima del verso
EDGES = np.array([20, 100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480, 1720, 2000, 2320, 2700, 3150, 3700, 4400, 5300, 6400, 7700, 9500, 12000, 15500])
WIN = 4096


def db(x) -> float:
    return float(20 * np.log10(max(float(x), 1e-9)))


def rms(x) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0


def notes_of(doc: dict, t: dict) -> list[tuple]:
    """(paso, cuánto, altura) de lo que suena de verdad, con sus vueltas."""
    out = []
    for p in t["parts"]:
        end, k = p["start"] + p["len"], M.turn(p)
        for r in range(p["start"], end, k):
            out += [(r + n["at"], min(n["len"], k - n["at"], end - r - n["at"]), n["pitch"]) for n in p["notes"] if n["at"] < k and r + n["at"] < end]
    return sorted(out)


def spectra(x: np.ndarray) -> np.ndarray:
    """Energía por ventana y banda, los dos lados sumados."""
    if len(x) < WIN:
        x = np.concatenate([x, np.zeros((WIN - len(x), 2), np.float32)])
    n = 1 + (len(x) - WIN) // (WIN // 2)
    idx = np.arange(WIN)[None] + np.arange(n)[:, None] * (WIN // 2)
    e = sum(np.abs(np.fft.rfft(x[:, c][idx] * np.hanning(WIN).astype(np.float32), axis=1)) ** 2 for c in (0, 1))
    k = np.clip((EDGES * WIN / RATE).round().astype(int), 0, e.shape[1])
    return np.stack([e[:, a:max(b, a + 1)].sum(1) for a, b in zip(k, k[1:])], 1)


SLOW = 32


def low(x: np.ndarray) -> np.ndarray:
    """Lo de por debajo de 120 Hz, a una muestra de cada `SLOW`."""
    y = x[:len(x) // SLOW * SLOW].reshape(-1, SLOW, 2).mean(1)
    n = 1 << (len(y) - 1).bit_length()
    f = np.fft.rfft(y, n, axis=0)
    f[np.fft.rfftfreq(n, SLOW / RATE) > 120] = 0
    return np.fft.irfft(f, n, axis=0)[:len(y)]


def clicks(x: np.ndarray, starts: np.ndarray) -> int:
    """Saltos de una muestra a otra que no son el principio de ninguna nota."""
    d = np.abs(np.diff(x, 3, axis=0)).max(1)
    n = len(d) // 480
    if n < 3:
        return 0
    top = d[:n * 480].reshape(n, 480)
    e = np.pad((top ** 2).mean(1), 2, constant_values=np.inf)
    level = np.sqrt(np.minimum(e[1:-3], e[3:-1]))                       # lo de justo antes y justo después, sin contar lo suyo
    level = np.where(np.isfinite(level), level, np.sqrt(e[2:-2]))
    hot = np.nonzero(top.max(1) > np.maximum(LIMITS["chasquido"] * level, .004))[0]
    at = hot * 480 + top[hot].argmax(1)
    return sum(1 for a in at if not len(starts) or np.abs(starts - a).min() > 1500)


# ------------------------------------------------------------------ las notas
def theory(doc: dict) -> list[tuple]:
    bad, key = [], H.key_of(doc["key"])
    chords = [(c["start"], c["start"] + c["len"], H.parse(c["name"])) for c in doc["chords"]]
    scale = set(H.scale(key)) if key else set(range(12))
    under = lambda s: next((c for a, b, c in chords if a <= s < b), None)
    tones = lambda c: {(c.root + k) % 12 for k in c.tones} if c else set()
    grid, everything = defaultdict(set), []
    for t in X.heard(doc):
        if t["kind"] != "notes" or t["instrument"] == M.DRUMS:
            continue
        ns = notes_of(doc, t)
        everything += ns
        total = sum(n for _s, n, _p in ns) or 1
        out = sum(n for s, n, p in ns if p % 12 not in scale | tones(under(s)))
        if out / total > LIMITS["tono"]:
            bad.append(("tono", f"{t['name']}: {out / total:.0%} fuera de {doc['key']}"))
        if t["instrument"] == "bass" and chords:
            strong = [(s, p) for s, _n, p in ns if s % (2 * M.BEAT) == 0 and under(s)]
            wrong = [s for s, p in strong if p % 12 not in tones(under(s))]
            if len(wrong) > LIMITS["bajo"] * len(strong):
                bad.append(("bajo", f"{t['name']}: {len(wrong)} de {len(strong)} pulsos fuertes no son del acorde; el primero, compás {wrong[0] // M.bar(doc) + 1}"))
        for s, n, p in ns:
            for i in range(s // 240, (s + n + 239) // 240):
                grid[i].add(p)
    clash, mud, run = 0, 0, Counter()
    for i in sorted(grid):
        c, ps = tones(under(i * 240)), sorted(grid[i])
        pairs = {(p, q) for k, p in enumerate(ps) for q in ps[k + 1:] if (q - p) % 12 in (1, 11) and not {p % 12, q % 12} <= c}
        run = Counter({k: run[k] + 1 for k in pairs})
        clash += any(v >= 2 for v in run.values())
        mud += any(q <= 48 and q - p < 7 for p, q in zip(ps, ps[1:]))
    for name, v, what in (("choque", clash, "con dos notas a un semitono que el acorde no pide"), ("barro", mud, "con notas muy graves demasiado juntas")):
        if grid and v / len(grid) > LIMITS[name]:
            bad.append((name, f"{v / len(grid):.0%} del tiempo {what}"))
    return bad


def timing(doc: dict) -> list[tuple]:
    bad, one = [], 60 / doc["bpm"] * RATE / M.BEAT * (4 / doc["unit"] if doc["unit"] != 4 else 1)
    late = Counter()
    for t in X.heard(doc):
        if t["kind"] != "notes":
            continue
        v, ns = X._Voices(doc, t), notes_of(doc, t)
        off = np.abs(np.sort(v.start) - np.array([M.at(doc, s) for s, _n, _p in ns])) if ns else np.zeros(1)
        drift = abs(M.at(doc, ns[-1][0]) - ns[-1][0] * one) if ns and doc["unit"] == 4 else 0
        if max(off.max(), drift) > LIMITS["rejilla"]:
            bad.append(("rejilla", f"{t['name']}: se va {max(off.max(), drift):.0f} muestras"))
        half = v.ins.attack / 2
        late = sum(1 for h in v.held if half > LIMITS["tarde"] * h)
        if late:
            bad.append(("tarde", f"{t['name']}: {late} notas acaban antes de llegar a la mitad de su fuerza"))
    return bad


# ------------------------------------------------------------------ lo que suena
def places(doc: dict, bars: int = 4) -> list[tuple]:
    """(nombre, desde, hasta) en pasos: cuatro compases de cada parte distinta, o la canción a trozos si no tiene partes."""
    b, out, seen = M.bar(doc), [], set()
    for s in doc["sections"] or [dict(name=f"compás {i // b + 1}", start=i, len=4 * b) for i in range(0, M.length(doc), 4 * b)]:
        if s["name"] not in seen or not doc["sections"]:
            seen.add(s["name"])
            out.append((s["name"], s["start"], min(s["start"] + min(s["len"], bars * b), M.length(doc))))
    return out


def sound(doc: dict, pcm=None) -> tuple[list[tuple], dict]:
    bad, m, info = [], X.Mixer(doc, pcm), {}                            # info: LUFS de cada parte y, con «·», los márgenes
    seen, frames, gone = Counter(), Counter(), {}
    kick, bass_e, other = [], [], defaultdict(list)
    peak = 0.0
    for name, s0, s1 in places(doc):
        a, n = M.at(doc, s0), M.at(doc, s1) - M.at(doc, s0)
        if n < WIN:
            continue
        stems = {t["id"]: (t, x) for t, x in m.tracks(a, n)}
        if not stems:
            bad.append(("parte", f"{name}: no suena nada"))
            continue
        full = sum(x for _t, x in stems.values())                         # la sala apenas suma y es lo que más tarda
        peak = max(peak, float(np.abs(full).max()))
        q = SL.Meter()
        q.feed(full)
        info[name] = q.lufs()
        e = {k: spectra(x) for k, (_t, x) in stems.items()}
        everything = sum(e.values())
        bass = next((k for k, (t, _x) in stems.items() if t.get("instrument") == "bass"), None)
        lows = {k: low(x) for k, (_t, x) in stems.items()}
        floor = np.percentile(everything.sum(1), 90) * 1e-4                # 40 dB por debajo de la mezcla ya no cuenta como oírse
        for k, (t, x) in stems.items():
            rest = everything - e[k]
            rest = np.maximum(rest, np.maximum(np.pad(rest, ((0, 0), (1, 0)))[:, :-1] * .1, np.pad(rest, ((0, 0), (0, 1)))[:, 1:] * .01))       # lo fuerte tapa también a sus vecinas
            on = e[k].sum(1) > everything.sum(1).max() * 1e-5
            frames[t["name"]] += int(on.sum())
            seen[t["name"]] += int((on & ((e[k] > .25 * rest) & (e[k] > floor)).any(1)).sum())
            side = rms(x.mean(1)) / max(np.sqrt((x ** 2).mean()), 1e-9)
            gone[t["name"]] = min(gone.get(t["name"], 0), db(side))
            if t["kind"] == "notes" and t["instrument"] != M.DRUMS:
                here = np.array([M.at(doc, s) - a for s, _n, _p in notes_of(doc, t)])
                c = clicks(x, here)
                if c:
                    bad.append(("chasquido", f"{t['name']} en {name}: {c}"))
            if bass and k != bass and t.get("instrument") != M.DRUMS:
                other[t["name"]].append((rms(lows[k]), rms(lows[bass])))
            if bass and t.get("instrument") == M.DRUMS:
                for s, _n, p in notes_of(doc, t):
                    i = M.at(doc, s) - a
                    if p == 36 and 0 <= i < n - 4800:
                        kick.append(rms(lows[k][i // SLOW:(i + 4800) // SLOW]))
                        bass_e.append(rms(lows[bass][i // SLOW:(i + 4800) // SLOW]))
    for name, f in frames.items():
        info["·se_oye"] = min(info.get("·se_oye", 1), seen[name] / max(f, 1))
        if f and seen[name] / f < LIMITS["se_oye"]:
            bad.append(("se_oye", f"{name}: solo sobresale el {seen[name] / f:.0%} de su tiempo"))
    for name, v in gone.items():
        if v < LIMITS["mono"]:
            bad.append(("mono", f"{name}: pierde {-v:.0f} dB en mono"))
    for name, rows in other.items():
        v = db(np.mean([r[0] for r in rows])) - db(np.mean([r[1] for r in rows]))
        info["·graves"] = max(info.get("·graves", -99), v)
        if v > LIMITS["graves"]:
            bad.append(("graves", f"{name}: a {v:+.0f} dB del bajo por debajo de 120 Hz"))
    if kick:
        v = float(np.median([db(k) - db(b) for k, b in zip(kick, bass_e) if b > 1e-4] or [0]))
        info["·bombo"] = v
        if v < LIMITS["bombo"]:
            bad.append(("bombo", f"el bombo queda {-v:.0f} dB por debajo del bajo"))
    if db(peak) - SL.CEILING > LIMITS["limitador"]:
        bad.append(("limitador", f"la mezcla llega a {db(peak):+.1f} dB: el limitador baja {db(peak) - SL.CEILING:.1f}"))
    order = [s["name"] for s in doc["sections"]]
    for x, y in {(x, y) for x, y in zip(order, order[1:]) if x in info and y in info}:
        if abs(info[x] - info[y]) > LIMITS["parte"]:
            bad.append(("parte", f"de {x} a {y} cambia {info[y] - info[x]:+.0f} dB"))
    if {"Verso", "Estribillo"} <= info.keys() and info["Estribillo"] - info["Verso"] < LIMITS["estribillo"]:
        bad.append(("estribillo", f"solo {info['Estribillo'] - info['Verso']:+.1f} dB sobre el verso: no se nota al entrar"))
    n = m.total()
    if n and np.abs(m.read(max(0, n - 96), min(n, 96))).max() > LIMITS["cola"]:
        bad.append(("cola", "acaba sin haberse callado"))
    for t in X.heard(doc):                                             # los sonidos de un archivo, por los bordes
        for p in t["parts"] if t["kind"] == "audio" and pcm else ():
            for side, a in enumerate((M.at(doc, p["start"]), M.at(doc, p["start"]) + p["dur"] - 1)):
                x = np.zeros((1, 2), np.float32)
                m._sounds(dict(t, parts=[p]), x, a)
                if (p["id"], side) not in m.joined and np.abs(x).max() > .02:
                    bad.append(("chasquido", f"{t['name']}: {'acaba' if side else 'empieza'} de golpe"))
    return bad, info


def review(doc: dict, pcm=None) -> tuple[list[tuple], dict]:
    got, info = sound(doc, pcm)
    return theory(doc) + timing(doc) + got, info


# ------------------------------------------------------------------ los sonidos, uno a uno
def instruments(keys=None) -> list[tuple]:
    bad = []
    for key in keys or Y.INSTRUMENTS:
        ins = Y.INSTRUMENTS[key]
        if ins.way == "hit":
            for p in Y.KIT:
                x = Y.tone(key, p)
                v = db(rms(x.mean(1)) / np.sqrt((x ** 2).mean()))
                if v < LIMITS["mono"]:
                    bad.append(("mono", f"{Y.KIT[p][0]}: pierde {-v:.0f} dB"))
                if np.abs(x[-48:]).max() > .003:
                    bad.append(("cola", f"{Y.KIT[p][0]}: acaba cortado"))
            continue
        lost, loud = [], []
        for p in range(*((28, 60) if key == "bass" else (43, 90))):
            x = Y.tone(key, p)
            y = x[:RATE] if ins.way == "ring" else np.concatenate([x] * (RATE // len(x) + 2))[:RATE]
            f = np.fft.rfft(y * np.hanning(len(y))[:, None], axis=0)
            w = np.fft.rfftfreq(len(y), 1 / RATE)
            near = np.abs(w - Y.hz(p)) < max(4, Y.hz(p) * .02)
            one = np.sqrt((np.abs(f[near]) ** 2).sum(0).mean())
            both = np.sqrt((np.abs(f[near].mean(1)) ** 2).sum())
            lost.append((db(both / one), p))
            pitch = w[near][np.abs(f[near]).sum(1).argmax()]
            if abs(1200 * np.log2(pitch / Y.hz(p))) > 1200 * np.log2(1 + 2.7 / Y.hz(p)):
                bad.append(("afinado", f"{ins.name} {H.note_name(p)}: {pitch:.1f} Hz en vez de {Y.hz(p):.1f}"))
            q = SL.Meter()
            q.feed(np.asarray(y, np.float32))
            loud.append(q.lufs())
            z = np.concatenate([x[-2000:], x[:2000]]) if ins.way == "loop" else x
            if clicks(z, np.array([0, len(z)]) if ins.way == "ring" else np.zeros(0)):
                bad.append(("chasquido", f"{ins.name} {H.note_name(p)}"))
        worst = [(v, p) for v, p in lost if v < LIMITS["mono_nota"]]
        if worst:
            bad.append(("mono_nota", f"{ins.name}: {len(worst)} de {len(lost)} notas pierden la fundamental en mono; la peor, {H.note_name(min(worst)[1])}, {-min(worst)[0]:.0f} dB"))
        step = max(abs(a - b) for a, b in zip(loud, loud[1:]))
        if step > 3:
            bad.append(("igualdad", f"{ins.name}: dos notas seguidas cambian {step:.1f} dB"))
    return bad


def _one(job):
    style, k = job
    doc = M.new_project()
    MS.begin(doc, MS.draw(style, random.Random(k)))
    MS.level(doc)
    return style, k, *review(doc)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Revisión técnica de canciones de MUSIC")
    p.add_argument("canciones", nargs="*")
    p.add_argument("-n", type=int, default=10, help="canciones por estilo")
    p.add_argument("--desde", type=int, default=0, help="la primera")
    p.add_argument("--instrumentos", action="store_true")
    p.add_argument("--todo", action="store_true", help="enseña cada fallo, no solo dos de cada")
    a = p.parse_args(argv)
    t0, rows = time.perf_counter(), []
    if a.canciones:
        import flow_store as FS
        for path in a.canciones:
            import json
            with open(path, encoding="utf-8") as f:
                doc = M.normalize(json.load(f))
            got, info = review(doc, X.files(FS.config_dir()) if hasattr(FS, "config_dir") else None)
            print(f"{os.path.basename(path)}: " + " · ".join(f"{k} {v:.0f}" for k, v in info.items() if k[0] != "·") + " LUFS")
            rows += [("", 0, k, w) for k, w in got]
    else:
        jobs = [] if a.instrumentos else [(s, k) for s in MS.STYLES for k in range(a.desde, a.desde + a.n)]
        per = defaultdict(list)
        with ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as ex:
            sounds = [ex.submit(instruments, [k]) for k in Y.INSTRUMENTS]
            for style, k, got, info in ex.map(_one, jobs, chunksize=4):
                rows += [(style, k, *g) for g in got]
                per[style].append(info)
            rows += [("sonidos", 0, k, w) for f in sounds for k, w in f.result()]
        if per:
            for style, infos in per.items():
                names = [n for n in ("Intro", "Verso", "Estribillo", "Puente", "Final") if any(n in i for i in infos)]
                print(f"{style:8}" + "  ".join(f"{n} {np.mean([i[n] for i in infos if n in i]):.1f}" for n in names) + " LUFS")
                print("        lo peor: " + ", ".join(f"{n[1:]} {f([i[n] for i in infos if n in i]):.2f}" for n, f in (("·se_oye", min), ("·bombo", min), ("·graves", max))
                                                   if any(n in i for i in infos)))
    kinds = defaultdict(list)
    for r in rows:
        kinds[r[2]].append(r)
    for kind, rs in sorted(kinds.items(), key=lambda x: -len(x[1])):
        print(f"\n✗ {kind}: {len({(s, k) for s, k, *_ in rs})} canciones  " + ", ".join(f"{s} {c}" for s, c in Counter(s for s, *_ in rs).items()))
        for s, k, _w, what in rs if a.todo else rs[:4]:
            print(f"    {s} {k}: {what}")
    print(f"\n{'Todo dentro de los límites' if not rows else f'{len(rows)} avisos'} en {time.perf_counter() - t0:.0f} s. Medido, no escuchado.")
    return 1 if rows else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Mide el revelado de Studio con imágenes sintéticas (rampas, carta de color, bordes, neblina y ruido).

    python tools/medir_studio.py            # tabla de medidas en la consola
    python tools/medir_studio.py --json f   # además, las medidas en un JSON (para comparar dos versiones)
    python tools/medir_studio.py --memoria  # además, 24 MP en sRGB y en ProPhoto, cada uno en su proceso (S7)

No usa fotos: todo se genera aquí, con semilla fija. Lo que mide (docs/hoja_de_ruta/modulos_pendientes.md, S1):
- curva base: monotonía, gris medio, dónde llega a blanco, cuánto se quema al subir la exposición;
- color: desvío de tono (OkLab) de la carta con los ajustes por defecto y con saturación;
- luces/sombras, claridad y textura: halo junto a un borde fuerte y detalle conservado;
- neblina: error frente a la escena sin neblina;
- nitidez y ruido: halo, ganancia en detalle fino, PSNR, tiempo y si la vista (proxy) se parece a la exportación.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import color_spaces as CS  # noqa: E402
import studio_engine as SE  # noqa: E402

# ColorChecker clásico en sRGB 8 bits (valores publicados por BabelColor, D50→sRGB)
CHECKER = [(115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177), (103, 189, 170),
           (214, 126, 44), (80, 91, 166), (193, 90, 99), (94, 60, 108), (157, 188, 64), (224, 163, 46),
           (56, 61, 150), (70, 148, 73), (175, 54, 60), (231, 199, 31), (187, 86, 149), (8, 133, 161),
           (243, 243, 242), (200, 200, 200), (160, 160, 160), (122, 122, 121), (85, 85, 85), (52, 52, 52)]


def lin(srgb8):
    return SE._lin(np.asarray(srgb8, np.float32) / 255.0)


def ramp(w=1400, h=8, lo=-10.0, hi=4.0):
    ev = np.linspace(lo, hi, w, dtype=np.float32)
    y = 0.18 * 2 ** ev
    return np.repeat(np.repeat(y[None, :, None], h, 0), 3, 2).astype(np.float32), ev


def chart(p=40):
    c = np.array([lin(v) for v in CHECKER], np.float32).reshape(4, 6, 3)
    return np.repeat(np.repeat(c, p, 0), p, 1)


def texture(h, w, seed=1, amp=0.25):
    """Detalle fino (en EV) repetible: ruido rosa suave."""
    rng = np.random.default_rng(seed)
    n = rng.standard_normal((h, w)).astype(np.float32)
    n = cv2.GaussianBlur(n, (0, 0), 1.2)
    return n / (n.std() + 1e-6) * amp


def step_scene(h=600, w=900, dark=-4.0, bright=2.0, tex=True):
    """Mitad izquierda oscura y derecha clara con textura fina: para halos y detalle."""
    ev = np.where(np.arange(w)[None, :] < w // 2, dark, bright).astype(np.float32) * np.ones((h, 1), np.float32)
    if tex:
        ev = ev + texture(h, w)
    y = 0.18 * 2 ** ev
    return np.repeat(y[..., None], 3, 2).astype(np.float32)


def L(img):  # luminancia sRGB codificada
    return 0.2126 * img[..., 0] + 0.7152 * img[..., 1] + 0.0722 * img[..., 2]


def oklab_of_srgb(y):
    return SE.to_oklab(SE._lin(np.clip(y, 0, 1)))


def render(x, **kw):
    return SE.render(x, SE.new_settings(**kw))


def halo(out, w, band=(12, 60)):
    """Halo junto al borde: diferencia media entre la franja pegada al borde y la lejana, en cada lado (L 0..1)."""
    l = L(out).mean(0)
    m = w // 2
    a0, a1 = band
    near_d, far_d = l[m - a0:m - 2].mean(), l[m - a1 * 3:m - a1].mean()
    near_b, far_b = l[m + 2:m + a0].mean(), l[m + a1:m + a1 * 3].mean()
    return float(abs(near_d - far_d) + abs(near_b - far_b))


def detail(out, w, side):
    """Desviación de L (codificada) en el centro de una mitad: el detalle que queda."""
    l = L(out)
    q = w // 4 if side == "dark" else 3 * w // 4
    return float(l[100:-100, q - 80:q + 80].std())


def measure() -> dict:
    r = {}
    # --- curva base
    rp, ev = ramp()
    base = L(render(rp, sharpen=0, nr_color=0))[0]
    d = np.diff(base)
    r["curva.monotona"] = bool((d >= -1e-6).all())
    r["curva.gris_0EV"] = round(float(np.interp(0.0, ev, base)), 4)
    r["curva.EV_blanco"] = round(float(ev[np.argmax(base >= 0.995)]) if (base >= 0.995).any() else 99.0, 2)
    r["curva.pendiente_luces"] = round(float((base[ev > 2.5][0] - base[ev > 2.0][0]) / 0.5), 4)
    for e in (1, 2):
        o = L(render(rp, exposure=e, sharpen=0, nr_color=0))[0]
        r[f"curva.quemado_+{e}EV"] = round(float((o >= 0.995).mean()), 4)
    for k in ("contrast", "whites", "blacks"):
        for v in (-100, 100):
            o = L(render(rp, sharpen=0, nr_color=0, **{k: v}))[0]
            r[f"curva.{k}{v:+d}.monotona"] = bool((np.diff(o) >= -1e-6).all())
    # --- color
    ch = chart()
    ref = SE.to_oklab(ch)
    for name, kw in (("defecto", {}), ("sat+50", {"saturation": 50}), ("vib+50", {"vibrance": 50})):
        o = oklab_of_srgb(render(ch, sharpen=0, nr_color=0, **kw))
        sel = np.hypot(ref[..., 1], ref[..., 2]) > 0.03
        dh = np.abs(np.angle(np.exp(1j * (np.arctan2(o[..., 2], o[..., 1]) - np.arctan2(ref[..., 2], ref[..., 1])))))
        r[f"color.{name}.desvio_tono_grados"] = round(float(np.degrees(dh[sel]).mean()), 2)
        gr = o[120:, :, :][..., 1:]  # fila de grises (la 4.ª de la carta)
        r[f"color.{name}.grises_croma"] = round(float(np.hypot(gr[..., 0], gr[..., 1]).mean()), 5)
    # --- luces, sombras, claridad, textura (borde fuerte con textura)
    sc = step_scene()
    W = sc.shape[1]
    neutral = render(sc, sharpen=0, nr_color=0)
    r["tono.neutro.halo"] = round(halo(neutral, W), 4)
    for k, v in (("shadows", 100), ("highlights", -100), ("clarity", 100), ("clarity", -100), ("texture", 100),
                 ("texture", -100)):
        o = render(sc, sharpen=0, nr_color=0, **{k: v})
        r[f"tono.{k}{v:+d}.halo"] = round(halo(o, W), 4)
        r[f"tono.{k}{v:+d}.detalle_oscuro"] = round(detail(o, W, "dark") / max(detail(neutral, W, "dark"), 1e-6), 3)
        r[f"tono.{k}{v:+d}.detalle_claro"] = round(detail(o, W, "bright") / max(detail(neutral, W, "bright"), 1e-6), 3)
    # --- neblina: escena J con velo A(1-t)
    J = render(chart(30), sharpen=0, nr_color=0)  # algo con color
    Jl = SE._lin(J)
    hh, ww = Jl.shape[:2]
    t = np.linspace(0.45, 0.8, ww, dtype=np.float32)[None, :, None] * np.ones((hh, 1, 1), np.float32)
    hazy = Jl * t + 0.9 * (1 - t)
    for v in (0, 50, 100):
        o = SE._lin(render(hazy * 0.18 / max(float(SE.E._luma(hazy).mean()), 1e-6), dehaze=v, sharpen=0,
                           nr_color=0))
        # contraste local recuperado: desviación de los parches, relativa a la de la escena sin velo
        r[f"neblina.{v}.contraste"] = round(float(SE.E._luma(o).std() / max(SE.E._luma(Jl).std(), 1e-6)), 3)
    o = render(hazy, dehaze=-60, sharpen=0, nr_color=0)
    r["neblina.-60.mas_claro"] = bool(L(o).mean() > L(render(hazy, sharpen=0, nr_color=0)).mean())
    # --- nitidez: borde liso y detalle fino
    ed = step_scene(300, 600, -1.5, 0.5, tex=False)
    ed = cv2.GaussianBlur(ed, (0, 0), 1.0)
    for v in (40, 100, 150):
        o = L(render(ed, sharpen=v, nr_color=0))
        n0 = L(render(ed, sharpen=0, nr_color=0))
        prof, p0 = o.mean(0), n0.mean(0)
        r[f"nitidez.{v}.sobreimpulso"] = round(float(max(prof.max() - p0.max(), p0.min() - prof.min())), 4)
        r[f"nitidez.{v}.pendiente_borde"] = round(float(np.abs(np.diff(prof)).max() /
                                                     max(np.abs(np.diff(p0)).max(), 1e-6)), 3)
    fine = (0.18 * 2 ** texture(400, 400, 3, 0.4))[..., None].repeat(3, 2).astype(np.float32)
    f0 = render(fine, sharpen=0, nr_color=0)
    for v in (40, 100):
        r[f"nitidez.{v}.ganancia_detalle"] = round(float(L(render(fine, sharpen=v, nr_color=0)).std() / L(f0).std()), 3)
    # --- ruido: escena con bordes y ruido gaussiano en lineal (más en sombras, como un sensor)
    rng = np.random.default_rng(7)
    clean = chart(60)
    clean = clean * 0.5
    sig = 0.004 + 0.06 * np.sqrt(np.maximum(clean, 0))
    noisy = np.maximum(clean + rng.standard_normal(clean.shape).astype(np.float32) * sig * 0.35, 0)
    ref_o = render(clean, sharpen=0, nr_color=0)
    for kw in ({"nr_luma": 0, "nr_color": 0}, {"nr_luma": 50, "nr_color": 0}, {"nr_luma": 0, "nr_color": 50},
               {"nr_luma": 50, "nr_color": 50}):
        t0 = time.perf_counter()
        o = render(noisy, sharpen=0, **kw)
        dt = time.perf_counter() - t0
        mse = float(((o - ref_o) ** 2).mean())
        tag = f"ruido.l{kw['nr_luma']}c{kw['nr_color']}"
        r[tag + ".psnr"] = round(10 * math.log10(1 / max(mse, 1e-12)), 2)
        r[tag + ".seg"] = round(dt, 2)
        # borde conservado: pendiente media entre parches (que la reducción no emborrone)
        lo = L(o)
        r[tag + ".borde"] = round(float(np.abs(np.diff(lo[:, 50:70], axis=1)).max(1).mean()), 4)
    # --- vista frente a exportación: la misma escena a 3× y a 1×; ¿se parecen al reducir?
    big = np.maximum(cv2.resize(noisy, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST) +
                     rng.standard_normal((noisy.shape[0] * 3, noisy.shape[1] * 3, 3)).astype(np.float32) * 0.0, 0)
    big = np.maximum(cv2.resize(clean, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC), 0)
    sigb = 0.004 + 0.06 * np.sqrt(np.maximum(big, 0))
    big = np.maximum(big + rng.standard_normal(big.shape).astype(np.float32) * sigb * 0.35, 0)
    small = cv2.resize(big, None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
    for kw in ({"sharpen": 60}, {"nr_luma": 50}, {"nr_color": 60}, {"clarity": 60}, {"texture": 60}):
        full = render(big, **dict({"sharpen": 0, "nr_color": 0}, **kw))
        nat = max(big.shape[:2])
        prx = SE.render(small, SE.new_settings(**dict({"sharpen": 0, "nr_color": 0}, **kw)), native=nat)
        red = cv2.resize(full, (prx.shape[1], prx.shape[0]), interpolation=cv2.INTER_AREA)
        ref = cv2.resize(render(big, sharpen=0, nr_color=0), (prx.shape[1], prx.shape[0]),
                         interpolation=cv2.INTER_AREA)
        refp = SE.render(small, SE.new_settings(sharpen=0, nr_color=0), native=nat)
        # efecto del ajuste en la vista frente a su efecto en la exportación reducida
        ef, ep = red - ref, prx - refp
        k = next(iter(kw))
        r[f"vista.{k}.relacion"] = round(float(np.abs(ep).mean() / max(np.abs(ef).mean(), 1e-6)), 3)
    # --- tiempo a 24 MP con ajustes habituales
    big = np.repeat(np.repeat(chart(25), 40, 0), 40, 1)[:4000, :6000]
    big = np.ascontiguousarray(big)
    t0 = time.perf_counter()
    SE.render(big, SE.new_settings(shadows=30, highlights=-30, clarity=20, texture=10, nr_luma=20, sharpen=40))
    r["tiempo.24MP.seg"] = round(time.perf_counter() - t0, 1)
    if "--memoria" in sys.argv:  # cada espacio de trabajo en su proceso: tiempo y pico de memoria (S7)
        for ws in ("srgb", "prophoto"):
            out = subprocess.run([sys.executable, os.path.abspath(__file__), "--caso", ws], capture_output=True,
                                 text=True, check=True).stdout.split()
            r[f"memoria.24MP.{ws}.seg"], r[f"memoria.24MP.{ws}.MB"] = float(out[-2]), float(out[-1])
    return r


def caso(ws: str) -> None:
    """Un revelado de 24 MP (sin recortar con espacio amplio) en este proceso: segundos y pico de memoria."""
    from medir_exportar_studio import peak_mb
    big = np.ascontiguousarray(np.repeat(np.repeat(chart(25), 40, 0), 40, 1)[:4000, :6000])
    if ws != "srgb":
        big[:400] = CS.convert(np.array([[[0.05, 0.6, 0.05]]], np.float32), "prophoto", "srgb")[0, 0] * 0.6
    base = peak_mb()
    t0 = time.perf_counter()
    SE.render(big, SE.new_settings(ws=ws, shadows=30, highlights=-30, clarity=20, texture=10, nr_luma=20,
                                   sharpen=40, saturation=20))
    print(round(time.perf_counter() - t0, 1), round(peak_mb() - base))


def main():
    if "--caso" in sys.argv:
        return caso(sys.argv[sys.argv.index("--caso") + 1])
    r = measure()
    w = max(len(k) for k in r)
    for k, v in r.items():
        print(f"{k:<{w}}  {v}")
    if "--json" in sys.argv:
        with open(sys.argv[sys.argv.index("--json") + 1], "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()

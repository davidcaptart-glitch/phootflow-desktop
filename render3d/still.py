"""La imagen de una toma, por muestras: la escena se pinta muchas veces y se hace la media (rasterizado, sin trazar rayos).

Cada muestra mueve un poco el píxel (bordes limpios), el punto del objetivo (desenfoque de verdad), el de cada luz (sombras
suaves) y mira la luz del entorno desde otro sitio (los rincones y lo que apoya en el suelo se oscurecen). Lo que no hace:
reflejos de unos objetos en otros, refracción ni luz rebotada; eso es la calidad «Final» (D-186). Salvo en las piedras talladas
(`pbr.gem_planes`): refractan, ven el metal que las sujeta y ese metal las refleja (`SceneRenderer.look_around`).

    s = Still(renderer, sc, shot, samples)      # con el contexto activo, como todo lo demás
    while s.step(): …                           # una muestra; se puede dejar en cualquier momento
    img = s.image()                             # también a medias, para enseñarlo

Con `shot["region"]` solo se pinta esa zona: los mismos píxeles que tendría en la imagen entera (`size` es siempre el de la
entera), con la luz medida en todo el encuadre.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLVertexArrayObject

from render3d import envmap as EM
from render3d import gl as RG
from render3d import glsl as SL
from render3d import lights as LT
from render3d import exploded as EX
from render3d import plate as PL
from render3d import reflection as RF
from render3d import scene as SC
from render3d import shots as SH

QUALITY = {"draft": ("Borrador", 24), "normal": ("Normal", 256)}
RGBA16F, RGBA32F, RGBA8 = 0x881A, 0x8814, 0x8058
GROUND = 0.35                                # lo que devuelve el suelo de la luz que le llega
WHITE = 0.42                                 # lo que refleja la arcilla de `pbr`
BASE = {"grid": False, "edges": False, "mode": "shaded", "xray": False, "bg": "", "env": "", "matte": None, "depth": None}

OUT = """
#version 330 core
in vec2 vAt;
out vec4 frag;
uniform sampler2D uTex;
uniform float uK;                        // entre cuántas muestras
uniform int uWhat;                       // 0 sumar, 1 imagen, 2 luz (en escala logarítmica, para medir), 3 lo que pasa del blanco
uniform vec4 uBg;
uniform sampler2D uShade, uPlate;        // la sombra suelta y tu foto (`render3d.plate`)
uniform float uShadeK;                   // cuánto oscurece; negativo = no hay
uniform vec4 uPlateM;                    // qué trozo de la foto; w = 0 no hay
vec3 tone(vec3 c) {
    c *= 1.15;
    c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
    return pow(c, vec3(1.0 / 2.2));
}
""" + SL.VIEW + SL.GRAD + """
void main() {
    vec4 c = texelFetch(uTex, ivec2(gl_FragCoord.xy), 0) * uK;
    if (uWhat == 0) { frag = c; return; }
    if (c.a > 1e-5) c.rgb /= c.a;
    if (uWhat == 2) { frag = vec4(vec3((log2(max(dot(c.rgb, vec3(0.2126, 0.7152, 0.0722)), 1e-3)) + 10.0) / 20.0), 1.0); if (c.a < 0.5) frag.rgb = vec3(0.0); return; }
    if (uWhat == 3) {
        float m = max(c.r, max(c.g, c.b)), e = max(m - 1.0, 0.0);
        frag = vec4(c.rgb / max(m, 1e-6) * e / (e + 2.0) * clamp(c.a, 0.0, 1.0), 1.0);      // con 8 bits basta: luego se desenfoca
        return;
    }
    float a = clamp(c.a, 0.0, 1.0), A = a + uBg.a * (1.0 - a);
    vec3 back = uGA.w > 0.5 ? gradient(vAt * 2.0 - 1.0) : uBg.rgb;
    vec3 q = shown(c.rgb) * a + back * uBg.a * (1.0 - a);
    if (uShadeK >= 0.0 || uPlateM.w > 0.0) {
        float s = uShadeK > 0.0 ? uShadeK * (1.0 - pow(clamp(1.0 - texelFetch(uShade, ivec2(gl_FragCoord.xy), 0).a * uK, 0.0, 1.0), 1.0 / 2.2)) : 0.0;
        if (uPlateM.w > 0.0) {
            vec2 at = uPlateM.xy + (uGF.xy + (vAt * 2.0 - 1.0) * uGF.zw) * uPlateM.zw;
            q = shown(c.rgb) * a + texture(uPlate, vec2(at.x, 1.0 - at.y)).rgb * (1.0 - s) * (1.0 - a);
            A = 1.0;
        } else A = a + s * (1.0 - a);
    }
    // un poco de grano por debajo de un nivel: los fondos degradados salen sin escalones
    float n = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5;
    frag = vec4(clamp(q + n / 255.0, 0.0, A), A);
}
"""


class SampleCam:
    """La cámara de la toma desde otro punto del objetivo (`lens`, mm) y con el píxel movido (`px`, en −1…1 de la imagen).
    Con `crop` = (centro x, centro y, parte x, parte y, proporción de la entera), solo ese trozo del encuadre."""
    view = "persp"

    def __init__(self, cam, lens=(0.0, 0.0), focus: float = 1.0, px=(0.0, 0.0), crop=None):
        self.cam, self.s, self.focus, self.px, self.ortho, self.crop = cam, lens, focus, px, cam.ortho, crop
        self.dist, self.half = cam.dist, cam.half * (crop[3] if crop else 1)

    def eye(self):
        r, u, _b = self.cam.axes()
        return self.cam.eye() + r * self.s[0] + u * self.s[1]

    def axes(self):
        return self.cam.axes()

    def matrices(self, aspect: float):
        p, v = self.cam.matrices(self.crop[4] if self.crop else aspect)
        p, move = p.copy(), np.eye(4)
        move[:2, 3] = -np.asarray(self.s, float)
        for i in (0, 1):
            if self.ortho:
                p[i, 3] += self.px[i]
            else:                                              # lo enfocado no se mueve; lo demás, según lo lejos que esté
                p[i, 2] -= p[i, i] * self.s[i] / self.focus + self.px[i]
        if self.crop:
            cx, cy, sx, sy, _a = self.crop
            cut = np.diag([1 / sx, 1 / sy, 1.0, 1.0])
            cut[:2, 3] = -cx / sx, -cy / sy
            p = cut @ p
        return p, move @ v

    def ray_back(self, aspect: float):
        r, u, b = self.cam.axes()
        t = self.cam.half / self.dist
        cx, cy, aspect = (self.crop[0], self.crop[1], self.crop[4]) if self.crop else (0.0, 0.0, aspect)
        return b + r * (self.s[0] / self.focus + (self.px[0] - cx) * t * aspect) + u * (self.s[1] / self.focus + (self.px[1] - cy) * t)


def pattern(n: int, lights: int, seed: int = 7) -> list[dict]:
    """Las `n` muestras: cada cosa bien repartida y sin que unas vayan al compás de otras. Siempre las mismas."""
    rng, g, i = np.random.default_rng(seed), 1.32471795724, np.arange(n) + 0.5
    r2 = np.column_stack([(i / g) % 1, (i / g / g) % 1])                      # reparto R2 en el cuadrado
    turn = i * math.pi * (3 - math.sqrt(5))
    disc = np.sqrt(i / n)[:, None] * np.column_stack([np.cos(turn), np.sin(turn)])
    y = 1 - 2 * i / n
    ball = np.column_stack([np.sqrt(1 - y * y) * np.cos(turn), y, np.sqrt(1 - y * y) * np.sin(turn)])
    mix = lambda a: a[rng.permutation(n)]  # noqa: E731
    px, lens, sky, li = mix(r2), mix(disc), mix(ball), [mix(r2) for _ in range(lights)]
    tent = np.where(px < 0.5, np.sqrt(2 * px) - 1, 1 - np.sqrt(np.maximum(2 - 2 * px, 0)))     # −1…1 px, más en el centro
    return [{"px": tent[k], "lens": lens[k], "sky": sky[k], "lights": [a[k] for a in li]} for k in range(n)]


class _Fbo:
    def __init__(self, f, w: int, h: int, kind: int, depth: bool = False):
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setInternalTextureFormat(kind)
        if depth:
            fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
        self.fbo = QOpenGLFramebufferObject(w, h, fmt)
        if not self.fbo.isValid():
            raise MemoryError("La tarjeta gráfica no tiene sitio para una imagen de este tamaño")


class Still:
    def __init__(self, renderer, sc: dict, shot: dict, samples: int = 160, size=None, hidden=()):
        self.r, self.f, self.n = renderer, renderer.f, max(1, int(samples))
        self.full = tuple(size or shot["size"])
        x, y, self.w, self.h = SH.region_px(shot.get("region"), *self.full)
        fw, fh = self.full
        self.crop = ((2 * x + self.w) / fw - 1, 1 - (2 * y + self.h) / fh, self.w / fw, self.h / fh, fw / fh) if (self.w, self.h) != self.full else None
        self.only = set(hidden)
        self.prog, err = RG.program(EM.FULL_VERT, OUT)
        if self.prog is None:
            raise RuntimeError(err)
        self.vao = QOpenGLVertexArrayObject()
        self.vao.create()
        self._start(sc, shot)
        self.r.opts["exposure"] = shot["exposure"] + (self.meter() if shot["auto"] else 0.0)
        self.exposure = self.r.opts["exposure"]
        self.one, self.sum = _Fbo(self.f, self.w, self.h, RGBA16F, True), _Fbo(self.f, self.w, self.h, RGBA32F)
        self.shade = [_Fbo(self.f, self.w, self.h, RGBA16F), _Fbo(self.f, self.w, self.h, RGBA32F)] if self.ground else None
        self.under = RF.Floor(self.sc, shot, self.w, self.h, self.hidden, _Fbo(self.f, self.w, self.h, RGBA16F, True)) if shot.get("mirror") else None
        self._clear()

    def _start(self, sc: dict, shot: dict) -> None:
        self.shot, self.k, self.cam = shot, 0, SH.camera(shot)
        sc = EX.dress(sc, shot, self.only)
        self.radius, self.focus = SH.lens(shot)
        cut = shot["transparent"] or PL.photo(shot) is not None
        sc = {**sc, "env": {**sc["env"], "show": sc["env"].get("show", True) and not cut}}
        self.hidden = set(self.only)
        if cut:
            self.hidden |= {n["id"] for n in sc["nodes"] if n.get("role") == "backdrop"}
        self.floor = any(n.get("role") == "backdrop" and n["id"] not in self.hidden for n in sc["nodes"])
        self.r.opts = {**self.r.opts, **BASE, "tone": "linear", "shadows": True}
        self.r.selected, self.r.faces, self.r._sel_dirty = set(), [], True
        self.r.hidden = self.hidden
        self.r.set_scene(sc)
        self.sc = sc
        self.ground = LT.subject(sc) if PL.shadow(shot) else None              # (centro, radio, altura del suelo)
        self.r.look_around()                                   # cada piedra tallada ve el metal que la sujeta, y ese metal a ella
        self.pattern = pattern(self.n, len(self.r._lights(self.r._env(self.r.opts))))

    def _clear(self) -> None:
        for t in (self.sum, *(self.shade or ())[1:]):
            t.fbo.bind()
            self.f.glClearColor(0, 0, 0, 0)
            self.f.glClear(RG.GL_COLOR_BUFFER_BIT)

    def again(self, sc: dict, shot: dict) -> None:
        """Otro fotograma del mismo tamaño: la exposición ya medida se queda, para que un vídeo no parpadee."""
        self._start(sc, shot)
        self.r.opts["exposure"] = self.exposure
        if self.under is not None and shot.get("mirror"):
            self.under.move(self.sc, shot, self.hidden)
        self._clear()

    # --- pasadas
    def _pass(self, tex: int, fbo, w: int, h: int, what: int, k: float, bg=(0, 0, 0, 0), add: bool = False, tone: str = "linear", grad=None, last: bool = False) -> None:
        from PySide6.QtGui import QVector4D
        f, p = self.f, self.prog
        fbo.bind()
        f.glViewport(0, 0, w, h)
        f.glDisable(RG.GL_DEPTH_TEST)
        f.glDisable(0x0C11)
        if add:
            f.glEnable(RG.GL_BLEND)
            f.glBlendFunc(1, 1)
        else:
            f.glDisable(RG.GL_BLEND)
        p.bind()
        f.glActiveTexture(RG.GL_TEXTURE0)
        f.glBindTexture(RG.GL_TEXTURE_2D, tex)
        p.setUniformValue1i("uTex", 0)
        p.setUniformValue1f("uK", k)
        p.setUniformValue1i("uWhat", what)
        p.setUniformValue1i("uTone", SL.TONES[tone])
        p.setUniformValue("uBg", QVector4D(*map(float, bg)))
        SL.set_grad(p, grad, self.full[0] / self.full[1], self.crop[:4] if self.crop else (0, 0, 1, 1))
        self._behind(p, last)
        self.vao.bind()
        f.glDrawArrays(RG.GL_TRIANGLES, 0, 3)
        self.vao.release()
        p.release()
        f.glBindTexture(RG.GL_TEXTURE_2D, 0)
        f.glDisable(RG.GL_BLEND)

    def _behind(self, p, on: bool) -> None:
        """La sombra suelta y tu foto, para la imagen acabada."""
        from PySide6.QtGui import QVector4D
        f, d = self.f, PL.photo(self.shot) if on else None
        shade, t = on and self.ground is not None and self.shade, self.r.plate(d["tex"]) if d else None
        for unit, name, tex in ((1, "uShade", self.shade[1].fbo.texture() if shade else 0), (2, "uPlate", t.textureId() if t else 0)):
            p.setUniformValue1i(name, unit)
            f.glActiveTexture(RG.GL_TEXTURE0 + unit)
            f.glBindTexture(RG.GL_TEXTURE_2D, tex)
        f.glActiveTexture(RG.GL_TEXTURE0)
        p.setUniformValue1f("uShadeK", float(PL.shadow(self.shot)) if shade else -1.0)
        p.setUniformValue("uPlateM", QVector4D(*(PL.placement(d, (t.width(), t.height()), self.full[0] / self.full[1]) if t else (0, 0, 0, 0))))

    def _sample(self, k: int, fbo, w: int, h: int, lens: bool = True) -> None:
        """Una muestra; sin `lens` es la de medir la luz: el encuadre entero."""
        s, crop = self.pattern[k], self.crop if lens else None
        fw, fh = self.full if lens else (w, h)
        cam = SampleCam(self.cam, s["lens"] * self.radius if lens else (0.0, 0.0), self.focus, s["px"] * [2 / fw, 2 / fh], crop)
        given = {"lights": s["lights"], "sky": s["sky"], "ground": GROUND if self.floor else -1.0}
        self.r.draw([(cam, (0, 0, w, h), None)], w, h, fbo.handle(), given)
        if lens and self.under is not None and self.shot.get("mirror"):
            self.under.draw(self.r, cam, self.one, given, RF.turn(k, self.n))

    def meter(self, side: int = 96) -> float:
        """Los EV que hacen que un objeto blanco salga blanco sin quemarse, con las luces y desde la cámara de la toma."""
        a = self.full[0] / self.full[1]
        w, h = max(8, round(side * min(1, a))), max(8, round(side * min(1, 1 / a)))
        old, hid = dict(self.r.opts), self.r.hidden
        self.r.opts.update(mode="clay", exposure=0.0, tone="linear")
        self.r.hidden = hid | {n["id"] for n in self.sc["nodes"] if n.get("role") == "backdrop"}
        env, self.sc["env"] = self.sc["env"], {**self.sc["env"], "show": False}        # la foto de detrás no cuenta
        one, total, out = _Fbo(self.f, w, h, RGBA16F, True), _Fbo(self.f, w, h, RGBA32F), _Fbo(self.f, w, h, RGBA8)
        total.fbo.bind()
        self.f.glClearColor(0, 0, 0, 0)
        self.f.glClear(RG.GL_COLOR_BUFFER_BIT)
        try:
            m = min(self.n, 12)
            for k in range(m):
                self._sample(k * self.n // m, one.fbo, w, h, False)
                self._pass(one.fbo.texture(), total.fbo, w, h, 0, 1.0, add=True)
        finally:
            self.r.opts, self.r.hidden, self.sc["env"] = old, hid, env
        self._pass(total.fbo.texture(), out.fbo, w, h, 2, 1.0 / m)
        img = out.fbo.toImage().convertToFormat(QImage.Format_Grayscale8)
        v = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine())[:, :w]
        v = v[v > 0]
        if not len(v):
            return 0.0
        return float(np.clip(math.log2(WHITE) - (np.percentile(v, 85) / 255 * 20 - 10), -8, 5))

    def step(self) -> bool:
        """Una muestra más. False cuando ya están todas."""
        if self.k >= self.n:
            return False
        self._sample(self.k, self.one.fbo, self.w, self.h)
        self._pass(self.one.fbo.texture(), self.sum.fbo, self.w, self.h, 0, 1.0, add=True)
        if self.ground and self.shade:
            c, r, y = self.ground
            self.shade[0].fbo.bind()
            self.f.glViewport(0, 0, self.w, self.h)
            self.r.catch(y, c, r)
            self._pass(self.shade[0].fbo.texture(), self.shade[1].fbo, self.w, self.h, 0, 1.0, add=True)
        self.f.glFinish()                                      # para poder parar aquí mismo
        self.k += 1
        return self.k < self.n

    def image(self) -> QImage:
        """Lo que lleva hecho. Con fondo transparente, con su canal alfa."""
        from PySide6.QtGui import QColor
        if not self.k:
            return QImage()
        out = _Fbo(self.f, self.w, self.h, RGBA8)
        c = QColor(self.sc["env"].get("bg") or self.r._env(self.r.opts)["bg"])
        bg = (0, 0, 0, 0) if self.shot["transparent"] else (c.redF(), c.greenF(), c.blueF(), 1)
        self._pass(self.sum.fbo.texture(), out.fbo, self.w, self.h, 1, 1.0 / self.k, bg, tone=self.shot["tone"],
                   grad=None if self.shot["transparent"] else self.sc["env"].get("grad"), last=True)
        img = out.fbo.toImage().convertToFormat(QImage.Format_RGBA8888 if self.shot["transparent"] else QImage.Format_RGB888)
        return self._halo(img, out) if self.shot.get("glow") else img

    def _halo(self, img: QImage, out) -> QImage:
        """El halo de lo que brilla más que el blanco: neones, luces en un metal. Con una zona, solo cuenta lo de dentro."""
        import night_fx as NF
        self._pass(self.sum.fbo.texture(), out.fbo, self.w, self.h, 3, 1.0 / self.k)
        e = _pixels(out.fbo.toImage().convertToFormat(QImage.Format_RGB888), 3).astype(np.float32) / 255
        if e.max() < 0.02:
            return img
        light = 2 * e / np.maximum(1 - e.max(-1, keepdims=True), 0.05)
        n = 4 if img.hasAlphaChannel() else 3
        r = self.shot.get("glow_radius", SH.GLOW_RADIUS) * max(self.full) / max(self.w, self.h)
        a = NF.bloom_of(_pixels(img, n).astype(np.float32) / 255, np.minimum(light, 4.0), self.shot["glow"], r)
        b = np.ascontiguousarray(np.uint8(np.clip(a * 255 + 0.5, 0, 255)))
        return QImage(b.data, self.w, self.h, n * self.w, img.format()).copy()

    def release(self) -> None:
        self.one = self.sum = self.shade = None
        self.vao.destroy()
        if self.under is not None:
            self.under.vao.destroy()
            self.under = None
        self.r.look_around(False)
        self.r.sample = None


def _pixels(img: QImage, n: int) -> np.ndarray:
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :n * img.width()].reshape(img.height(), img.width(), n).copy()


def background(sc: dict) -> bool:
    """¿Hay algo detrás de los objetos (un fondo, una foto) que el fondo transparente quitaría?"""
    return any(n.get("role") == "backdrop" for n in SC.visible_nodes(sc)) or sc["env"].get("kind") == "photo"


def render(off, sc: dict, shot: dict, samples: int = 160, size=None, hidden=()) -> QImage:
    """De una vez, con el `pbr.SceneOffscreen` dado (pruebas y miniaturas)."""
    off.gl.make_current()
    try:
        s = Still(off.r, sc, shot, samples, size, hidden)
        while s.step():
            pass
        img = s.image()
        s.release()
        return img
    finally:
        off.gl.done()

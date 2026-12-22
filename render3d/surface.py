"""Pintor de superficies duras (vehículos, objetos) sobre OpenGL 3.3 core: la parte de `render3d` que no es tela.

Malla: el contrato común por piezas (`render3d.pick`) con, por pieza, `face` (cara cuyo arte recibe, o None) y
`shading` (`SHADINGS`). `uv` son los mm de esa cara (`proj`), así que el arte de una cara pasa de una pieza a otra
sin cortes («arte proyectado», docs/signage_studio_arquitectura.md §4).

Por cara se suben dos texturas: el **arte** (RGBA premultiplicado, fila 0 = arriba de la cara) y la **máscara de
materiales** (R cristal, G faros y pilotos, B plástico negro —rejilla, manillas—, A matrícula), con el rectángulo en
mm que cubren. Sobre cristal el arte se ve como vinilo microperforado.

Sombreados: `paint` (pintura con barniz: dos lóbulos), `vinyl` (el acabado del arte: `gloss`, `satin`, `matte`),
`chrome`, `glass` (transparente, se dibuja al final y de atrás adelante), `rubber`, `plastic`. Reflejos de un
**entorno de estudio procedural** (`ENVIRONMENTS`: degradado cielo/suelo + softboxes analíticas, sin HDR).

Estado por pieza que el pintor lee y no guarda: `hidden` (no se dibuja ni se elige), `locked` (rayado tenue) y
`selected` (varias a la vez).
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QVector3D, QVector4D
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from render3d import gl as RG
from render3d.camera import Camera, look_at, ortho
from render3d.pick import pick as pick_mesh

SHADINGS = ("paint", "vinyl", "chrome", "glass", "rubber", "plastic")
SHADE_ID = {"paint": 0, "vinyl": 0, "chrome": 1, "glass": 2, "rubber": 3, "plastic": 4}
FINISHES = {"gloss": ("Brillo", 0.06), "satin": ("Satinado", 0.32), "matte": ("Mate", 0.72)}

# entorno: cielo arriba, horizonte, suelo; softboxes = (dirección, tamaño angular en coseno, intensidad)
ENVIRONMENTS = {
    "studio": {"name": "Estudio", "top": (0.30, 0.31, 0.33), "horizon": (0.55, 0.56, 0.58), "ground": (0.07, 0.07, 0.075),
               "bg": "#2B2D31", "floor": "#3A3C41",
               "boxes": [((0.0, 1.0, 0.0), 0.93, 1.6), ((0.85, 0.45, 0.25), 0.965, 1.5), ((-0.8, 0.4, -0.3), 0.965, 1.1)],
               "key": (0.45, 0.85, 0.3), "key_i": 1.15, "amb": 0.55},
    "outdoor": {"name": "Exterior", "top": (0.32, 0.47, 0.72), "horizon": (0.78, 0.82, 0.86), "ground": (0.24, 0.23, 0.21),
                "bg": "#9DB2C8", "floor": "#8A8883",
                "boxes": [((0.35, 0.8, 0.45), 0.997, 9.0)],
                "key": (0.35, 0.8, 0.45), "key_i": 1.35, "amb": 0.7},
    "showroom": {"name": "Exposición", "top": (0.85, 0.85, 0.84), "horizon": (0.93, 0.93, 0.92), "ground": (0.55, 0.55, 0.54),
                 "bg": "#E7E7E4", "floor": "#D9D9D6",
                 "boxes": [((0.0, 1.0, 0.0), 0.9, 2.0), ((0.0, 0.3, 1.0), 0.95, 1.4), ((0.0, 0.3, -1.0), 0.95, 1.4)],
                 "key": (0.2, 0.9, 0.35), "key_i": 1.0, "amb": 0.85},
}

VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNrm;
layout(location = 2) in vec2 aUV;
layout(location = 3) in vec4 aExtra;
uniform mat4 uVP;
uniform mat4 uLVP;
out vec3 vPos;
out vec3 vNrm;
out vec2 vUV;
out vec4 vLP;
void main() {
    vPos = aPos; vNrm = aNrm; vUV = aUV;
    vLP = uLVP * vec4(aPos, 1.0);
    gl_Position = uVP * vec4(aPos, 1.0);
}
"""

FRAG = """
#version 330 core
in vec3 vPos;
in vec3 vNrm;
in vec2 vUV;
in vec4 vLP;
out vec4 frag;
uniform vec3 uEye;
uniform int uMode;          // 0 pintura, 1 cromo, 2 cristal, 3 goma, 4 plástico, 10 suelo
uniform vec3 uColor;
uniform float uMetal;       // pintura metalizada 0..1
uniform float uCoat;        // barniz 0..1
uniform float uVinylRough;  // acabado del vinilo
uniform sampler2D uArt;
uniform sampler2D uMat;
uniform int uFaceOn;
uniform int uArtOn, uMatOn;
uniform vec4 uRect;         // x0, y0, x1, y1 (mm de la cara); fila 0 = y1
uniform vec3 uEnvTop, uEnvHor, uEnvGround;
uniform vec4 uBox0, uBox1, uBox2;    // xyz dirección, w = coseno del tamaño (0 = apagada)
uniform vec3 uBoxI;
uniform vec3 uKey;
uniform float uKeyI, uAmb;
uniform sampler2D uShadow;
uniform int uUseShadow;
uniform float uTexel;
uniform float uSel, uLock, uAlpha;
uniform vec3 uFloorC;
uniform vec4 uFloorE;       // centro x, z y semiejes de la sombra de contacto
uniform float uFloorR;
uniform vec2 uFloorCenter;

vec3 toLin(vec3 c) { return pow(c, vec3(2.2)); }
float unpackD(vec4 c) { return dot(c, vec4(1.0, 1.0 / 255.0, 1.0 / 65025.0, 1.0 / 16581375.0)); }
float shadowF(vec3 N, vec3 L) {
    if (uUseShadow == 0) return 1.0;
    vec3 p = vLP.xyz / vLP.w * 0.5 + 0.5;
    if (p.z > 1.0 || p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
    float bias = (uMode == 10) ? 0.002 : max(0.004 * (1.0 - abs(dot(N, L))), 0.0015);
    float s = 0.0;
    for (int i = -2; i <= 2; i++)
        for (int j = -2; j <= 2; j++) {
            float d = unpackD(texture(uShadow, p.xy + vec2(i, j) * uTexel * 1.5));
            s += (p.z - bias > d) ? 0.0 : 1.0;
        }
    return s / 25.0;
}
float box(vec3 R, vec4 b, float soft) {
    if (b.w <= 0.0) return 0.0;
    float c = dot(R, normalize(b.xyz));
    return smoothstep(b.w - soft, b.w + (1.0 - b.w) * 0.25, c);
}
// entorno de estudio: `rough` lo difumina (los bordes de las softboxes se ensanchan y el degradado se aplana)
vec3 env(vec3 R, float rough) {
    float y = R.y;
    vec3 sky = mix(uEnvHor, uEnvTop, smoothstep(0.0, 0.75, y));
    vec3 c = mix(uEnvGround, sky, smoothstep(-0.06 - rough * 0.4, 0.02 + rough * 0.3, y));
    float soft = 0.01 + rough * 0.5;
    vec3 boxes = uBoxI.x * box(R, uBox0, soft) * vec3(1.0) + uBoxI.y * box(R, uBox1, soft) * vec3(1.0)
               + uBoxI.z * box(R, uBox2, soft) * vec3(1.0);
    c += boxes * (1.0 - rough * 0.75);
    vec3 avg = (uEnvTop + uEnvHor + uEnvGround) / 3.0 + 0.15 * (uBoxI.x + uBoxI.y + uBoxI.z) / 3.0;
    return mix(c, avg, rough * rough * 0.6);
}
vec3 tone(vec3 c) {
    c *= 1.15;
    c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
    return pow(c, vec3(1.0 / 2.2));
}
void main() {
    vec3 L = normalize(uKey);
    if (uMode == 10) {                                  // suelo: sombra del mapa + sombra de contacto
        float sh = shadowF(vec3(0.0, 1.0, 0.0), L);
        vec2 q = (vPos.xz - uFloorE.xy) / uFloorE.zw;
        float contact = 1.0 - smoothstep(0.75, 1.25, length(q));
        float r = length(vPos.xz - uFloorCenter);
        float a = 1.0 - smoothstep(uFloorR * 0.25, uFloorR, r);
        vec3 c = toLin(uFloorC) * (1.0 - 0.45 * (1.0 - sh)) * (1.0 - 0.55 * contact);
        frag = vec4(tone(c), a);
        return;
    }
    vec3 N = normalize(vNrm);
    vec3 V = normalize(uEye - vPos);
    if (dot(N, V) < 0.0) N = -N;                        // mallas sin orden de giro fiable: siempre hacia quien mira
    vec3 R = reflect(-V, N);
    float nv = max(dot(N, V), 0.0);
    float sh = shadowF(N, L);
    float nl = max(dot(N, L), 0.0);
    vec3 skyAmb = mix(uEnvGround * 1.6, mix(uEnvHor, uEnvTop, 0.5), smoothstep(-0.8, 0.8, N.y)) * uAmb * 1.8;
    int mode = uMode;
    vec3 base = toLin(uColor);
    float rough = 0.35, coat = uCoat, metal = uMetal, alpha = uAlpha;
    vec4 art = vec4(0.0);
    vec4 m = vec4(0.0);
    if (uFaceOn == 1) {
        vec2 st = vec2((vUV.x - uRect.x) / (uRect.z - uRect.x), (uRect.w - vUV.y) / (uRect.w - uRect.y));
        if (st.x >= 0.0 && st.x <= 1.0 && st.y >= 0.0 && st.y <= 1.0) {
            if (uArtOn == 1) art = texture(uArt, st);
            if (uMatOn == 1) m = texture(uMat, st);
        }
    }
    if (mode == 0) {
        if (m.r > 0.5) { mode = 2; alpha = 1.0; }
        else if (m.g > 0.5) { mode = 5; }
        else if (m.b > 0.5) { mode = 4; }
        else if (m.a > 0.5) { mode = 6; }
    }
    vec3 col;
    if (mode == 1) {                                    // cromo
        vec3 F = mix(vec3(0.75), vec3(1.0), pow(1.0 - nv, 5.0));
        col = env(R, 0.04) * F * 0.95 + vec3(uKeyI * pow(max(dot(N, normalize(L + V)), 0.0), 400.0) * sh);
    } else if (mode == 2) {                             // cristal tintado
        float F = 0.04 + 0.96 * pow(1.0 - nv, 5.0);
        vec3 tint = vec3(0.025, 0.03, 0.035);
        col = tint * (skyAmb + nl * sh) + env(R, 0.02) * mix(0.08, 1.0, F);
        if (art.a > 0.002) {                            // vinilo microperforado: deja ver a medias
            vec3 ink = toLin(art.rgb / art.a);
            col = mix(col, ink * (skyAmb + uKeyI * nl * sh) * 0.75 + env(R, 0.3) * 0.04, art.a * 0.62);
        }
        alpha = (uMode == 2) ? mix(0.55, 0.95, F) : 1.0;
    } else if (mode == 3 || mode == 4) {                // goma / plástico negro
        float rr = mode == 3 ? 0.85 : 0.5;
        vec3 b = mode == 3 ? vec3(0.018) : vec3(0.028);
        float F = 0.04 + 0.5 * pow(1.0 - nv, 5.0);
        col = b * (skyAmb + uKeyI * nl * sh) + env(R, rr) * F * (1.0 - rr * 0.6);
    } else if (mode == 5) {                             // faros y pilotos: lente clara sobre un fondo de reflector
        float F = 0.04 + 0.96 * pow(1.0 - nv, 5.0);
        col = vec3(0.35) * (skyAmb * 0.5 + nl * sh * 0.4) + env(R, 0.05) * mix(0.25, 1.0, F);
    } else if (mode == 6) {                             // matrícula
        col = vec3(0.8) * (skyAmb + uKeyI * nl * sh) + env(R, 0.4) * 0.03;
    } else {                                            // pintura con barniz y, encima, el vinilo
        if (art.a > 0.002) {
            vec3 ink = toLin(art.rgb / art.a);
            base = mix(base, ink, art.a);
            metal *= 1.0 - art.a;
            rough = mix(0.35, uVinylRough, art.a);
            coat = mix(coat, 1.0 - uVinylRough, art.a);
        }
        vec3 H = normalize(L + V);
        float shin = mix(60.0, 6.0, rough);
        vec3 diffC = base * (1.0 - metal);
        vec3 spec0 = mix(vec3(0.04), base, metal);
        vec3 F0 = spec0 + (1.0 - spec0) * pow(1.0 - nv, 5.0);
        col = diffC * (skyAmb + uKeyI * nl * sh * 1.1)
            + F0 * env(R, max(rough, metal * 0.25)) * mix(0.35, 1.0, 1.0 - rough)
            + uKeyI * sh * spec0 * pow(max(dot(N, H), 0.0), shin) * step(0.0, dot(N, L));
        float Fc = (0.04 + 0.96 * pow(1.0 - nv, 5.0)) * coat;      // segundo lóbulo: el barniz
        col = col * (1.0 - Fc) + env(R, 0.015) * Fc
            + coat * uKeyI * sh * pow(max(dot(N, H), 0.0), 600.0) * 2.0;
    }
    if (uLock > 0.0) {                                  // bloqueada: rayado tenue
        float d = fract((gl_FragCoord.x + gl_FragCoord.y) / 14.0);
        col = mix(col, col * 0.55, uLock * step(0.5, d) * 0.6);
    }
    if (uSel > 0.0) {
        float rim = pow(1.0 - nv, 2.0);
        col = mix(col, vec3(0.92, 0.02, 0.45), uSel * (0.15 + 0.55 * rim));
    }
    frag = vec4(tone(col), alpha);
}
"""


def _hex01(hexc: str):
    c = QColor(hexc)
    return c.redF(), c.greenF(), c.blueF()


def default_views(bbox) -> dict:
    """Vistas de siempre (yaw, pitch, fov) para un objeto con el frente hacia +Z y su izquierda hacia +X."""
    return {"three_quarter_front_l": {"yaw": 35, "pitch": 10, "fov": 30, "name": "Tres cuartos delantero"},
            "left": {"yaw": 90, "pitch": 0, "fov": 25, "name": "Lado izquierdo"},
            "right": {"yaw": -90, "pitch": 0, "fov": 25, "name": "Lado derecho"},
            "front": {"yaw": 0, "pitch": 2, "fov": 25, "name": "Frente"},
            "rear": {"yaw": 180, "pitch": 2, "fov": 25, "name": "Trasera"},
            "top": {"yaw": 90, "pitch": 80, "fov": 25, "name": "Desde arriba"},
            "three_quarter_rear_r": {"yaw": -145, "pitch": 10, "fov": 30, "name": "Tres cuartos trasero"}}


class SurfaceRenderer:
    SHADOW = 2048

    def __init__(self):
        self.ok = False
        self.err = ""
        self.items: list[dict] = []
        self.floor = None
        self.shadow_fbo = None
        self.faces: dict = {}          # cara → {"art": tex | None, "mat": tex | None, "rect": (x0, y0, x1, y1)}
        self.looks: dict = {}          # pieza → {"color", "metal", "coat", "finish", "shading"}
        self.hidden: set = set()
        self.locked: set = set()
        self.selected: set = set()
        self.opts = {"env": "studio", "shadows": True, "floor": True}
        self.center = np.zeros(3)
        self.radius = 2000.0
        self.floor_y = 0.0
        self.bbox = (np.zeros(3), np.ones(3))

    def init(self, ctx) -> bool:
        self.f = ctx.functions()
        self.prog, e1 = RG.program(VERT, FRAG)
        self.dprog, e2 = RG.program(RG.DEPTH_VERT, RG.DEPTH_FRAG)
        self.err = e1 or e2
        self.ok = self.prog is not None and self.dprog is not None
        return self.ok

    def clear(self) -> None:
        for it in self.items + ([self.floor] if self.floor else []):
            RG.destroy(it)
        self.items, self.floor = [], None

    def release(self) -> None:
        self.clear()
        self.set_faces({}, replace=True)
        self.shadow_fbo = None

    def set_faces(self, faces: dict, replace: bool = False) -> None:
        """{cara: {"art": QImage | None, "mat": QImage | None, "rect": (x0, y0, x1, y1)} o None}. Contexto activo."""
        if replace:
            for k in list(self.faces):
                if k not in faces:
                    self._drop_face(k)
        for k, val in faces.items():
            self._drop_face(k)
            if val is None:
                continue
            self.faces[k] = {"art": RG.texture(val["art"]) if val.get("art") is not None else None,
                             "mat": RG.texture(val["mat"], mipmaps=False, premultiplied=False) if val.get("mat") is not None else None,
                             "rect": tuple(map(float, val["rect"]))}

    def _drop_face(self, k) -> None:
        old = self.faces.pop(k, None)
        if old:
            for t in (old["art"], old["mat"]):
                if t is not None:
                    t.destroy()

    def set_scene(self, mesh: dict | None) -> None:
        self.clear()
        if not mesh:
            return
        for pid, pc in mesh["pieces"].items():
            it = RG.upload(self.prog, np.asarray(pc["pos"], float), np.asarray(pc["nrm"], float),
                           np.asarray(pc["uv"], float), np.asarray(pc["tri"]))
            it.update(pid=pid, face=pc.get("face"), shading=pc.get("shading", "paint"), color=pc.get("color"),
                      centroid=np.asarray(pc["pos"], float).mean(axis=0) if len(pc["pos"]) else np.zeros(3))
            self.items.append(it)
        lo, hi = (np.asarray(v, float) for v in mesh["bbox"])
        self.bbox = (lo, hi)
        self.center = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo) / 2)
        self.floor_y = float(mesh.get("floor_y", lo[1]))
        R = self.radius * 4.0
        c, fy = self.center, self.floor_y
        fp = np.array([[c[0] - R, fy, c[2] - R], [c[0] + R, fy, c[2] - R], [c[0] + R, fy, c[2] + R],
                       [c[0] - R, fy, c[2] + R]])
        self.floor = RG.upload(self.prog, fp, np.tile([0, 1.0, 0], (4, 1)), np.zeros((4, 2)),
                               np.array([[0, 2, 1], [0, 3, 2]]))

    def light_matrix(self, key) -> np.ndarray:
        d = np.asarray(key, float)
        d /= np.linalg.norm(d)
        R = self.radius * 1.5
        eye = self.center + d * R * 2
        return ortho(-R, R, -R, R, R * 0.2, R * 4) @ look_at(eye, self.center, (0, 1, 0) if abs(d[1]) < 0.95 else (0, 0, 1))

    def _look(self, it) -> dict:
        lk = dict(self.looks.get(it["pid"], {}))
        lk.setdefault("shading", it["shading"])
        lk.setdefault("color", it.get("color") or "#F2F2F0")
        return lk

    def draw(self, cam: Camera, w: int, h: int, target_fbo: int) -> None:
        f = self.f
        e = ENVIRONMENTS.get(self.opts.get("env"), ENVIRONMENTS["studio"])
        key = np.asarray(e["key"], float)
        key /= np.linalg.norm(key)
        lvp = self.light_matrix(key)
        visible = [it for it in self.items if it["pid"] not in self.hidden]
        use_shadow = bool(self.opts.get("shadows")) and bool(visible)
        if use_shadow:
            if self.shadow_fbo is None:
                self.shadow_fbo = RG.shadow_fbo(f, self.SHADOW)
            self.shadow_fbo.bind()
            f.glViewport(0, 0, self.SHADOW, self.SHADOW)
            f.glClearColor(1, 1, 1, 1)
            f.glClear(RG.GL_COLOR_BUFFER_BIT | RG.GL_DEPTH_BUFFER_BIT)
            f.glEnable(RG.GL_DEPTH_TEST)
            f.glDisable(RG.GL_BLEND)
            self.dprog.bind()
            self.dprog.setUniformValue("uLVP", RG.qmat(lvp))
            for it in visible:
                if it["shading"] == "glass":
                    continue
                it["vao"].bind()
                self.dprog.enableAttributeArray(0)
                f.glDrawArrays(RG.GL_TRIANGLES, 0, it["n"])
                it["vao"].release()
            self.dprog.release()
        f.glBindFramebuffer(RG.GL_FRAMEBUFFER, target_fbo)
        f.glViewport(0, 0, w, h)
        bg = QColor(self.opts.get("bg") or e["bg"])
        f.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        f.glClear(RG.GL_COLOR_BUFFER_BIT | RG.GL_DEPTH_BUFFER_BIT)
        f.glEnable(RG.GL_MULTISAMPLE)
        if not self.items:
            return
        proj, view = cam.matrices(w / max(h, 1))
        p = self.prog
        p.bind()
        p.setUniformValue("uVP", RG.qmat(proj @ view))
        p.setUniformValue("uLVP", RG.qmat(lvp))
        p.setUniformValue("uEye", QVector3D(*map(float, cam.eye())))
        p.setUniformValue("uEnvTop", QVector3D(*e["top"]))
        p.setUniformValue("uEnvHor", QVector3D(*e["horizon"]))
        p.setUniformValue("uEnvGround", QVector3D(*e["ground"]))
        boxes = list(e["boxes"]) + [((0, 1, 0), 0.0, 0.0)] * 3
        for k in range(3):
            d, cs, _i = boxes[k]
            p.setUniformValue(f"uBox{k}", QVector4D(float(d[0]), float(d[1]), float(d[2]), float(cs)))
        p.setUniformValue("uBoxI", QVector3D(*[float(b[2]) for b in boxes[:3]]))
        p.setUniformValue("uKey", QVector3D(*map(float, key)))
        p.setUniformValue1f("uKeyI", float(e["key_i"]))
        p.setUniformValue1f("uAmb", float(e["amb"]))
        p.setUniformValue1i("uUseShadow", 1 if use_shadow else 0)
        p.setUniformValue1f("uTexel", 1.0 / self.SHADOW)
        f.glActiveTexture(RG.GL_TEXTURE1)
        f.glBindTexture(RG.GL_TEXTURE_2D, self.shadow_fbo.texture() if use_shadow and self.shadow_fbo else 0)
        p.setUniformValue1i("uShadow", 1)
        f.glActiveTexture(RG.GL_TEXTURE0)
        p.setUniformValue1i("uArt", 2)
        p.setUniformValue1i("uMat", 3)
        f.glEnable(RG.GL_BLEND)
        f.glBlendFunc(RG.GL_SRC_ALPHA, RG.GL_ONE_MINUS_SRC_ALPHA)
        if self.opts.get("floor", True) and self.floor:
            lo, hi = self.bbox
            p.setUniformValue1i("uMode", 10)
            p.setUniformValue("uFloorC", QVector3D(*_hex01(e["floor"])))
            p.setUniformValue("uFloorE", QVector4D(float(self.center[0]), float(self.center[2]),
                                                   float(max((hi[0] - lo[0]) * 0.55, 1.0)),
                                                   float(max((hi[2] - lo[2]) * 0.52, 1.0))))
            p.setUniformValue("uFloorCenter", float(self.center[0]), float(self.center[2]))
            p.setUniformValue1f("uFloorR", float(self.radius * 2.6))
            f.glDisable(RG.GL_DEPTH_TEST)
            self.floor["vao"].bind()
            f.glDrawArrays(RG.GL_TRIANGLES, 0, self.floor["n"])
            self.floor["vao"].release()
        f.glEnable(RG.GL_DEPTH_TEST)
        eye = cam.eye()
        opaque = [it for it in visible if self._look(it)["shading"] != "glass"]
        glass = sorted((it for it in visible if self._look(it)["shading"] == "glass"),
                       key=lambda it: -float(np.linalg.norm(it["centroid"] - eye)))
        for it in opaque + glass:
            lk = self._look(it)
            shade = lk["shading"]
            p.setUniformValue1i("uMode", SHADE_ID.get(shade, 0))
            p.setUniformValue("uColor", QVector3D(*_hex01(lk["color"])))
            p.setUniformValue1f("uMetal", float(lk.get("metal", 0.0)))
            p.setUniformValue1f("uCoat", float(lk.get("coat", 1.0 if shade == "paint" else 0.0)))
            p.setUniformValue1f("uVinylRough", float(FINISHES.get(lk.get("finish", "gloss"), FINISHES["gloss"])[1]))
            p.setUniformValue1f("uAlpha", 1.0)
            p.setUniformValue1f("uSel", 1.0 if it["pid"] in self.selected else 0.0)
            p.setUniformValue1f("uLock", 1.0 if it["pid"] in self.locked else 0.0)
            fc = self.faces.get(it["face"]) if it["face"] else None
            p.setUniformValue1i("uFaceOn", 1 if fc else 0)
            if fc:
                p.setUniformValue("uRect", QVector4D(*fc["rect"]))
                p.setUniformValue1i("uArtOn", 1 if fc["art"] is not None else 0)
                p.setUniformValue1i("uMatOn", 1 if fc["mat"] is not None else 0)
                f.glActiveTexture(RG.GL_TEXTURE2)
                if fc["art"] is not None:
                    fc["art"].bind()
                else:
                    f.glBindTexture(RG.GL_TEXTURE_2D, 0)
                f.glActiveTexture(RG.GL_TEXTURE3)
                if fc["mat"] is not None:
                    fc["mat"].bind()
                else:
                    f.glBindTexture(RG.GL_TEXTURE_2D, 0)
                f.glActiveTexture(RG.GL_TEXTURE0)
            if shade == "glass":
                f.glDepthMask(False)
            it["vao"].bind()
            f.glDrawArrays(RG.GL_TRIANGLES, 0, it["n"])
            it["vao"].release()
            if shade == "glass":
                f.glDepthMask(True)
        p.release()
        f.glDisable(RG.GL_BLEND)


def apply_view(cam: Camera, bbox, view: dict, aspect: float = 1.6) -> None:
    """Pone la cámara en una vista {yaw, pitch, fov} encuadrando la caja (más lejos si la ventana es estrecha)."""
    cam.yaw, cam.pitch = float(view.get("yaw", 35)), float(view.get("pitch", 8))
    cam.fov = float(view.get("fov", 30))
    cam.fit(bbox)
    if aspect < 1.4:
        cam.dist *= 1.4 / max(aspect, 0.4)


class SurfaceViewer(QOpenGLWidget):
    """Visor: arrastrar con el izquierdo gira, con el derecho o el central (o Mayús) desplaza, la rueda acerca. Clic =
    elegir pieza; Ctrl o Mayús + clic = añadir o quitar de la selección. En reposo no repinta."""
    selectionChanged = Signal(list)
    pieceClicked = Signal(str, object)          # pieza ("" = fuera), punto (u, v) en mm de su cara o None
    glFailed = Signal(str)
    cameraChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFormat(RG.surface_format(4))
        self.r = SurfaceRenderer()
        self.cam = Camera()
        self.mesh = None
        self.views: dict = {}
        self._pending = None
        self._pending_faces: list = []
        self._press = None
        self._moved = False
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.OpenHandCursor)

    # --- escena
    def set_scene(self, mesh, views: dict | None = None, refit: bool = True) -> None:
        self.mesh = mesh
        self._pending = (mesh,)
        self.views = views or (default_views(mesh["bbox"]) if mesh else {})
        if refit and mesh is not None:
            first = next(iter(self.views.values()), {"yaw": 35, "pitch": 8, "fov": 30})
            apply_view(self.cam, mesh["bbox"], first, self.width() / max(self.height(), 1))
        self.update()

    def set_faces(self, faces: dict, replace: bool = False) -> None:
        self._pending_faces.append((faces, replace))
        self.update()

    def set_looks(self, looks: dict) -> None:
        self.r.looks = dict(looks)
        self.update()

    def set_state(self, hidden=None, locked=None, selected=None) -> None:
        if hidden is not None:
            self.r.hidden = set(hidden)
        if locked is not None:
            self.r.locked = set(locked)
        if selected is not None:
            self.r.selected = set(selected)
        self.update()

    def set_option(self, key, value) -> None:
        self.r.opts[key] = value
        self.update()

    def set_view(self, name: str) -> None:
        v = self.views.get(name)
        if v is None or self.mesh is None:
            return
        apply_view(self.cam, self.mesh["bbox"], v, self.width() / max(self.height(), 1))
        self.cameraChanged.emit()
        self.update()

    # --- GL
    def initializeGL(self) -> None:
        if not self.r.init(self.context()):
            self.glFailed.emit(self.r.err or "OpenGL 3.3 no disponible")

    def paintGL(self) -> None:
        if not self.r.ok:
            return
        if self._pending is not None:
            self.r.set_scene(self._pending[0])
            self._pending = None
        while self._pending_faces:
            fc, rep = self._pending_faces.pop(0)
            self.r.set_faces(fc, rep)
        dpr = self.devicePixelRatioF()
        self.r.draw(self.cam, int(self.width() * dpr), int(self.height() * dpr), self.defaultFramebufferObject())

    def release_gl(self) -> None:
        if self.r.ok and self.context() is not None:
            self.makeCurrent()
            self.r.release()
            self.doneCurrent()

    def pick(self, x: float, y: float):
        if self.mesh is None:
            return None
        o, d = self.cam.ray(x, y, self.width(), self.height())
        return pick_mesh(self.mesh, o, d, skip=self.r.hidden)

    # --- ratón
    def mousePressEvent(self, e) -> None:
        self._press = (e.position(), e.buttons(), e.modifiers(), self.cam.yaw, self.cam.pitch, self.cam.target.copy())
        self._moved = False
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e) -> None:
        if not self._press:
            return
        p0, btn, mods, yaw, pitch, tgt = self._press
        d = e.position() - p0
        if abs(d.x()) + abs(d.y()) > 3:
            self._moved = True
        if not self._moved:
            return
        if btn & Qt.LeftButton and not (mods & Qt.ShiftModifier):
            self.cam.yaw = yaw - d.x() * 0.4
            self.cam.pitch = max(-10.0, min(85.0, pitch + d.y() * 0.3))
        else:
            k = 2 * self.cam.dist * math.tan(math.radians(self.cam.fov) / 2) / max(self.height(), 1)
            _proj, view = self.cam.matrices(1.0)
            right, up = view[0, :3], view[1, :3]
            self.cam.target = tgt - right * d.x() * k + up * d.y() * k
        self.cameraChanged.emit()
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self._press and not self._moved and self._press[1] & Qt.LeftButton:
            hit = self.pick(e.position().x(), e.position().y())
            pid = hit[0] if hit else ""
            sel = set(self.r.selected)
            if self._press[2] & (Qt.ControlModifier | Qt.ShiftModifier):
                if pid:
                    sel ^= {pid}
            else:
                sel = {pid} if pid else set()
            self.r.selected = sel
            self.pieceClicked.emit(pid, (float(hit[1][0]), float(hit[1][1])) if hit else None)
            self.selectionChanged.emit(sorted(sel))
            self.update()
        self._press = None
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, e) -> None:
        k = 0.88 if e.angleDelta().y() > 0 else 1 / 0.88
        self.cam.dist = max(self.cam.radius * 0.3, min(self.cam.radius * 10, self.cam.dist * k))
        self.cameraChanged.emit()
        self.update()

    def grab_image(self, scale: float = 2.0) -> QImage:
        """La vista actual a `scale` veces el tamaño del visor (render aparte, no una captura)."""
        w, h = int(self.width() * scale), int(self.height() * scale)
        self.makeCurrent()
        try:
            return RG.render_to_image(lambda fbo: self.r.draw(self.cam, w, h, fbo), w, h)
        finally:
            self.doneCurrent()


class SurfaceOffscreen:
    """El mismo pintor sin ventana (miniaturas, imágenes y pruebas). `ok` es False sin OpenGL 3.3."""

    def __init__(self):
        self.gl = RG.Offscreen()
        self.r = SurfaceRenderer()
        self.ok, self.err = self.gl.ok, self.gl.err
        if self.ok:
            self.ok = self.gl.make_current() and self.r.init(self.gl.ctx)
            self.err = self.r.err or self.err
            self.gl.done()

    def render(self, mesh, faces: dict | None = None, view: dict | None = None, size: QSize = QSize(1200, 750),
               opts: dict | None = None, looks: dict | None = None, hidden=(), locked=(), selected=(),
               cam: Camera | None = None, samples: int = 4) -> QImage:
        self.gl.make_current()
        try:
            self.r.opts.update(opts or {})
            self.r.looks = dict(looks or {})
            self.r.hidden, self.r.locked, self.r.selected = set(hidden), set(locked), set(selected)
            self.r.set_scene(mesh)
            self.r.set_faces(faces or {}, replace=True)
            if cam is None:
                cam = Camera()
                apply_view(cam, mesh["bbox"], view or {"yaw": 35, "pitch": 10, "fov": 30},
                           size.width() / max(size.height(), 1))
            return RG.render_to_image(lambda fbo: self.r.draw(cam, size.width(), size.height(), fbo),
                                      size.width(), size.height(), samples)
        finally:
            self.r.clear()
            self.gl.done()

    def close(self) -> None:
        if self.ok:
            self.gl.make_current()
            self.r.release()
            self.gl.done()

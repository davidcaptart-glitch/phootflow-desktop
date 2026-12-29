"""El reflejo en el suelo de una toma (`shot["mirror"]`, 0…100): la escena, vista desde debajo del suelo, encima de él y solo donde se ve.

Cada muestra de `render3d.still` pinta otra vez las piezas con la cámara reflejada. Con `mirror_blur` el reflejo se difumina cuanto más alto está lo reflejado, como en un
suelo satinado, y al apoyo queda nítido. Lo que no hace: reflejos de unas piezas en otras (D-186).
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QVector4D
from PySide6.QtOpenGL import QOpenGLVertexArrayObject

from render3d import gl as RG
from render3d import scene as SC

WIDE = 0.35                                  # con 100, lo que se corre lo reflejado por cada mm de altura

VERT = """
#version 330 core
uniform mat4 uVP;
uniform vec4 uAt;                            // centro y medio lado
out vec3 vPos;
void main() {
    vec2 q = vec2(gl_VertexID == 1 || gl_VertexID == 2 || gl_VertexID == 4 ? 1.0 : -1.0, gl_VertexID == 2 || gl_VertexID == 4 || gl_VertexID == 5 ? 1.0 : -1.0);
    vPos = vec3(uAt.x + q.x * uAt.w, uAt.y, uAt.z + q.y * uAt.w);
    gl_Position = uVP * vec4(vPos, 1.0);
}
"""
FRAG = """
#version 330 core
in vec3 vPos;
out vec4 frag;
uniform sampler2D uTex;
uniform vec4 uEyeAt;                         // w = 0: la dirección de una vista sin perspectiva
uniform float uK;
void main() {
    vec4 c = texelFetch(uTex, ivec2(gl_FragCoord.xy), 0);
    vec3 v = normalize(uEyeAt.xyz - vPos * uEyeAt.w);
    float k = uK * mix(0.6, 1.0, pow(1.0 - clamp(abs(v.y), 0.0, 1.0), 2.0));      // de refilón refleja más
    float a = clamp(c.a, 0.0, 1.0);
    frag = vec4(c.rgb * k, a * k);
}
"""


class Under:
    """La cámara, reflejada en el suelo `y`. `lean` = lo que se corre lo reflejado por cada mm de altura: su media entre muestras lo difumina."""
    view = "persp"

    def __init__(self, cam, y: float, lean=(0.0, 0.0)):
        self.cam, self.ortho, self.dist, self.half = cam, cam.ortho, cam.dist, cam.half
        self.m = np.array([[1, lean[0], 0, -lean[0] * y], [0, -1, 0, 2 * y], [0, lean[1], 1, -lean[1] * y], [0, 0, 0, 1.0]])

    def eye(self):
        return (np.linalg.inv(self.m) @ np.append(self.cam.eye(), 1.0))[:3]

    def axes(self):
        return self.cam.axes() @ np.diag([1.0, -1.0, 1.0])

    def matrices(self, aspect: float):
        p, v = self.cam.matrices(aspect)
        return p, v @ self.m


def floor_of(sc: dict, hidden=()) -> float | None:
    """La altura del suelo: la del fondo infinito si se ve; si no, donde apoya lo que hay."""
    from render3d import lights as LT
    b = next((n for n in SC.visible_nodes(sc, set(hidden)) if n.get("role") == "backdrop"), None)
    if b is not None:
        return float(SC.world_matrices(sc)[b["id"]][1, 3])
    return LT.subject(sc)[2]


class Floor:
    """El reflejo de una imagen entera: con el contexto activo, y una llamada a `draw` detrás de cada muestra."""

    def __init__(self, sc: dict, shot: dict, w: int, h: int, hidden=(), fbo=None):
        from render3d import lights as LT
        self.prog, err = RG.program(VERT, FRAG)
        if self.prog is None:
            raise RuntimeError(err)
        self.vao = QOpenGLVertexArrayObject()
        self.vao.create()
        self.fbo, self.w, self.h = fbo, w, h
        self.move(sc, shot, hidden)
        self.back = {n["id"] for n in sc["nodes"] if n.get("role") == "backdrop"}
        c, r, _y = LT.subject(sc)
        self.at = float(c[0]), float(c[2]), float(r) * 6

    def move(self, sc: dict, shot: dict, hidden=()) -> None:
        self.k, self.blur, self.y = shot["mirror"] / 100, shot["mirror_blur"] / 100, floor_of(sc, hidden)

    def draw(self, r, cam, target, given: dict, spot) -> None:
        """`target` = el lienzo de la muestra, ya pintado y con su profundidad. `spot` = un punto del círculo unidad."""
        f = r.f
        aspect = self.w / self.h
        proj, view = cam.matrices(aspect)
        if (cam.axes()[2] if cam.ortho else cam.eye() - np.array([0, self.y, 0]))[1] <= 0:                # desde debajo del suelo no hay reflejo
            return
        lean = float(spot[0]) * self.blur * WIDE, float(spot[1]) * self.blur * WIDE
        old, r.hidden, r.flip = r.hidden, set(r.hidden) | self.back, True
        try:
            r.draw([(Under(cam, self.y, lean), (0, 0, self.w, self.h), None)], self.w, self.h, self.fbo.fbo.handle(), given)
        finally:
            r.hidden, r.flip = old, False
        target.fbo.bind()
        f.glViewport(0, 0, self.w, self.h)
        f.glEnable(RG.GL_DEPTH_TEST)
        f.glDepthMask(False)
        f.glEnable(RG.GL_BLEND)
        f.glBlendFunc(1, RG.GL_ONE_MINUS_SRC_ALPHA)
        p = self.prog
        p.bind()
        f.glActiveTexture(RG.GL_TEXTURE0)
        f.glBindTexture(RG.GL_TEXTURE_2D, self.fbo.fbo.texture())
        p.setUniformValue1i("uTex", 0)
        p.setUniformValue1f("uK", self.k)
        p.setUniformValue("uVP", RG.qmat(proj @ view))
        p.setUniformValue("uAt", QVector4D(self.at[0], self.y + self.at[2] * 1e-4, self.at[1], self.at[2]))
        way = cam.axes()[2] if cam.ortho else cam.eye()
        p.setUniformValue("uEyeAt", QVector4D(*map(float, way), 0.0 if cam.ortho else 1.0))
        self.vao.bind()
        f.glDrawArrays(RG.GL_TRIANGLES, 0, 6)
        self.vao.release()
        p.release()
        f.glDisable(RG.GL_BLEND)
        f.glDepthMask(True)
        f.glBindTexture(RG.GL_TEXTURE_2D, 0)


def turn(k: int, n: int) -> tuple[float, float]:
    """El punto de la muestra `k` de `n`: un círculo bien repartido, sin ir al compás de lo demás."""
    i = (k * 7919) % n + 0.5
    a, r = i * math.pi * (3 - math.sqrt(5)), math.sqrt(i / n)
    return r * math.cos(a), r * math.sin(a)

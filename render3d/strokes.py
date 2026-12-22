"""Líneas con grosor en píxeles dentro de la escena: se ven igual de lejos que de cerca y la pieza las tapa. Las líneas de OpenGL
no pasan de 1 px. Las usa FORMS para el halo de las roscas.

`Strokes(partes)`; cada parte = {"seg": (N, 2, 3) en mm de la escena, "color", "alpha", "width" en px, "through": solo en Alambre y
con rayos X, por encima de todo}. Se pasa en `opts["strokes"]` de `render3d.pbr`; sube los datos la primera vez que se pinta.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtGui import QColor, QVector2D, QVector4D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLVertexArrayObject

from render3d import gl as RG

PULL = 0.00015                                     # lo que se acerca a la cámara: está pintada sobre una cara
VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aOther;
layout(location = 2) in vec2 aSide;                // punta (0 o 1) y lado (−1 o 1)
uniform mat4 uVP;
uniform vec2 uSize;
uniform float uWidth, uPull;
void main() {
    vec4 a = uVP * vec4(aPos, 1.0), b = uVP * vec4(aOther, 1.0);
    vec2 d = (b.xy / max(b.w, 1e-6) - a.xy / max(a.w, 1e-6)) * uSize;
    float n = length(d);
    d = n > 1e-6 ? d / n * (aSide.x > 0.5 ? -1.0 : 1.0) : vec2(1.0, 0.0);
    vec2 out2 = vec2(-d.y, d.x) * aSide.y + d * (aSide.x > 0.5 ? 0.5 : -0.5);
    a.xy += out2 * uWidth / uSize * a.w;
    a.z -= uPull * a.w;
    gl_Position = a;
}
"""
FRAG = "#version 330 core\nout vec4 frag;\nuniform vec4 uColor;\nvoid main() { frag = uColor; }\n"
CORNERS = ((0, -1), (0, 1), (1, 1), (0, -1), (1, 1), (1, -1))


class Strokes:
    def __init__(self, parts: list[dict]):
        self.parts = [p for p in parts if len(p["seg"])]
        self.gl: list | None = None

    def data(self, seg) -> np.ndarray:
        """Seis vértices por tramo: dos triángulos que el sombreador abre a su grosor."""
        s = np.asarray(seg, np.float32).reshape(-1, 2, 3)
        return np.stack([np.c_[s[:, e], s[:, 1 - e], np.tile(np.float32([e, side]), (len(s), 1))] for e, side in CORNERS], 1).reshape(-1, 8)

    def upload(self, prog) -> None:
        self.gl = []
        for part in self.parts:
            d = self.data(part["seg"])
            vao, buf = QOpenGLVertexArrayObject(), QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            vao.create()
            vao.bind()
            buf.create()
            buf.bind()
            raw = d.tobytes()
            buf.allocate(raw, len(raw))
            for k, (at, n) in enumerate(((0, 3), (12, 3), (24, 2))):
                prog.enableAttributeArray(k)
                prog.setAttributeBuffer(k, RG.GL_FLOAT, at, n, 32)
            vao.release()
            buf.release()
            self.gl.append((part, vao, buf, len(d)))

    def draw(self, f, prog, vp, w: int, h: int, through: bool) -> None:
        prog.bind()
        if self.gl is None:
            self.upload(prog)
        prog.setUniformValue("uVP", RG.qmat(vp))
        prog.setUniformValue("uSize", QVector2D(w / 2, h / 2))
        for part, vao, _buf, n in self.gl:
            if part.get("through") and not through:
                continue
            c = QColor(part["color"])
            prog.setUniformValue1f("uWidth", float(part["width"]) / 2)
            prog.setUniformValue1f("uPull", PULL)
            prog.setUniformValue("uColor", QVector4D(c.redF(), c.greenF(), c.blueF(), float(part.get("alpha", 1.0))))
            if part.get("through"):
                f.glDisable(RG.GL_DEPTH_TEST)
            vao.bind()
            f.glDrawArrays(RG.GL_TRIANGLES, 0, n)
            vao.release()
            f.glEnable(RG.GL_DEPTH_TEST)
        prog.release()

    def release(self) -> None:
        for _p, vao, buf, _n in self.gl or ():
            vao.destroy()
            buf.destroy()
        self.gl = None

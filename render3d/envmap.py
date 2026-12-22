"""La foto 360° en la GPU: la imagen con sus reducciones y, en una tira, sus reflejos cada vez más mates (GGX) y la luz
difusa. Se calcula una vez al ponerla. Contexto activo y en el hilo principal, como todo lo de `render3d.gl`."""
from __future__ import annotations

import numpy as np
from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLTexture, QOpenGLVertexArrayObject

from render3d import gl as RG
from render3d import glsl as SL
from render3d import hdr as HDR

ROUGH = (0.15, 0.3, 0.45, 0.6, 0.8, 1.0)       # las franjas de la tira; la última, la luz difusa
W, H, ROWS = 256, 128, len(ROUGH) + 1
RGBA16F = 0x881A

FULL_VERT = """
#version 330 core
out vec2 vAt;
void main() { vAt = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(vAt * 2.0 - 1.0, 0.0, 1.0); }
"""

# dirección ↔ foto: el centro, hacia −Z; la fila de arriba, hacia +Y
MAP = """
vec2 dirUV(vec3 d) { return vec2(0.5 + atan(d.x, -d.z) / 6.28318531, acos(clamp(d.y, -1.0, 1.0)) / 3.14159265); }
"""

FILTER = """
#version 330 core
in vec2 vAt;
out vec4 frag;
uniform sampler2D uTex;
uniform float uRough;                   // −1 = luz difusa
uniform vec2 uSize;
""" + MAP + """
float vdc(uint b) {
    b = (b << 16u) | (b >> 16u); b = ((b & 0x55555555u) << 1u) | ((b & 0xAAAAAAAAu) >> 1u);
    b = ((b & 0x33333333u) << 2u) | ((b & 0xCCCCCCCCu) >> 2u); b = ((b & 0x0F0F0F0Fu) << 4u) | ((b & 0xF0F0F0F0u) >> 4u);
    b = ((b & 0x00FF00FFu) << 8u) | ((b & 0xFF00FF00u) >> 8u); return float(b) * 2.3283064365386963e-10;
}
void main() {
    float a = (vAt.x - 0.5) * 6.28318531, b = vAt.y * 3.14159265;
    vec3 N = vec3(sin(a) * sin(b), cos(b), -cos(a) * sin(b));
    vec3 T = normalize(cross(abs(N.y) < 0.99 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0), N)), B = cross(N, T);
    vec3 sum = vec3(0.0); float wsum = 0.0;
    const uint n = 512u;
    float px = 12.5663706 / (uSize.x * uSize.y);
    for (uint i = 0u; i < n; i++) {
        float u = (float(i) + 0.5) / float(n), v = vdc(i) * 6.28318531, w, pdf;
        vec3 L;
        if (uRough < 0.0) {
            float s = sqrt(u);
            L = vec3(s * cos(v), s * sin(v), sqrt(1.0 - u)); w = 1.0; pdf = L.z / 3.14159265;
        } else {
            float al = uRough * uRough, ct = sqrt((1.0 - u) / (1.0 + (al * al - 1.0) * u)), st = sqrt(1.0 - ct * ct);
            vec3 h = vec3(st * cos(v), st * sin(v), ct);
            L = 2.0 * ct * h - vec3(0.0, 0.0, 1.0); w = L.z;
            float d = ct * ct * (al * al - 1.0) + 1.0; pdf = al * al / (3.14159265 * d * d) / 4.0;
        }
        if (w <= 0.0) continue;
        vec3 d = T * L.x + B * L.y + N * L.z;
        float lod = max(0.5 * log2(1.0 / (float(n) * max(pdf, 1e-6) * px)) + 1.0, 0.0);
        sum += textureLod(uTex, dirUV(d), lod).rgb * w; wsum += w;
    }
    frag = vec4(sum / max(wsum, 1e-6), 1.0);
}
"""

# para el pintor: la foto a una dureza (0 = nítida) y la luz difusa, ya giradas
USE = """
uniform int uPhoto;                      // 1 = el entorno es una foto
uniform sampler2D uEnvT, uEnvA;
uniform float uEnvW;                     // ancho de la foto en px
uniform vec2 uEnvR;                      // coseno y seno del giro del entorno
""" + MAP + """
vec3 envTurn(vec3 d) { return vec3(uEnvR.x * d.x - uEnvR.y * d.z, d.y, uEnvR.y * d.x + uEnvR.x * d.z); }
vec3 envRow(vec2 st, float row) {
    return textureLod(uEnvA, vec2(st.x, (row + clamp(st.y, 0.5 / %(H)d.0, 1.0 - 0.5 / %(H)d.0)) / %(ROWS)d.0), 0.0).rgb;
}
vec3 photo(vec3 d, float rough) {
    vec2 st = dirUV(d);
    float k = rough < 0.6 ? rough / 0.15 : 4.0 + (rough - 0.6) / 0.2;          // en qué franja cae
    k = min(k, 6.0);
    vec3 fw = fwidth(d);
    float lod = log2(max(max(fw.x, max(fw.y, fw.z)) * uEnvW / 6.28318531, 1.0));
    if (k < 1.0) return mix(textureLod(uEnvT, st, lod).rgb, envRow(st, 0.0), k);
    return mix(envRow(st, floor(k) - 1.0), envRow(st, min(floor(k), 5.0)), fract(k));
}
vec3 photoDiffuse(vec3 d) { return envRow(dirUV(d), %(ROWS)d.0 - 1.0); }
""" % {"H": H, "ROWS": ROWS}

BACK = """
#version 330 core
in vec2 vAt;
out vec4 frag;
uniform vec3 uRight, uUp, uBack;         // ejes de la cámara, los dos primeros por la mitad de lo que se ve
uniform float uK, uBlur;
""" + USE + """
vec3 toLin(vec3 c) { return pow(c, vec3(2.2)); }
vec3 tone(vec3 c) {
    c *= 1.15;
    c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
    return pow(c, vec3(1.0 / 2.2));
}
""" + SL.VIEW + """void main() {
    vec2 q = vAt * 2.0 - 1.0;
    frag = vec4(shown(photo(envTurn(normalize(uRight * q.x + uUp * q.y - uBack)), uBlur) * uK), 1.0);
}
"""


class EnvMap:
    """Una foto preparada. `ok` False si no se puede leer."""

    def __init__(self, f, data: bytes, clip: float, filt):
        self.ok = False
        try:
            img = HDR.clipped(HDR.decode(data), clip)
        except ValueError:
            return
        h, w = img.shape[:2]
        rgba = np.ones((h, w, 4), np.float32)
        rgba[..., :3] = img[..., ::-1]
        t = self.tex = QOpenGLTexture(QOpenGLTexture.Target2D)
        t.setFormat(QOpenGLTexture.RGBA16F)
        t.setSize(w, h)
        t.setMipLevels(t.maximumMipLevels())
        t.allocateStorage(QOpenGLTexture.RGBA, QOpenGLTexture.Float32)
        t.setData(QOpenGLTexture.RGBA, QOpenGLTexture.Float32, rgba.tobytes())
        t.generateMipMaps()
        t.setMinMagFilters(QOpenGLTexture.LinearMipMapLinear, QOpenGLTexture.Linear)
        t.setWrapMode(QOpenGLTexture.DirectionS, QOpenGLTexture.Repeat)
        t.setWrapMode(QOpenGLTexture.DirectionT, QOpenGLTexture.ClampToEdge)
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setInternalTextureFormat(RGBA16F)
        self.fbo = QOpenGLFramebufferObject(W, H * ROWS, fmt)
        vao = QOpenGLVertexArrayObject()
        vao.create()
        self.fbo.bind()
        for cap in (RG.GL_DEPTH_TEST, RG.GL_BLEND, 0x0C11):
            f.glDisable(cap)
        filt.bind()
        f.glActiveTexture(RG.GL_TEXTURE0)
        t.bind()
        filt.setUniformValue1i("uTex", 0)
        filt.setUniformValue("uSize", float(w), float(h))
        vao.bind()
        for i, r in enumerate((*ROUGH, -1.0)):
            f.glViewport(0, H * i, W, H)
            filt.setUniformValue1f("uRough", r)
            f.glDrawArrays(RG.GL_TRIANGLES, 0, 3)
        vao.release()
        vao.destroy()
        filt.release()
        self.fbo.release()
        f.glBindTexture(RG.GL_TEXTURE_2D, self.fbo.texture())
        f.glTexParameteri(RG.GL_TEXTURE_2D, RG.GL_TEXTURE_MIN_FILTER, 0x2601)
        f.glTexParameteri(RG.GL_TEXTURE_2D, RG.GL_TEXTURE_MAG_FILTER, 0x2601)
        f.glTexParameteri(RG.GL_TEXTURE_2D, RG.GL_TEXTURE_WRAP_S, 0x2901)
        f.glBindTexture(RG.GL_TEXTURE_2D, 0)
        self.w, self.ok = w, True

    def bind(self, f, p, unit: int) -> None:
        """La pone en dos unidades de textura seguidas para el programa `p`, ya activo."""
        f.glActiveTexture(RG.GL_TEXTURE0 + unit)
        self.tex.bind()
        f.glActiveTexture(RG.GL_TEXTURE0 + unit + 1)
        f.glBindTexture(RG.GL_TEXTURE_2D, self.fbo.texture())
        p.setUniformValue1f("uEnvW", float(self.w))

    def destroy(self) -> None:
        if self.ok:
            self.tex.destroy()
            self.fbo, self.ok = None, False

"""Utilidades de OpenGL 3.3 core comunes (clases QOpenGL* de PySide6, sin dependencias nuevas).

Constantes, formato de superficie, compilación de programas, mapa de sombras empaquetado en RGBA8, texturas desde
QImage, subida de mallas (48 B por vértice: posición, normal, uv, 4 extra) y contexto fuera de pantalla. Todo lo de
OpenGL se crea y se destruye en el hilo principal.
"""
from __future__ import annotations

import numpy as np
import shiboken6
from PySide6.QtGui import QImage, QMatrix4x4, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat,
                              QOpenGLShader, QOpenGLShaderProgram, QOpenGLTexture, QOpenGLVertexArrayObject)

GL_TRIANGLES, GL_FLOAT = 0x0004, 0x1406
GL_DEPTH_TEST, GL_BLEND, GL_CULL_FACE, GL_MULTISAMPLE = 0x0B71, 0x0BE2, 0x0B44, 0x809D
GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT = 0x4000, 0x0100
GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA = 0x0302, 0x0303
GL_TEXTURE_2D, GL_TEXTURE0, GL_TEXTURE1, GL_TEXTURE2 = 0x0DE1, 0x84C0, 0x84C1, 0x84C2
GL_TEXTURE3 = 0x84C3
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_NEAREST = 0x2801, 0x2800, 0x2600
GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE = 0x2802, 0x2803, 0x812F
GL_FRAMEBUFFER = 0x8D40

# profundidad para el mapa de sombras, empaquetada en RGBA8 (no todos los equipos dejan leer la de 24 bits)
DEPTH_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
uniform mat4 uLVP;
out vec3 vAt;
void main() { vAt = aPos; gl_Position = uLVP * vec4(aPos, 1.0); }
"""

DEPTH_FRAG = """
#version 330 core
in vec3 vAt;
out vec4 frag;
uniform vec4 uAway;              // lo que quita un corte (`render3d.exploded`), en los ejes de la pieza; a cero, nada
void main() {
    if (dot(uAway, vec4(vAt, 1.0)) > 0.0) discard;
    vec4 enc = vec4(1.0, 255.0, 65025.0, 16581375.0) * gl_FragCoord.z;
    enc = fract(enc);
    enc -= enc.yzww * vec4(1.0 / 255.0, 1.0 / 255.0, 1.0 / 255.0, 0.0);
    frag = enc;
}
"""


def qmat(m: np.ndarray) -> QMatrix4x4:
    return QMatrix4x4(*[float(v) for v in np.asarray(m, float).ravel()])


def surface_format(samples: int = 4) -> QSurfaceFormat:
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(samples)
    return fmt


def program(vs: str, fs: str) -> tuple[QOpenGLShaderProgram | None, str]:
    """Compila y enlaza; (programa, "") o (None, registro del error)."""
    p = QOpenGLShaderProgram()
    if not p.addShaderFromSourceCode(QOpenGLShader.Vertex, vs) or \
            not p.addShaderFromSourceCode(QOpenGLShader.Fragment, fs):
        return None, p.log()
    p.bindAttributeLocation("aPos", 0)
    p.bindAttributeLocation("aNrm", 1)
    p.bindAttributeLocation("aUV", 2)
    if not p.link():
        return None, p.log()
    return p, ""


def upload(prog: QOpenGLShaderProgram, pos, nrm, uv, tri, extra=None) -> dict:
    """Malla sin índices (un vértice por esquina de triángulo), 48 B por vértice."""
    idx = np.asarray(tri).reshape(-1)
    if extra is None:
        extra = np.zeros((len(pos), 4))
    data = np.concatenate([np.asarray(a, np.float32) for a in (pos, nrm, uv, extra)], axis=1)[idx]
    vao = QOpenGLVertexArrayObject()
    vao.create()
    vao.bind()
    buf = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
    buf.create()
    buf.bind()
    raw = data.tobytes()
    buf.allocate(raw, len(raw))
    prog.bind()
    for k in range(4):
        prog.enableAttributeArray(k)
    prog.setAttributeBuffer(0, GL_FLOAT, 0, 3, 48)
    prog.setAttributeBuffer(1, GL_FLOAT, 12, 3, 48)
    prog.setAttributeBuffer(2, GL_FLOAT, 24, 2, 48)
    prog.setAttributeBuffer(3, GL_FLOAT, 32, 4, 48)
    prog.release()
    vao.release()
    buf.release()
    return {"vao": vao, "buf": buf, "n": len(idx)}


def destroy(item: dict) -> None:
    item["vao"].destroy()
    item["buf"].destroy()


def texture(img: QImage, mipmaps: bool = True, premultiplied: bool = True) -> QOpenGLTexture:
    """Textura desde una QImage. Con `premultiplied=False` los cuatro canales se suben tal cual (máscaras)."""
    tex = QOpenGLTexture(img.convertToFormat(QImage.Format_RGBA8888_Premultiplied if premultiplied
                                             else QImage.Format_RGBA8888),
                         QOpenGLTexture.GenerateMipMaps if mipmaps else QOpenGLTexture.DontGenerateMipMaps)
    tex.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear if mipmaps else QOpenGLTexture.Linear)
    tex.setMagnificationFilter(QOpenGLTexture.Linear)
    tex.setWrapMode(QOpenGLTexture.ClampToEdge)
    return tex


def shadow_fbo(f, size: int) -> QOpenGLFramebufferObject:
    """Mapa de sombras con su textura en NEAREST y bordes fijos (hace falta el contexto activo)."""
    fmt = QOpenGLFramebufferObjectFormat()
    fmt.setAttachment(QOpenGLFramebufferObject.Depth)
    fbo = QOpenGLFramebufferObject(size, size, fmt)
    f.glBindTexture(GL_TEXTURE_2D, fbo.texture())
    f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    f.glBindTexture(GL_TEXTURE_2D, 0)
    return fbo


def render_to_image(draw, w: int, h: int, samples: int = 4) -> QImage:
    """Llama a `draw(fbo_handle)` sobre un FBO de w×h y devuelve la imagen (con el contexto ya activo)."""
    fmt = QOpenGLFramebufferObjectFormat()
    fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
    fmt.setSamples(samples)
    fbo = QOpenGLFramebufferObject(w, h, fmt)
    fbo.bind()
    draw(fbo.handle())
    img = fbo.toImage()
    fbo.release()
    return img


def offscreen_surface() -> QOffscreenSurface:
    s = QOffscreenSurface()
    s.setFormat(surface_format(0))
    s.create()
    return s


def before_gone(ctx: QOpenGLContext, r) -> None:
    """`r` (con `release()` y `ok`) suelta lo suyo justo antes de que `ctx` desaparezca, con él activo.

    Un visor estrena contexto al pasar a otra ventana u otro panel. Soltarlo después no vale: una textura mira su contexto de entonces al
    destruirse, y si ya no existe el programa se cierra de golpe (0xC0000005), unas veces sí y otras no."""
    at = shiboken6.getCppPointer(ctx)[0]

    def go():
        if not r.ok:
            return
        surf = offscreen_surface()
        c = ctx if shiboken6.isValid(ctx) else shiboken6.wrapInstance(at, QOpenGLContext)      # al cerrar, la ficha muere antes que él
        try:
            if c.makeCurrent(surf):
                r.release()
                c.doneCurrent()
        finally:
            r.ok = False
    ctx.aboutToBeDestroyed.connect(go)


class Offscreen:
    """Contexto OpenGL 3.3 sin ventana. `ok` es False si el equipo no lo tiene (`err` dice por qué)."""

    def __init__(self, surface: QOffscreenSurface | None = None):
        """`surface` = la de `offscreen_surface()`, para pintar en otro hilo: Qt pide crearla en el principal."""
        self.ctx = QOpenGLContext()
        self.ctx.setFormat(surface_format(0))
        self.ok = bool(self.ctx.create())
        self.err = "" if self.ok else "no se pudo crear el contexto OpenGL"
        self.surface = surface or offscreen_surface()

    def make_current(self) -> bool:
        return bool(self.ok and self.ctx.makeCurrent(self.surface))

    def done(self) -> None:
        self.ctx.doneCurrent()

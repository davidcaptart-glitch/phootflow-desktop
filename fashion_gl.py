"""FASHION · 3D Rendering Engine: visor OpenGL 3.3 con las clases QOpenGL* de PySide6-Essentials.

Sin dependencias nuevas: QOpenGLShaderProgram, QOpenGLBuffer, QOpenGLVertexArrayObject y
QOpenGLFramebufferObject.

- `SceneRenderer`: dibuja una malla de `fashion_mesh`. Tiene sombras de la luz principal (mapa de profundidad
  empaquetado en RGBA8, PCF 5×5), luz de estudio de tres puntos, tela con brillo «sheen» y relieve del punto
  generado en el shader a partir de las coordenadas en mm del patrón (atenuado cuando el punto es más pequeño que
  un píxel), jaspeado, interior más oscuro, maniquí y suelo con sombra. No sabe qué es una camiseta: pinta piezas.
- `GarmentViewer`: QOpenGLWidget. Arrastrar con el botón izquierdo gira, con el derecho o el central desplaza,
  la rueda acerca y el clic elige pieza (rayo contra la malla, `fashion_mesh.pick`). Solo repinta si algo
  cambia: en reposo no gasta CPU ni GPU.
- `OffscreenRenderer`: el mismo pintor en un contexto fuera de pantalla, para miniaturas, imágenes grandes y
  pruebas sin ventana.

Todo lo de OpenGL se crea y se destruye en el hilo principal.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMatrix4x4, QOffscreenSurface, QOpenGLContext, QSurfaceFormat, QVector3D, QVector4D
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat,
                              QOpenGLShader, QOpenGLShaderProgram, QOpenGLTexture, QOpenGLVertexArrayObject)
from PySide6.QtOpenGLWidgets import QOpenGLWidget

import fashion_mesh as FM

GL_TRIANGLES, GL_FLOAT = 0x0004, 0x1406
GL_DEPTH_TEST, GL_BLEND, GL_CULL_FACE, GL_MULTISAMPLE = 0x0B71, 0x0BE2, 0x0B44, 0x809D
GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT = 0x4000, 0x0100
GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA = 0x0302, 0x0303
GL_TEXTURE_2D, GL_TEXTURE0, GL_TEXTURE1, GL_TEXTURE2 = 0x0DE1, 0x84C0, 0x84C1, 0x84C2
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_NEAREST = 0x2801, 0x2800, 0x2600
GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE = 0x2802, 0x2803, 0x812F
GL_FRAMEBUFFER = 0x8D40

KNIT_ID = {"flat": 0, "jersey": 1, "pique": 2, "fleece": 3, "rib": 4, "interlock": 5, "mesh": 6, "technical": 7}

LIGHTS = {
    "Estudio": ([(-0.78, 0.62, 0.62), (0.85, 0.25, 0.55), (0.3, 0.6, -0.9)], (1.1, 0.3, 0.6), 0.45),
    "Suave": ([(-0.3, 0.8, 0.7), (0.7, 0.4, 0.6), (0.0, 0.5, -1.0)], (0.68, 0.48, 0.3), 0.85),
    "Contraluz": ([(0.2, 0.55, -0.9), (-0.6, 0.3, 0.75), (0.9, 0.5, -0.3)], (1.05, 0.34, 0.5), 0.5),
    "Lateral": ([(-1.0, 0.35, 0.15), (0.8, 0.2, 0.5), (0.4, 0.6, -0.8)], (1.15, 0.16, 0.4), 0.4),
}

BACKGROUNDS = {"Oscuro": "#16171A", "Gris": "#5A5C61", "Claro": "#D4D5D8", "Blanco": "#F7F7F7"}

# Escenas de producto: fondo de estudio curvo (suelo que sube a pared, sin esquina) que siempre queda detrás de la
# cámara, con degradado de abajo arriba y textura opcional. Los cuatro fondos lisos de antes siguen valiendo.
SCENES = {
    "Papel blanco": {"bottom": "#E9E8E4", "top": "#F8F7F4", "tex": 0},
    "Estudio gris": {"bottom": "#8E9094", "top": "#B9BBBF", "tex": 0},
    "Arena": {"bottom": "#CDB89C", "top": "#E6D8C3", "tex": 1},
    "Terracota": {"bottom": "#A65A3E", "top": "#C9775A", "tex": 1},
    "Salvia": {"bottom": "#8E9D86", "top": "#B5C1AC", "tex": 1},
    "Cielo": {"bottom": "#9DB6CF", "top": "#D3E1EE", "tex": 0},
    "Rosa empolvado": {"bottom": "#D3A9A4", "top": "#EBCFC9", "tex": 1},
    "Noche": {"bottom": "#121318", "top": "#2A2C35", "tex": 0},
    "Hormigón": {"bottom": "#77787A", "top": "#A3A3A1", "tex": 2},
}
# Sombras proyectadas por la luz principal (gobos), sobre la prenda y el fondo a la vez.
GOBOS = ["Ninguna", "Ventana", "Persiana", "Hojas", "Palmera", "Ramas", "Foco"]

VIEWS = {"front": (0.0, 4.0), "back": (180.0, 4.0), "left": (90.0, 4.0), "right": (-90.0, 4.0),
         "three_quarter": (35.0, 10.0), "top": (0.0, 70.0)}
VIEW_NAMES = [("front", "Frente"), ("back", "Espalda"), ("left", "Lado izquierdo"), ("right", "Lado derecho"),
              ("three_quarter", "Tres cuartos"), ("top", "Desde arriba")]

VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNrm;
layout(location = 2) in vec2 aUV;
layout(location = 3) in vec4 aExtra;     // distancia a costura, a pespunte (mm), oclusión fuera, dentro
uniform mat4 uVP;
uniform mat4 uLVP;
uniform mat4 uModel;        // identidad salvo el fondo, que gira con la cámara
out vec3 vPos;
out vec3 vNrm;
out vec2 vUV;
out vec4 vLP;
out vec4 vEx;
void main() {
    vec4 wp = uModel * vec4(aPos, 1.0);
    vPos = wp.xyz; vNrm = mat3(uModel) * aNrm; vUV = aUV; vEx = aExtra;
    vLP = uLVP * wp;
    gl_Position = uVP * wp;
}
"""

DEPTH_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
uniform mat4 uLVP;
void main() { gl_Position = uLVP * vec4(aPos, 1.0); }
"""

DEPTH_FRAG = """
#version 330 core
out vec4 frag;
void main() {
    vec4 enc = vec4(1.0, 255.0, 65025.0, 16581375.0) * gl_FragCoord.z;
    enc = fract(enc);
    enc -= enc.yzww * vec4(1.0 / 255.0, 1.0 / 255.0, 1.0 / 255.0, 0.0);
    frag = enc;
}
"""

FRAG = """
#version 330 core
in vec3 vPos;
in vec3 vNrm;
in vec2 vUV;
in vec4 vLP;
in vec4 vEx;
out vec4 frag;
uniform vec3 uEye;
uniform vec3 uColor;
uniform float uRough, uSheen, uRelief, uKnitMM, uHeather, uSlub, uOpacity;
uniform int uKnit;
uniform int uMode;          // 0 tela, 1 maniquí, 2 suelo, 3 fondo de estudio
uniform sampler2D uArt;     // arte de la pieza (fashion_design.render_piece), en mm del patrón
uniform int uArtOn;
uniform int uTwoSided;    // el cuello doblado enseña por fuera su cara de dentro
uniform int uWash;          // 0 sin lavado, 1 vintage, 2 desteñido, 3 ácido, 4 mineral (fashion_doc.WASHES)
uniform float uWashAmt;
uniform int uInsideOn;      // forro: color de la cara de dentro (capucha)
uniform vec3 uInside;
uniform vec4 uArtRect;      // x0, y0, x1, y1 (mm); fila 0 de la imagen = y1
uniform int uCut;           // forma de la etiqueta (fashion_doc.LABEL_SHAPES; 0 = rectángulo, sin recorte)
uniform vec4 uCutRect;      // su caja en mm del patrón

bool insideCut(vec2 p) {    // la misma regla que fashion_doc.inside_label
    float u = (p.x - uCutRect.x) / max(uCutRect.z - uCutRect.x, 1e-3);
    float t = (uCutRect.w - p.y) / max(uCutRect.w - uCutRect.y, 1e-3);
    if (uCut == 1) { vec2 c = clamp(vec2(u, t), vec2(0.25), vec2(0.75)); return length(vec2(u, t) - c) <= 0.25; }
    if (uCut == 2) return length(vec2(u, t) - 0.5) <= 0.5;
    if (uCut == 3) return t <= 0.7 + 0.3 * abs(2.0 * u - 1.0);
    if (uCut == 4) return t <= 0.5 || length(vec2(u, t) - 0.5) <= 0.5;
    return true;
}
uniform int uGobo;
uniform float uGoboS;
uniform vec3 uBgBottom, uBgTop;
uniform vec2 uBgY;          // altura del suelo y del final del degradado
uniform int uBgTex;
uniform vec2 uViewport;
uniform vec3 uL0, uL1, uL2;
uniform vec3 uI;            // intensidades
uniform float uAmb;
uniform sampler2D uShadow;
uniform int uUseShadow;
uniform float uTexel;
uniform float uSel;
uniform vec3 uFloorC;
uniform vec2 uFloorCenter;
uniform float uFloorR;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
float knitH(vec2 uv) {
    vec2 q = uv / max(uKnitMM, 0.05);
    if (uKnit == 1) {                       // jersey: columnas de mallas en V
        float r = q.y * 1.3;
        float v = abs(fract(r) - 0.5);
        float col = fract(q.x + (fract(r) < 0.5 ? v : -v) * 0.55);
        return 1.0 - pow(abs(col - 0.5) * 2.0, 1.6);
    }
    if (uKnit == 2) { return 0.5 + 0.5 * cos(6.2832 * q.x) * cos(6.2832 * q.y * 0.85); }
    if (uKnit == 3) { return vnoise(q * 2.0) * 0.6 + vnoise(q * 5.3) * 0.4; }
    if (uKnit == 4) { return 0.5 + 0.5 * cos(6.2832 * q.x); }
    if (uKnit == 5) { return 0.5 + 0.25 * cos(6.2832 * q.x) + 0.25 * cos(6.2832 * q.y * 1.2); }
    if (uKnit == 6) { vec2 f = fract(q * vec2(1.0, 0.87)) - 0.5; return smoothstep(0.17, 0.33, length(f)); }
    if (uKnit == 7) {
        vec2 g = fract(q);
        float grid = max(step(0.94, g.x), step(0.94, g.y));
        return 0.45 + 0.25 * cos(6.2832 * uv.x / 0.45) * cos(6.2832 * uv.y / 0.45) + grid * 0.5;
    }
    return 0.0;
}
float unpackD(vec4 c) { return dot(c, vec4(1.0, 1.0 / 255.0, 1.0 / 65025.0, 1.0 / 16581375.0)); }
float shadowF(vec3 N, vec3 L) {
    if (uUseShadow == 0) return 1.0;
    vec3 p = vLP.xyz / vLP.w * 0.5 + 0.5;
    if (p.z > 1.0 || p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
    float bias = (uMode == 2) ? 0.002 : max(0.006 * (1.0 - abs(dot(N, L))), 0.0025);
    float s = 0.0;
    for (int i = -2; i <= 2; i++)
        for (int j = -2; j <= 2; j++) {
            float d = unpackD(texture(uShadow, p.xy + vec2(i, j) * uTexel * 1.6));
            s += (p.z - bias > d) ? 0.0 : 1.0;
        }
    return s / 25.0;
}
vec3 toLin(vec3 c) { return pow(c, vec3(2.2)); }
float fbm(vec2 p) { return 0.5 * vnoise(p) + 0.27 * vnoise(p * 2.03) + 0.14 * vnoise(p * 4.1) + 0.09 * vnoise(p * 8.3); }
// gobo: 1 = luz, 0 = sombra, en coordenadas de la luz principal (unidades ≈ tamaño de la prenda)
// lavado de la prenda en mm del patrón: costuras y bajos se gastan más (vEx.x = costura, vEx.y = bajo)
vec3 washed(vec3 c) {
    if (uWash == 0 || uWashAmt <= 0.0) return c;
    vec3 lw = vec3(0.2126, 0.7152, 0.0722);
    float lum = dot(c, lw);
    float edgeW = 1.0 - smoothstep(0.0, 28.0, min(vEx.x, vEx.y));
    float m;
    vec3 b;
    if (uWash == 1) {                                   // vintage: apagado, algo cálido y desigual
        m = 0.35 + 0.55 * fbm(vUV / 90.0) + 0.5 * edgeW;
        b = mix(c, vec3(lum), 0.5) * 0.74 + vec3(0.06, 0.055, 0.04);
    } else if (uWash == 2) {                            // desteñido: más claro y bastante uniforme
        m = 0.6 + 0.25 * fbm(vUV / 220.0) + 0.3 * edgeW;
        b = 1.0 - (1.0 - c) * 0.62;
        b = mix(b, vec3(dot(b, lw)), 0.25);
    } else if (uWash == 3) {                            // ácido: vetas de lejía marmoleadas
        vec2 q = vUV / 85.0;
        q += 1.7 * vec2(fbm(q * 1.3 + 3.1), fbm(q * 1.3 + 7.7));
        float vein = 1.0 - smoothstep(0.0, 0.11, abs(fbm(q * 1.8) - 0.5));
        float spot = smoothstep(0.58, 0.78, fbm(vUV / 32.0 + 11.0));
        m = vein * 0.95 + spot * 0.45 + edgeW * 0.3;
        b = mix(vec3(lum * 0.35 + 0.38, lum * 0.35 + 0.37, lum * 0.35 + 0.35), c, 0.12);
    } else {                                            // mineral: nubes claras y suaves
        m = smoothstep(0.38, 0.72, fbm(vUV / 55.0 + 5.0)) * 0.85 + edgeW * 0.25;
        b = 1.0 - (1.0 - mix(c, vec3(lum), 0.45)) * 0.5;
    }
    return mix(c, b, clamp(m, 0.0, 1.0) * uWashAmt);
}
float segD(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
}
float goboLit(vec2 q) {
    if (uGobo == 1) {                                   // ventana de cuatro hojas, algo girada
        vec2 r = mat2(0.96, 0.28, -0.28, 0.96) * (q - vec2(0.15, 0.1));
        vec2 a = abs(r);
        float inW = (1.0 - smoothstep(0.62, 0.68, a.x)) * (1.0 - smoothstep(0.82, 0.88, a.y));
        float bars = smoothstep(0.018, 0.04, a.x) * smoothstep(0.018, 0.04, a.y);
        return inW * bars;
    }
    if (uGobo == 2) {                                   // persiana: lamas inclinadas
        float t = fract((q.y + 0.35 * q.x) * 7.0);
        return smoothstep(0.30, 0.38, t) * (1.0 - smoothstep(0.86, 0.94, t));
    }
    if (uGobo == 3) {                                   // hojas: luz moteada entre ramas
        float n = fbm(q * 3.2 + vec2(7.0, 3.0));
        return smoothstep(0.50, 0.58, n);
    }
    if (uGobo == 4) {                                   // palmera: hojas que cuelgan de la copa, con foliolos
        vec2 O = vec2(0.7, 0.95);                      // copa, arriba a la derecha (el tronco sale del cuadro)
        float lit = smoothstep(0.05, 0.08, segD(q, O, O + vec2(0.35, 1.6)));
        for (int i = 0; i < 7; i++) {
            float fi = float(i);
            float a = radians(145.0 + fi * 27.0 + 8.0 * sin(fi * 2.3));
            vec2 dir = vec2(cos(a), sin(a));
            vec2 d = q - O;
            float L = 1.75 + 0.35 * sin(fi * 1.7 + 0.5);
            float x = dot(d, dir);
            d.y += 0.32 * x * x / L;                     // la hoja se dobla hacia abajo
            float y = dot(d, vec2(-dir.y, dir.x));
            x = dot(d, dir);
            if (x < 0.0 || x > L) continue;
            float t = x / L;
            float w = 0.30 * sin(3.14159 * min(t * 1.08, 1.0)) * (0.55 + 0.45 * t);
            float ph = x * 15.0 - abs(y) * 11.0 + 0.7 * fbm(q * 4.0 + fi);   // foliolos en V
            float blade = max(1.0 - smoothstep(0.33, 0.47, abs(fract(ph) - 0.5)), 1.0 - smoothstep(0.12, 0.3, t));
            float inF = 1.0 - smoothstep(w * 0.7, w * 1.05 + 0.03, abs(y) + 0.05 * fbm(q * 9.0 + fi));
            float rach = (1.0 - smoothstep(0.006, 0.018, abs(y))) * (1.0 - t * 0.5);
            lit = min(lit, 1.0 - max(inF * blade, rach));
        }
        return lit;
    }
    if (uGobo == 5) {                                   // ramas: tres que entran por la izquierda, ramitas y hojas
        float lit = 1.0;
        for (int i = 0; i < 3; i++) {
            float fi = float(i);
            vec2 p0 = vec2(-1.5, 0.85 - fi * 0.6 + 0.12 * sin(fi * 3.1));
            vec2 dir = normalize(vec2(1.0, -0.22 + 0.25 * sin(fi * 1.9)));
            float th = 0.05 - fi * 0.008;
            for (int k = 0; k < 6; k++) {
                float fk = float(k);
                vec2 p1 = p0 + 0.42 * normalize(dir + vec2(0.0, 0.22 * sin(fk * 1.3 + fi * 2.0)));
                float tk = th * (1.0 - fk / 7.5);
                lit = min(lit, smoothstep(tk, tk + 0.02, segD(q, p0, p1)));
                float sd = (mod(fk + fi, 2.0) < 1.0) ? 1.0 : -1.0;
                vec2 td = normalize(dir + sd * vec2(-dir.y, dir.x) * (0.9 + 0.3 * sin(fk + fi)));
                vec2 p2 = p1 + (0.22 + 0.08 * sin(fk * 2.0 + fi)) * td;
                lit = min(lit, smoothstep(tk * 0.4, tk * 0.4 + 0.015, segD(q, p1, p2)));
                for (int j = 0; j < 4; j++) {               // hojas en la punta de la ramita
                    float fj = float(j) + fk * 1.7 + fi;
                    vec2 ld = vec2(cos(fj * 2.4), sin(fj * 2.4));
                    vec2 c = p2 + 0.075 * ld;
                    vec2 r = q - c;
                    r = vec2(dot(r, ld), dot(r, vec2(-ld.y, ld.x)));
                    lit = min(lit, smoothstep(0.03, 0.05, length(r * vec2(0.8, 1.9))));
                }
                p0 = p1;
            }
        }
        return lit;
    }
    if (uGobo == 6) {                                   // foco circular
        return 1.0 - smoothstep(0.55, 0.95, length(q - vec2(0.05, 0.15)));
    }
    return 1.0;
}
float gobo() {
    if (uGobo == 0) return 1.0;
    vec2 q = vLP.xy / vLP.w * 1.6;
    float l = goboLit(q);
    if (uGobo == 6) return mix(1.0, l, uGoboS) * (1.0 + 0.9 * l * uGoboS);   // el foco además concentra la luz
    return mix(1.0, l, uGoboS);
}
void main() {
    vec3 V = normalize(uEye - vPos);
    vec3 L0 = normalize(uL0), L1 = normalize(uL1), L2 = normalize(uL2);
    if (uMode == 3) {
        vec3 Nb = normalize(vNrm);
        float sh = shadowF(Nb, L0) * gobo();
        float t = smoothstep(uBgY.x, uBgY.y, vPos.y);
        vec3 alb = toLin(mix(uBgBottom, uBgTop, t));
        if (uBgTex == 1) alb *= 0.96 + 0.08 * fbm(vPos.xy / 90.0 + vPos.zz / 140.0);          // papel / yeso
        if (uBgTex == 2) {                                                                // hormigón
            vec2 pw = vPos.xy + vPos.zz * 0.7;
            float n = fbm(pw / 160.0) * 0.55 + fbm(pw / 38.0) * 0.3 + fbm(pw / 9.0) * 0.15;
            alb *= 0.74 + 0.5 * n;
            alb *= 1.0 - 0.12 * smoothstep(0.62, 0.7, fbm(pw / 55.0 + 17.0));     // manchas de humedad suaves
        }
        float nl = max(dot(Nb, L0), 0.0);
        vec3 col = alb * (0.42 * uAmb / 0.45 + 0.85 * uI.x * nl * sh + 0.25 * uI.y * max(dot(Nb, L1), 0.0));
        if (uGobo == 6) {                               // charco de luz detrás de la prenda: también sobre un fondo oscuro
            vec2 sp = (gl_FragCoord.xy / uViewport - vec2(0.5, 0.55)) * vec2(uViewport.x / uViewport.y, 1.0);
            float pool = (1.0 - smoothstep(0.12, 0.48, length(sp))) * uGoboS * uI.x;   // detrás de la prenda
            col += pool * (0.045 + 0.6 * alb) * (1.0 - smoothstep(0.05, 0.4, dot(alb, vec3(0.333))));
        }
        vec2 sc = gl_FragCoord.xy / uViewport - 0.5;
        col *= 1.0 - 0.35 * smoothstep(0.25, 0.85, length(sc * vec2(1.0, 0.8)));          // viñeta suave
        col = clamp((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 0.0, 1.0);
        frag = vec4(pow(col, vec3(1.0 / 2.2)), 1.0);
        return;
    }
    if (uMode == 2) {
        float sh = shadowF(vec3(0.0, 1.0, 0.0), L0);
        float r = length(vPos.xz - uFloorCenter);
        float a = 1.0 - smoothstep(uFloorR * 0.15, uFloorR, r);
        vec3 c = toLin(uFloorC) * (1.0 - 0.6 * (1.0 - sh) * a);
        frag = vec4(pow(c, vec3(1.0 / 2.2)), a);
        return;
    }
    if (uMode == 0 && uCut > 0 && !insideCut(vUV)) discard;
    vec3 N = normalize(vNrm);
    bool back = !gl_FrontFacing;
    if (back) N = -N;
    vec3 base = toLin((back && uInsideOn == 1) ? uInside : uColor);
    float rough = uRough, sheen = uSheen;
    float stitch = 0.0;
    float ao = 1.0;
    if (uMode == 0) {
        float fw = length(fwidth(vUV)) / max(uKnitMM, 0.05);
        float fade = 1.0 - smoothstep(0.25, 0.85, fw);
        float h = knitH(vUV) * uRelief * 0.4 * uKnitMM * fade;
        // costura: surco en la unión y el margen de costura que abulta al lado
        float sd = vEx.x;
        h += -0.55 * (1.0 - smoothstep(0.0, 1.3, sd)) + 0.45 * smoothstep(1.0, 2.6, sd) * (1.0 - smoothstep(4.0, 8.0, sd));
        // pespunte doble del bajo: el hilo hunde la tela a 6 y 12 mm del borde
        float td = vEx.y;
        float st = 0.0;
        for (int k = 1; k <= 2; k++) {
            float dl = abs(td - 6.0 * float(k));
            st = max(st, 1.0 - smoothstep(0.18, 0.55, dl));
        }
        float dash = smoothstep(0.15, 0.3, abs(fract((vUV.x * 0.92 + vUV.y * 0.39) / 3.2) - 0.5));
        h += -0.35 * st * (0.6 + 0.4 * dash) + 0.25 * (1.0 - smoothstep(0.0, 1.0, td)) - 0.15 * smoothstep(12.0, 15.0, td) * (1.0 - smoothstep(15.0, 20.0, td));
        stitch = st * dash;
        vec3 dpx = dFdx(vPos), dpy = dFdy(vPos);
        float dhx = dFdx(h), dhy = dFdy(h);
        vec3 r1 = cross(dpy, N), r2 = cross(N, dpx);
        float det = dot(dpx, r1);
        if (abs(det) > 1e-9) {
            vec3 grad = sign(det) * (dhx * r1 + dhy * r2);
            N = normalize(abs(det) * N - grad);
        }
        // variación de la tela: jaspeado, hilo flameado y algo de irregularidad grande
        float hn = mix(0.5, vnoise(vUV * vec2(2.2, 0.55)), fade);       // fibra: solo de cerca
        float hc = vnoise(vUV * vec2(0.21, 0.06));                      // jaspeado grande: siempre
        base *= mix(1.0, 0.55 + 0.9 * mix(hn, hc, 0.45), uHeather);
        base *= 1.0 + uSlub * 0.1 * (vnoise(vec2(vUV.x * 0.04, vUV.y * 1.3)) - 0.5);
        base *= 0.97 + 0.06 * vnoise(vUV / 30.0);
        base *= mix(1.0, 0.85 + 0.15 * knitH(vUV), uRelief * 0.5 * fade);
        if (uArtOn == 1 && !back) {
            // el arte va impreso en la tela: sigue sus pliegues, luces y punto (se aplica antes de iluminar)
            vec2 st = vec2((vUV.x - uArtRect.x) / (uArtRect.z - uArtRect.x), (uArtRect.w - vUV.y) / (uArtRect.w - uArtRect.y));
            vec4 art = texture(uArt, st);
            if (art.a > 0.002) {
                vec3 ink = toLin(art.rgb / art.a);
                ink *= mix(1.0, 0.9 + 0.1 * knitH(vUV), uRelief * fade);      // la tinta deja ver el punto
                base = mix(base, ink, art.a);
                rough = mix(rough, max(rough, 0.7), art.a);
                sheen *= 1.0 - 0.5 * art.a;
            }
        }
        base = washed(base);
        ao = back ? vEx.w : vEx.z;
        if (uTwoSided == 1) ao = max(vEx.z, vEx.w);
        ao *= mix(0.72, 1.0, smoothstep(0.0, 2.2, vEx.x));
        if (back && uTwoSided == 0) base *= 0.8;
    } else {
        rough = 0.6; sheen = 0.05;
    }
    vec3 Ls[3] = vec3[3](L0, L1, L2);
    float sh0 = shadowF(N, L0);
    vec3 diff = vec3(0.0), spec = vec3(0.0), sh = vec3(0.0);
    float shin = mix(90.0, 6.0, rough);
    for (int k = 0; k < 3; k++) {
        vec3 L = Ls[k];
        float I = uI[k] * (k == 0 ? sh0 * gobo() : 1.0);
        float nl = dot(N, L);
        diff += vec3(I * max((nl + 0.12) / 1.12, 0.0)) * (k == 0 ? 1.0 : mix(0.55, 1.0, ao));
        vec3 H = normalize(L + V);
        spec += vec3(I * pow(max(dot(N, H), 0.0), shin) * (1.0 - rough) * 0.35 * step(0.0, nl));
        sh += vec3(I * pow(1.0 - max(dot(N, V), 0.0), 3.0) * max(nl + 0.6, 0.0));
    }
    // entorno de estudio: cielo frío arriba, suelo cálido y oscuro abajo
    vec3 amb = mix(vec3(0.20, 0.19, 0.18), vec3(0.46, 0.47, 0.50), smoothstep(-0.6, 0.9, N.y)) * uAmb * ao;
    float fres = pow(1.0 - max(dot(N, V), 0.0), 4.0);
    vec3 col = base * (amb + diff * 0.9 * mix(0.8, 1.0, ao)) + spec * ao + sh * sheen * 0.35 * mix(base, vec3(0.9), 0.35) * ao
             + fres * 0.06 * ao * mix(vec3(0.35), vec3(0.8, 0.82, 0.86), smoothstep(-0.2, 0.8, N.y));
    // hilo del pespunte: del color de la tela, algo más claro y satinado
    col = mix(col, col * 1.25 + 0.015, stitch * 0.55);
    if (uSel > 0.0) {
        float rim = pow(1.0 - abs(dot(N, V)), 2.0);
        col = mix(col, vec3(0.92, 0.02, 0.25), uSel * (0.18 + 0.5 * rim));
    }
    col *= 1.3;                                            // exposición para el tono ACES
    col = clamp((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 0.0, 1.0);
    frag = vec4(pow(col, vec3(1.0 / 2.2)), uMode == 0 ? uOpacity : 1.0);
}
"""


# ------------------------------------------------------------------ matemática de cámara (numpy, filas)


def perspective(fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(math.radians(fov_deg) / 2)
    return np.array([[f / aspect, 0, 0, 0], [0, f, 0, 0],
                     [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)], [0, 0, -1, 0]], float)


def ortho(l, r, b, t, n, f) -> np.ndarray:
    return np.array([[2 / (r - l), 0, 0, -(r + l) / (r - l)], [0, 2 / (t - b), 0, -(t + b) / (t - b)],
                     [0, 0, -2 / (f - n), -(f + n) / (f - n)], [0, 0, 0, 1]], float)


def look_at(eye, target, up=(0, 1, 0)) -> np.ndarray:
    eye, target, up = (np.asarray(v, float) for v in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    s = np.cross(f, up)
    if np.linalg.norm(s) < 1e-6:
        s = np.cross(f, (0, 0, -1))
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


def qmat(m: np.ndarray) -> QMatrix4x4:
    return QMatrix4x4(*[float(v) for v in np.asarray(m, float).ravel()])


class Camera:
    def __init__(self):
        self.target = np.zeros(3)
        self.yaw, self.pitch, self.dist, self.fov = 0.0, 4.0, 2000.0, 30.0
        self.radius = 600.0

    def eye(self) -> np.ndarray:
        y, p = math.radians(self.yaw), math.radians(self.pitch)
        return self.target + self.dist * np.array([math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y)])

    def fit(self, bbox) -> None:
        lo, hi = (np.asarray(v, float) for v in bbox)
        self.target = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo) / 2)
        self.dist = self.radius / math.sin(math.radians(self.fov) / 2) * 0.92

    def set_fov(self, fov: float) -> None:
        """Cambia la perspectiva sin cambiar el encuadre (como un dolly zoom)."""
        half = math.tan(math.radians(self.fov) / 2) * self.dist
        self.fov = max(8.0, min(70.0, fov))
        self.dist = half / math.tan(math.radians(self.fov) / 2)

    def matrices(self, aspect: float):
        view = look_at(self.eye(), self.target)
        near = max(5.0, self.dist - self.radius * 3)
        proj = perspective(self.fov, aspect, near, self.dist + self.radius * 4)
        return proj, view

    def ray(self, x: float, y: float, w: int, h: int):
        proj, view = self.matrices(w / max(h, 1))
        inv = np.linalg.inv(proj @ view)
        nx, ny = 2 * x / w - 1, 1 - 2 * y / h
        a = inv @ np.array([nx, ny, -1, 1.0])
        b = inv @ np.array([nx, ny, 1, 1.0])
        a, b = a[:3] / a[3], b[:3] / b[3]
        return a, b - a


def _rot_y(v, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    x, y, z = v
    return (c * x + s * z, y, -s * x + c * z)


def _hex01(hexc: str):
    c = QColor(hexc)
    return c.redF(), c.greenF(), c.blueF()


def backdrop_geometry(center, radius: float, floor_y: float):
    """Fondo de estudio curvo alrededor de la prenda, con la pared detrás (−Z local): suelo, curva y pared."""
    R = float(radius)
    D, rc = 1.7 * R, 1.1 * R
    prof = []                                          # (z, y, nz, ny)
    for z in np.linspace(5.0 * R, -D + rc, 6):
        prof.append((z, floor_y, 0.0, 1.0))
    for a in np.linspace(0, math.pi / 2, 18)[1:]:
        prof.append((-D + rc - rc * math.sin(a), floor_y + rc - rc * math.cos(a), math.sin(a), math.cos(a)))
    for y in np.linspace(floor_y + rc, floor_y + 6.0 * R, 6)[1:]:
        prof.append((-D, y, 1.0, 0.0))
    xs = np.linspace(-6.0 * R, 6.0 * R, 9)
    pos, nrm = [], []
    for z, y, nz, ny in prof:
        for x in xs:
            pos.append((center[0] + x, y, center[2] + z))
            nrm.append((0.0, ny, nz))
    pos, nrm = np.array(pos), np.array(nrm)
    nx, nr = len(xs), len(prof)
    tri = []
    for j in range(nr - 1):
        for i in range(nx - 1):
            a0, a1, b0, b1 = j * nx + i, j * nx + i + 1, (j + 1) * nx + i, (j + 1) * nx + i + 1
            tri += [(a0, b0, a1), (a1, b0, b1)]
    return pos, nrm, np.zeros((len(pos), 2)), np.array(tri)


def _lin_color(hexc: str):
    c = QColor(hexc)
    return QVector3D(c.redF(), c.greenF(), c.blueF())


# ------------------------------------------------------------------ pintor común


class SceneRenderer:
    SHADOW = 2048

    def __init__(self):
        self.ok = False
        self.err = ""
        self.items: list[dict] = []
        self.mann = None
        self.floor = None
        self.shadow_fbo = None
        self.opts = {"light": "Estudio", "light_angle": 0.0, "shadows": True, "bg": BACKGROUNDS["Oscuro"],
                     "floor": True, "scene": None, "gobo": "Ninguna", "gobo_strength": 0.75}
        self.backdrop = None
        self.art: dict = {}            # pieza → {"tex": QOpenGLTexture, "rect": (x0, y0, x1, y1)}
        self.selected = None
        self.center = np.zeros(3)
        self.radius = 600.0
        self.floor_y = -500.0

    # --- recursos
    def init(self, ctx: QOpenGLContext) -> bool:
        self.f = ctx.functions()
        self.prog = self._program(VERT, FRAG)
        self.dprog = self._program(DEPTH_VERT, DEPTH_FRAG)
        self.ok = self.prog is not None and self.dprog is not None
        return self.ok

    def _program(self, vs, fs):
        p = QOpenGLShaderProgram()
        if not p.addShaderFromSourceCode(QOpenGLShader.Vertex, vs) or \
                not p.addShaderFromSourceCode(QOpenGLShader.Fragment, fs):
            self.err = p.log()
            return None
        p.bindAttributeLocation("aPos", 0)
        p.bindAttributeLocation("aNrm", 1)
        p.bindAttributeLocation("aUV", 2)
        if not p.link():
            self.err = p.log()
            return None
        return p

    def _upload(self, pos, nrm, uv, tri, extra=None) -> dict:
        idx = tri.reshape(-1)
        if extra is None:
            extra = np.tile([999.0, 999.0, 1.0, 1.0], (len(pos), 1))
        data = np.concatenate([pos[idx], nrm[idx], uv[idx], extra[idx]], axis=1).astype(np.float32)
        vao = QOpenGLVertexArrayObject()
        vao.create()
        vao.bind()
        buf = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
        buf.create()
        buf.bind()
        raw = data.tobytes()
        buf.allocate(raw, len(raw))
        for prog in (self.prog,):
            prog.bind()
            prog.enableAttributeArray(0)
            prog.enableAttributeArray(1)
            prog.enableAttributeArray(2)
            prog.enableAttributeArray(3)
            prog.setAttributeBuffer(0, GL_FLOAT, 0, 3, 48)
            prog.setAttributeBuffer(1, GL_FLOAT, 12, 3, 48)
            prog.setAttributeBuffer(2, GL_FLOAT, 24, 2, 48)
            prog.setAttributeBuffer(3, GL_FLOAT, 32, 4, 48)
            prog.release()
        vao.release()
        buf.release()
        return {"vao": vao, "buf": buf, "n": len(idx)}

    def clear(self) -> None:
        for it in (self.items + ([self.mann] if self.mann else []) + ([self.floor] if self.floor else [])
                   + ([self.backdrop] if self.backdrop else [])):
            it["vao"].destroy()
            it["buf"].destroy()
        self.items, self.mann, self.floor, self.backdrop = [], None, None, None

    def release(self) -> None:
        self.clear()
        self.set_art({}, replace=True)
        self.shadow_fbo = None

    def set_art(self, textures: dict, replace: bool = False) -> None:
        """{pieza: (QImage, rect) o None}. Con `replace`, las piezas que no vienen se quedan sin arte. Hace falta el
        contexto GL activo."""
        if replace:
            for pid in list(self.art):
                if pid not in textures:
                    self.art.pop(pid)["tex"].destroy()
        for pid, val in textures.items():
            old = self.art.pop(pid, None)
            if old:
                old["tex"].destroy()
            if val is None:
                continue
            img, rect = val
            tex = QOpenGLTexture(img.convertToFormat(QImage.Format_RGBA8888_Premultiplied),
                                 QOpenGLTexture.GenerateMipMaps)
            tex.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear)
            tex.setMagnificationFilter(QOpenGLTexture.Linear)
            tex.setWrapMode(QOpenGLTexture.ClampToEdge)
            self.art[pid] = {"tex": tex, "rect": tuple(map(float, rect))}

    def set_scene(self, mesh: dict | None, looks: dict, mannequin: dict | None) -> None:
        """`looks`: {pieza: {"color", "visual"}} (de fashion_materials.resolve)."""
        self.clear()
        if not mesh:
            return
        for pid, pc in mesh["pieces"].items():
            n = len(pc["pos"])
            ex = np.concatenate([pc.get("edge_d", np.full((n, 2), 999.0)), pc.get("ao", np.ones((n, 2)))], axis=1)
            it = self._upload(pc["pos"], pc["nrm"], pc["uv"], pc["tri"], ex)
            it["pid"] = pid
            it["two_sided"] = pc.get("role") == "collar"
            self.items.append(it)
        self.looks = looks
        lo, hi = (np.asarray(v, float) for v in mesh["bbox"])
        if mannequin is not None:
            self.mann = self._upload(mannequin["pos"], mannequin["nrm"], np.zeros((len(mannequin["pos"]), 2)),
                                     mannequin["tri"])
            self.floor_y = float(mannequin["floor"])
            lo = np.minimum(lo, mannequin["pos"].min(axis=0))
            hi = np.maximum(hi, mannequin["pos"].max(axis=0))
        else:
            self.floor_y = FM.floor_y(mesh, False)
        self.center = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo) / 2)
        R = self.radius * 3.0
        c = self.center
        fy = self.floor_y
        fp = np.array([[c[0] - R, fy, c[2] - R], [c[0] + R, fy, c[2] - R], [c[0] + R, fy, c[2] + R],
                       [c[0] - R, fy, c[2] + R]])
        self.floor = self._upload(fp, np.tile([0, 1.0, 0], (4, 1)), np.zeros((4, 2)), np.array([[0, 2, 1], [0, 3, 2]]))
        self.backdrop = self._upload(*backdrop_geometry(self.center, self.radius, fy))
        self.bbox = (lo, hi)

    def set_looks(self, looks: dict) -> None:
        self.looks = looks

    # --- dibujo
    def _lights(self):
        dirs, inten, amb = LIGHTS.get(self.opts["light"], LIGHTS["Estudio"])
        a = self.opts.get("light_angle", 0.0)
        return [_rot_y(d, a) for d in dirs], inten, amb

    def light_matrix(self, key) -> np.ndarray:
        d = np.asarray(key, float)
        d /= np.linalg.norm(d)
        R = self.radius * 1.6
        eye = self.center + d * R * 2
        return ortho(-R, R, -R, R, R * 0.2, R * 4) @ look_at(eye, self.center, (0, 1, 0) if abs(d[1]) < 0.95 else (0, 0, 1))

    def draw(self, cam: Camera, w: int, h: int, target_fbo: int) -> None:
        f = self.f
        bg = QColor(self.opts["bg"])
        dirs, inten, amb = self._lights()
        lvp = self.light_matrix(dirs[0])
        use_shadow = bool(self.opts.get("shadows")) and bool(self.items)
        if use_shadow:
            if self.shadow_fbo is None:
                fmt = QOpenGLFramebufferObjectFormat()
                fmt.setAttachment(QOpenGLFramebufferObject.Depth)
                self.shadow_fbo = QOpenGLFramebufferObject(self.SHADOW, self.SHADOW, fmt)
                f.glBindTexture(GL_TEXTURE_2D, self.shadow_fbo.texture())
                f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
                f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
                f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
                f.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
                f.glBindTexture(GL_TEXTURE_2D, 0)
            self.shadow_fbo.bind()
            f.glViewport(0, 0, self.SHADOW, self.SHADOW)
            f.glClearColor(1, 1, 1, 1)
            f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
            f.glEnable(GL_DEPTH_TEST)
            f.glDisable(GL_BLEND)
            self.dprog.bind()
            self.dprog.setUniformValue("uLVP", qmat(lvp))
            for it in self.items + ([self.mann] if self.mann else []):
                it["vao"].bind()
                self.dprog.enableAttributeArray(0)
                f.glDrawArrays(GL_TRIANGLES, 0, it["n"])
                it["vao"].release()
            self.dprog.release()
        f.glBindFramebuffer(GL_FRAMEBUFFER, target_fbo)
        f.glViewport(0, 0, w, h)
        scene = SCENES.get(self.opts.get("scene") or "")
        if not scene and (self.opts.get("gobo") or "Ninguna") != "Ninguna":
            scene = {"top": bg.name(), "bottom": bg.name(), "tex": 0}    # el gobo necesita una pared donde caer
        if scene:
            bg = QColor(scene["top"])
        f.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        f.glEnable(GL_MULTISAMPLE)
        if not self.items:
            return
        proj, view = cam.matrices(w / max(h, 1))
        p = self.prog
        p.bind()
        p.setUniformValue("uVP", qmat(proj @ view))
        p.setUniformValue("uLVP", qmat(lvp))
        e = cam.eye()
        p.setUniformValue("uEye", QVector3D(*map(float, e)))
        for k, nm in enumerate(("uL0", "uL1", "uL2")):
            p.setUniformValue(nm, QVector3D(*map(float, dirs[k])))
        p.setUniformValue("uI", QVector3D(*map(float, inten)))
        p.setUniformValue1f("uAmb", float(amb))
        p.setUniformValue1i("uUseShadow", 1 if use_shadow else 0)
        p.setUniformValue1f("uTexel", 1.0 / self.SHADOW)
        f.glActiveTexture(GL_TEXTURE1)
        f.glBindTexture(GL_TEXTURE_2D, self.shadow_fbo.texture() if use_shadow and self.shadow_fbo else 0)
        p.setUniformValue1i("uShadow", 1)
        f.glActiveTexture(GL_TEXTURE0)
        gname = self.opts.get("gobo") or "Ninguna"
        p.setUniformValue1i("uGobo", GOBOS.index(gname) if gname in GOBOS else 0)
        p.setUniformValue1f("uGoboS", float(self.opts.get("gobo_strength", 0.75)))
        p.setUniformValue("uViewport", float(w), float(h))
        p.setUniformValue("uModel", qmat(np.eye(4)))
        if scene and self.backdrop:
            c = self.center
            a = math.radians(cam.yaw)
            R = np.array([[math.cos(a), 0, math.sin(a), 0], [0, 1, 0, 0], [-math.sin(a), 0, math.cos(a), 0],
                          [0, 0, 0, 1.0]])
            T, Ti = np.eye(4), np.eye(4)
            T[:3, 3], Ti[:3, 3] = c, -c
            T[1, 3] = Ti[1, 3] = 0.0
            p.setUniformValue("uModel", qmat(T @ R @ Ti))
            p.setUniformValue1i("uMode", 3)
            p.setUniformValue("uBgBottom", QVector3D(*_hex01(scene["bottom"])))
            p.setUniformValue("uBgTop", QVector3D(*_hex01(scene["top"])))
            p.setUniformValue("uBgY", float(self.floor_y), float(self.floor_y + self.radius * 3.2))
            p.setUniformValue1i("uBgTex", int(scene.get("tex", 0)))
            f.glEnable(GL_DEPTH_TEST)
            self.backdrop["vao"].bind()
            f.glDrawArrays(GL_TRIANGLES, 0, self.backdrop["n"])
            self.backdrop["vao"].release()
            p.setUniformValue("uModel", qmat(np.eye(4)))
        # suelo
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        if self.opts.get("floor", True) and self.floor and not scene:
            fc = bg.lighter(112) if bg.lightness() < 128 else bg.darker(104)
            p.setUniformValue1i("uMode", 2)
            p.setUniformValue("uFloorC", _lin_color(fc.name()))
            p.setUniformValue("uFloorCenter", float(self.center[0]), float(self.center[2]))
            p.setUniformValue1f("uFloorR", float(self.radius * 2.2))
            f.glDisable(GL_DEPTH_TEST)
            self.floor["vao"].bind()
            f.glDrawArrays(GL_TRIANGLES, 0, self.floor["n"])
            self.floor["vao"].release()
        f.glEnable(GL_DEPTH_TEST)
        if self.mann:
            p.setUniformValue1i("uMode", 1)
            p.setUniformValue("uColor", _lin_color("#BFC0C3"))
            p.setUniformValue1f("uSel", 0.0)
            self.mann["vao"].bind()
            f.glDrawArrays(GL_TRIANGLES, 0, self.mann["n"])
            self.mann["vao"].release()
        p.setUniformValue1i("uMode", 0)
        for it in self.items:
            lk = self.looks.get(it["pid"], {"color": "#F4F4F1", "visual": {}})
            v = lk["visual"]
            p.setUniformValue("uColor", _lin_color(lk["color"]))
            p.setUniformValue1f("uRough", float(v.get("roughness", 0.85)))
            p.setUniformValue1f("uSheen", float(v.get("sheen", 0.35)))
            p.setUniformValue1f("uRelief", float(v.get("relief", 0.5)))
            p.setUniformValue1f("uKnitMM", float(v.get("knit_mm", 1.1)))
            p.setUniformValue1f("uHeather", float(v.get("heather", 0.0)))
            p.setUniformValue1f("uSlub", float(v.get("slub", 0.0)))
            p.setUniformValue1f("uOpacity", float(v.get("opacity", 1.0)))
            p.setUniformValue1i("uKnit", KNIT_ID.get(v.get("knit", "jersey"), 1))
            p.setUniformValue1f("uSel", 1.0 if it["pid"] == self.selected else 0.0)
            art = self.art.get(it["pid"])
            p.setUniformValue1i("uArtOn", 1 if art else 0)
            p.setUniformValue1i("uTwoSided", 1 if it.get("two_sided") else 0)
            wid, wamt = lk.get("wash") or (0, 0.0)
            p.setUniformValue1i("uWash", int(wid))
            p.setUniformValue1f("uWashAmt", float(wamt))
            p.setUniformValue1i("uInsideOn", 1 if lk.get("inside") else 0)
            p.setUniformValue("uInside", _lin_color(lk.get("inside") or "#000000"))
            cut = lk.get("cut")
            p.setUniformValue1i("uCut", int(cut[0]) if cut and cut[1] else 0)
            if cut and cut[1]:
                p.setUniformValue("uCutRect", QVector4D(*cut[1]))
            if art:
                f.glActiveTexture(GL_TEXTURE2)
                art["tex"].bind()
                p.setUniformValue1i("uArt", 2)
                p.setUniformValue("uArtRect", QVector4D(*art["rect"]))
                f.glActiveTexture(GL_TEXTURE0)
            it["vao"].bind()
            f.glDrawArrays(GL_TRIANGLES, 0, it["n"])
            it["vao"].release()
        p.release()
        f.glDisable(GL_BLEND)


# ------------------------------------------------------------------ widget


def surface_format(samples: int = 4) -> QSurfaceFormat:
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(samples)
    return fmt


class GarmentViewer(QOpenGLWidget):
    pieceClicked = Signal(str)        # "" = clic fuera de la prenda
    artDragged = Signal(str, float, float, int)   # pieza, x, y (mm del patrón), fase 0 empieza / 1 mueve / 2 suelta
    glFailed = Signal(str)
    cameraChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFormat(surface_format(4))
        self.r = SceneRenderer()
        self.cam = Camera()
        self.mesh = None
        self._pending = None
        self._pending_art: list = []
        self._press = None
        self._moved = False
        self._art = None
        self.art_hit = None               # función (pieza, punto del patrón) → True si ahí está el diseño elegido
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.OpenHandCursor)

    # --- escena
    def set_scene(self, mesh, looks, mannequin, refit: bool = True) -> None:
        self.mesh = mesh
        self._pending = (mesh, looks, mannequin)
        if refit and mesh is not None:
            lo, hi = mesh["bbox"]
            self.cam.fit((lo, hi))
        self.update()

    def set_looks(self, looks) -> None:
        self.r.set_looks(looks)
        self.update()

    def set_art(self, textures: dict, replace: bool = False) -> None:
        """Arte por pieza (fashion_design.art_textures); se sube a la GPU en el siguiente dibujo."""
        self._pending_art.append((textures, replace))
        self.update()

    def set_option(self, key, value) -> None:
        self.r.opts[key] = value
        self.update()

    def set_selected(self, pid) -> None:
        self.r.selected = pid
        self.update()

    def set_view(self, name: str) -> None:
        yaw, pitch = VIEWS[name]
        self.cam.yaw, self.cam.pitch = yaw, pitch
        if self.mesh is not None:
            self.cam.fit(self.mesh["bbox"])
        self.cameraChanged.emit()
        self.update()

    def set_fov(self, fov: float) -> None:
        self.cam.set_fov(fov)
        self.update()

    # --- GL
    def initializeGL(self) -> None:
        if not self.r.init(self.context()):
            self.glFailed.emit(self.r.err or "OpenGL 3.3 no disponible")

    def paintGL(self) -> None:
        if not self.r.ok:
            return
        if self._pending is not None:
            mesh, looks, mann = self._pending
            self._pending = None
            self.r.set_scene(mesh, looks, mann)
        while self._pending_art:
            tx, rep = self._pending_art.pop(0)
            self.r.set_art(tx, rep)
        dpr = self.devicePixelRatioF()
        self.r.draw(self.cam, int(self.width() * dpr), int(self.height() * dpr), self.defaultFramebufferObject())

    def release_gl(self) -> None:
        if self.r.ok and self.context() is not None:
            self.makeCurrent()
            self.r.release()
            self.doneCurrent()

    # --- ratón
    def _pick(self, pos):
        if self.mesh is None:
            return None
        o, dvec = self.cam.ray(pos.x(), pos.y(), self.width(), self.height())
        return FM.pick(self.mesh, o, dvec)

    def mousePressEvent(self, e) -> None:
        if (e.button() == Qt.LeftButton and not (e.modifiers() & Qt.ShiftModifier) and self.art_hit is not None
                and self.mesh is not None):
            hit = self._pick(e.position())
            if hit and self.art_hit(hit[0], hit[1]):
                self._art = hit
                self.artDragged.emit(hit[0], float(hit[1][0]), float(hit[1][1]), 0)
                self.setCursor(Qt.SizeAllCursor)
                return
        self._press = (e.position(), e.buttons(), self.cam.yaw, self.cam.pitch, self.cam.target.copy())
        self._moved = False
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e) -> None:
        if self._art is not None:
            hit = self._pick(e.position())
            if hit:
                self._art = hit
                self.artDragged.emit(hit[0], float(hit[1][0]), float(hit[1][1]), 1)
            return
        if not self._press:
            return
        p0, btn, yaw, pitch, tgt = self._press
        d = e.position() - p0
        if abs(d.x()) + abs(d.y()) > 3:
            self._moved = True
        if btn & Qt.LeftButton and not (e.modifiers() & Qt.ShiftModifier):
            self.cam.yaw = yaw - d.x() * 0.4
            self.cam.pitch = max(-80.0, min(85.0, pitch + d.y() * 0.3))
        else:
            k = 2 * self.cam.dist * math.tan(math.radians(self.cam.fov) / 2) / max(self.height(), 1)
            proj, view = self.cam.matrices(1.0)
            right, up = view[0, :3], view[1, :3]
            self.cam.target = tgt - right * d.x() * k + up * d.y() * k
        self.cameraChanged.emit()
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self._art is not None:
            hit, self._art = self._art, None
            self.artDragged.emit(hit[0], float(hit[1][0]), float(hit[1][1]), 2)
            self.setCursor(Qt.OpenHandCursor)
            return
        if self._press and not self._moved and self._press[1] & Qt.LeftButton and self.mesh is not None:
            o, dvec = self.cam.ray(e.position().x(), e.position().y(), self.width(), self.height())
            hit = FM.pick(self.mesh, o, dvec)
            self.pieceClicked.emit(hit[0] if hit else "")
        self._press = None
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, e) -> None:
        k = 0.88 if e.angleDelta().y() > 0 else 1 / 0.88
        self.cam.dist = max(self.cam.radius * 0.25, min(self.cam.radius * 12, self.cam.dist * k))
        self.cameraChanged.emit()
        self.update()

    def grab_image(self, scale: float = 2.0) -> QImage:
        """Imagen de la vista actual a `scale` veces el tamaño del visor (render aparte, no una captura)."""
        w, h = int(self.width() * scale), int(self.height() * scale)
        self.makeCurrent()
        try:
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
            fmt.setSamples(4)
            fbo = QOpenGLFramebufferObject(w, h, fmt)
            fbo.bind()
            self.r.draw(self.cam, w, h, fbo.handle())
            img = fbo.toImage()
            fbo.release()
        finally:
            self.doneCurrent()
        return img


# ------------------------------------------------------------------ fuera de pantalla


class OffscreenRenderer:
    """Mismo pintor sin ventana (miniaturas, imágenes y pruebas). `ok` es False si no hay OpenGL 3.3."""

    def __init__(self):
        self.ctx = QOpenGLContext()
        self.ctx.setFormat(surface_format(0))
        self.ok = bool(self.ctx.create())
        self.surface = QOffscreenSurface()
        self.surface.setFormat(self.ctx.format())
        self.surface.create()
        self.r = SceneRenderer()
        self.err = ""
        if self.ok:
            self.ok = self.ctx.makeCurrent(self.surface) and self.r.init(self.ctx)
            self.err = self.r.err
            self.ctx.doneCurrent()

    def render(self, mesh, looks, mannequin=None, view: str = "front", size: QSize = QSize(800, 1000),
               opts: dict | None = None, cam: Camera | None = None, samples: int = 4,
               art: dict | None = None) -> QImage:
        self.ctx.makeCurrent(self.surface)
        try:
            self.r.opts.update(opts or {})
            self.r.set_scene(mesh, looks, mannequin)
            self.r.set_art(art or {}, replace=True)
            if cam is None:
                cam = Camera()
                cam.yaw, cam.pitch = VIEWS.get(view, VIEWS["front"])
                lo, hi = self.r.bbox if mannequin is None else mesh["bbox"]
                cam.fit((lo, hi))
                cam.dist *= max(1.0, size.height() / max(size.width(), 1) * 0.8)
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
            fmt.setSamples(samples)
            fbo = QOpenGLFramebufferObject(size.width(), size.height(), fmt)
            fbo.bind()
            self.r.draw(cam, size.width(), size.height(), fbo.handle())
            img = fbo.toImage()
            fbo.release()
            return img
        finally:
            self.r.clear()
            self.ctx.doneCurrent()

    def close(self) -> None:
        if self.ok:
            self.ctx.makeCurrent(self.surface)
            self.r.release()
            self.ctx.doneCurrent()

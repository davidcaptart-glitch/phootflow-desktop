"""Pintor de escenas (`render3d.scene`) sobre OpenGL 3.3: materiales PBR metal/rugosidad, luces y aristas. Es la vista
de trabajo de RENDER, FORMS y SCULPT; la imagen final de calidad la hará otro motor.

- **Material**: GGX + Schlick, difuso de Lambert, barniz como segundo lóbulo, emisión, mapas base/orm/normal/oclusión/
  emisión. La transmisión se enseña como cristal transparente (sin refracción): se dibuja al final, de atrás adelante.
- **Luces**: hasta `MAX_LIGHTS` de la escena (sol en lux; punto, foco y área en candelas; el área, como un punto que
  suaviza el brillo según su tamaño) más el entorno de estudio (`render3d.glsl`). Sin luces encendidas, la principal
  del entorno. Proyectan sombra hasta `MAX_SHADOWS`, cada una en su cuadro del mapa, y pueden llevar una sombra
  proyectada (`gobo`: ventana, persiana, hojas…).
- **Modos** (`MODES`): `shaded`, `clay` (todo gris mate: solo la forma), `hidden` (plano, con sus aristas), `wire` y
  `shape` (la silueta: toda la figura en negro sobre blanco).
- Un mismo dibujo pinta varias vistas (`draw(panes)`), cada una con su cámara y su modo, con la sombra hecha una vez.

La geometría se sube una vez por primitiva y mover un objeto solo cambia su matriz. Todo en el hilo principal.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QImageReader, QVector2D, QVector3D, QVector4D
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLTexture,
                              QOpenGLVertexArrayObject)

from render3d import edges as ED
from render3d import envmap as EM
from render3d import exploded as EX
from render3d import gl as RG
from render3d import glsl as SL
from render3d import gobo as GO
from render3d import plate as PL
from render3d import scene as SC
from render3d import strokes as ST
from render3d import uv as UV
from render3d.camera import look_at, ortho, perspective
from render3d.glb import srgb_to_linear
from render3d.views import ViewCamera

MAX_LIGHTS = 8
MAX_FACETS = 64                                  # caras de una piedra tallada, como `NP` en el sombreador
MAX_SHADOWS = 4
MAX_TEX = 4096
MODES = {"shaded": "Material", "clay": "Arcilla", "hidden": "Líneas ocultas", "wire": "Alambre", "shape": "Silueta"}
SHAPE = ("#F4F5F7", "#0B0C10")               # la silueta: el fondo y la figura
GL_LINES, GL_SCISSOR_TEST, GL_POLYGON_OFFSET_FILL = 0x0001, 0x0C11, 0x8037
GL_CULL_FACE, GL_FRONT, GL_BACK, GL_CW, GL_CCW = 0x0B44, 0x0404, 0x0405, 0x0900, 0x0901
MAP_UNIT = {"base": 0, "orm": 1, "normal": 2, "occlusion": 3, "emissive": 4}
GOBO_UNIT = 9
SHADOW_UNIT, ENV_UNIT, NEAR_UNIT = 5, 6, 8      # la foto del entorno ocupa la 6 y la 7
MAX_NEAR = 64                     # piedras que ven lo que tienen alrededor (`SceneRenderer.look_around`)
SELECT = "#EB0573"                # el magenta de la interfaz
OPTS = {"env": "",                                    # vacío = el de la escena
        "bg": "", "shadows": True, "grid": True, "edges": True, "edge_color": "#14161B",
        "grid_color": "#7C818C", "exposure": 0.0, "mode": "shaded", "xray": False,
        "tone": "filmic",            # `glsl.TONES`
        "select": SELECT,            # color de lo elegido
        "strokes": None,             # líneas con grosor de `render3d.strokes`, sobre la escena
        "z_up": False}               # la escena viene de piezas con Z arriba (FORMS): los ejes, con sus colores
WALL = {"up": 2.8, "center": 3.4}   # hasta dónde llega el degradado en el fondo infinito, en radios de lo que se fotografía
XRAY = 0.28                       # lo que tapa cada superficie con rayos X

VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNrm;
layout(location = 2) in vec2 aUV;
layout(location = 3) in vec4 aExtra;     // tangente y signo de la bitangente
uniform mat4 uVP, uM, uNM;
uniform vec3 uScl;                       // lo que agranda la matriz: con ella, vLoc va en mm sobre los ejes de la pieza
out vec3 vLoc;
out vec3 vLNrm;
out vec3 vWorld;
out vec3 vNrm;
out vec2 vUV;
out vec4 vTan;
void main() {
    vec4 w = uM * vec4(aPos, 1.0);
    vWorld = w.xyz;
    vNrm = mat3(uNM) * aNrm;
    vTan = vec4(mat3(uM) * aExtra.xyz, aExtra.w);
    vUV = aUV;
    vLoc = aPos * uScl;
    vLNrm = aNrm / uScl;
    gl_Position = uVP * w;
}
"""

FRAG = """
#version 330 core
in vec3 vWorld;
vec3 vPos;                       // `vWorld`, o su sitio en el corte
in vec3 vNrm;
in vec2 vUV;
in vec4 vTan;
in vec3 vLoc;
in vec3 vLNrm;
out vec4 frag;
const int NL = 8;
uniform float uCatch;            // cuánto oscurece la sombra suelta; 0 = se está midiendo (`still`)
uniform vec4 uAway;              // lo que quita un corte (`render3d.exploded`); a cero, nada
uniform float uHatch;            // rayado de la cara del corte: píxeles entre rayas (con menos, hacia el otro lado); a cero, sin rayar
uniform float uSolid;            // maciza: 1, o −1 si viene del revés; hueca: 0
uniform vec4 uCap;               // color del corte; w = 0: el del material
uniform int uMode;               // 0 material, 1 arcilla, 2 líneas ocultas, 3 la sombra suelta, 4 lo lejos que está (uInk = hacia dónde, uFlat.xy = entre qué dos distancias)
uniform vec4 uView;              // xyz = ojo (w = 1) o dirección hacia quien mira (w = 0, ortográfica)
uniform vec4 uBase;              // lineal
uniform float uMetal, uRough, uCoat, uCoatRough, uIor, uTrans, uCut, uNScale;
uniform vec3 uEmis;
uniform sampler2D uTBase, uTOrm, uTNormal, uTOcc, uTEmis, uShadow;
uniform int uHBase, uHOrm, uHNormal, uHOcc, uHEmis;
uniform mat4 uM;
uniform vec3 uScl;
uniform int uReal;               // la textura en mm sobre la pieza (`scene.TEX`), no con las UV de la malla
uniform vec4 uTexM;              // 2×2 por filas
uniform vec2 uTexO;
uniform int uDetail;             // relieve y oclusión con su propia colocación
uniform vec4 uDetM;
uniform vec2 uDetO;
uniform vec4 uWallA, uWallB;     // fondo infinito degradado (lineal): uWallA.w = 0 no, 1 hacia arriba, 2 desde el centro; uWallB.w = hasta dónde (mm)
uniform vec3 uWallC;             // desde dónde: el suelo, o la pared justo detrás de lo que se fotografía
uniform vec4 uInside;            // color de la cara de dentro (w = 1 si lo tiene)
uniform int uCount;
uniform int uLSlot[NL];          // su cuadro en el mapa de sombras (-1 = no tiene)
uniform int uLGobo[NL];          // sombra proyectada (`glsl.GOBOS`); en negativo, sin sombra propia
uniform float uLGoboS[NL];
uniform vec4 uLGoboP[NL];        // si es una imagen: cómo va puesta (`gobo.placement`)
uniform sampler2D uTGobo;        // esas imágenes, una debajo de otra
uniform float uGoboN;            // cuántas
uniform mat4 uLVP[5];
uniform float uSBias[5];
uniform float uTiles;            // cuadros por lado del mapa
uniform vec4 uLPos[NL];          // xyz, w = tipo (0 sol, 1 punto, 2 foco, 3 área)
uniform vec3 uLDir[NL];          // hacia donde alumbra
uniform vec3 uLCol[NL];
uniform vec4 uLPar[NL];          // alcance (mm), coseno interior, coseno exterior, radio (mm)
uniform vec3 uLRX[NL], uLRY[NL];  // lados de una luz de área: hacia dónde, partido por la mitad de lo que mide
uniform vec2 uLOn[NL];           // si le da a esta pieza, y si brilla en ella
uniform vec4 uFloor;             // lo que devuelve el suelo del fondo (lineal); w = 1 si lo hay
uniform vec4 uPool;              // dónde está más iluminado, y hasta dónde (mm)
const int NP = 64;
uniform vec4 uGem[NP];           // caras de una piedra tallada: hacia fuera y su distancia
uniform int uGemN;               // 0 = no lo es
uniform float uGemD;             // lo que mide (mm)
uniform sampler2D uNear;         // lo que se ve desde el centro de la piedra: seis caras de un cubo; a = a cuántos mm
uniform vec4 uNearC;             // ese centro; w = 1 si se ha mirado
uniform int uSeeGem;             // este metal está junto a la piedra de `uGem`: la refleja
uniform vec4 uGemMat;            // de qué es: color e índice
uniform vec4 uLook;              // w = 1: se está mirando desde ese punto
uniform float uTexel;
uniform float uAmb, uExp, uSel, uXray;
uniform float uFill;
uniform vec4 uSky;               // de dónde viene la luz del entorno en esta muestra; w = su cuadro de sombras, -1 = no se mira
uniform float uGround;           // lo que llega de debajo del suelo; negativo = no hay suelo
uniform vec3 uSelC, uFlat, uInk;
""" + SL.ENV_UNIFORMS + SL.COMMON + SL.VIEW + SL.ENV + EM.USE + """
vec3 envR(vec3 d, float r) { d = envTurn(d); return uPhoto == 1 ? photo(d, r) * uAmb : env(d, r) * uAmb * 1.4; }
vec3 envD(vec3 n) {
    n = envTurn(n);
    if (uPhoto == 1) return photoDiffuse(n) * uAmb;
    return mix(uEnvGround * 1.6, mix(uEnvHor, uEnvTop, 0.5), smoothstep(-0.8, 0.8, n.y)) * uAmb;
}
int uGobo = 0;                   // la que se está mirando: `goboLit` la lee
""" + SL.NOISE + SL.FBM + SL.GOBO + """
float shadowF(vec4 lp, int slot, float nl) {
    vec3 p = lp.xyz / lp.w * 0.5 + 0.5;
    if (lp.w <= 0.0 || p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
    p.z = min(p.z, 1.0);                                  // más allá de la escena: la sombra sigue por el fondo
    float b = uSBias[slot] * clamp(sqrt(1.0 - nl * nl) / max(nl, 0.05), 1.0, 12.0), s = 0.0;
    vec2 cell = vec2(slot % int(uTiles), slot / int(uTiles));
    for (int i = -2; i <= 2; i++)
        for (int j = -2; j <= 2; j++) {
            vec2 q = clamp(p.xy + vec2(i, j) * uTexel * 1.5, vec2(uTexel), vec2(1.0 - uTexel));
            s += (p.z - b > unpackD(texture(uShadow, (cell + q) / uTiles))) ? 0.0 : 1.0;
        }
    return s / 25.0;
}
float goboF(int i, vec4 lp) {
    uGobo = abs(uLGobo[i]);
    if (uGobo == 0 || uGobo == 9 || lp.w <= 0.0) return 1.0;
    float l;
    if (uGobo == 7) {
        vec2 q = lp.xy / lp.w * 1.6; vec4 g = uLGoboP[i];
        vec2 st = clamp(vec2(g.x * q.x + g.y * q.y, g.y * q.x - g.x * q.y) * 0.5 + 0.5, 0.002, 0.998);
        l = textureLod(uTGobo, vec2(st.x, (st.y + g.z) / uGoboN), 0.0).r;
        if (g.w > 0.5) l = 1.0 - l;
    } else l = goboLit(lp.xy / lp.w * 1.6);
    float k = mix(1.0, l, uLGoboS[i]);
    return uGobo == 6 ? k * (1.0 + 0.9 * l * uLGoboS[i]) : k;        // el foco además concentra la luz
}
float ggx(float nh, float a) { float d = nh * nh * (a * a - 1.0) + 1.0; return a * a / max(3.14159265 * d * d, 1e-7); }
float vis(float nl, float nv, float a) {
    float k = nl * sqrt(nv * nv * (1.0 - a * a) + a * a) + nv * sqrt(nl * nl * (1.0 - a * a) + a * a);
    return 0.5 / max(k, 1e-5);
}
vec3 envBRDF(vec3 F0, float r, float nv) {               // aproximación de Karis para el reflejo del entorno
    vec4 c = r * vec4(-1.0, -0.0275, -0.572, 0.022) + vec4(1.0, 0.0425, 1.04, -0.04);
    float a = min(c.x * c.x, exp2(-9.28 * nv)) * c.x + c.y;
    vec2 ab = vec2(-1.04, 1.04) * a + c.zw;
    return F0 * ab.x + ab.y;
}
// Lo que se refleja, además del entorno: el suelo y las luces de área, que en un metal se ven como paneles blancos.
float clearly(float r) { return 1.0 - smoothstep(0.2, 0.5, r); }          // en lo mate basta el brillo de siempre
vec3 panel(int i, vec3 P, vec3 d, float r) {
    float c = -dot(d, uLDir[i]), t = dot(P - uLPos[i].xyz, uLDir[i]) / max(c, 1e-4);
    if (c < 1e-3 || t <= 0.0) return vec3(0.0);
    vec3 q = P + d * t - uLPos[i].xyz;
    vec2 at = abs(vec2(dot(q, uLRX[i]), dot(q, uLRY[i]))), s = 0.04 + 2.0 * r * r * t * vec2(length(uLRX[i]), length(uLRY[i]));
    vec2 k = clamp((1.0 + s - at) / (2.0 * s), 0.0, 1.0) / max(s, vec2(1.0));
    return uLCol[i] / (3.14159265 * uLPar[i].w * uLPar[i].w * 1e-6) * k.x * k.y;
}
vec3 panels(vec3 P, vec3 d, float r) {
    vec3 s = vec3(0.0);
    for (int i = 0; i < uCount; i++) if (int(uLPos[i].w + 0.5) == 3 && uLOn[i].y > 0.5) s += panel(i, P, d, r);
    return min(s, vec3(6.0 / uExp));                       // más blanco que el blanco solo haría dientes en los bordes
}
vec3 around(vec3 P, vec3 d, float r) {
    vec3 c = envR(d, r);
    if (uFloor.w < 0.5) return c;
    vec2 q = (P + d * max(P.y - uPool.y, 0.0) / max(-d.y, 0.03) - uPool.xyz).xz / uPool.w;
    return mix(c, uFloor.rgb / (1.0 + dot(q, q)), smoothstep(0.05 + 0.5 * r, -0.12 - 0.5 * r, d.y));
}
// Piedra tallada: el rayo entra, rebota por dentro entre sus caras y sale; cada color se dobla un poco distinto.
vec4 nearAt(vec3 v) {
    vec3 a = abs(v); float c; vec2 st; vec2 cell;
    if (a.x >= a.y && a.x >= a.z) { c = v.x > 0.0 ? 0.0 : 1.0; st = vec2(sign(v.x) * v.z, v.y) / a.x; }
    else if (a.y >= a.z) { c = v.y > 0.0 ? 2.0 : 3.0; st = vec2(sign(v.y) * v.x, v.z) / a.y; }
    else { c = v.z > 0.0 ? 4.0 : 5.0; st = vec2(-sign(v.z) * v.x, v.y) / a.z; }
    int n = textureSize(uNear, 0).y / 2;
    cell = vec2(mod(c, 3.0), floor(c / 3.0));
    return texelFetch(uNear, ivec2(clamp((st * 0.5 + 0.5) * float(n), 0.0, float(n) - 1.0)) + ivec2(cell) * n, 0);
}
vec4 nearHit(vec3 P, vec3 d, float from) {                               // a pasos cada vez más largos, ¿se mete detrás de algo?
    if (uNearC.w < 0.5) return vec4(0.0);
    float t = from * uGemD;
    for (int i = 0; i < 8; i++) {
        vec3 q = P + d * t - uNearC.xyz;
        vec4 s = nearAt(q);
        float r = length(q);
        if (s.a > 0.0 && r > s.a - 0.01 * uGemD && r < s.a + 0.6 * t + 0.02 * uGemD) return vec4(s.rgb, 1.0);
        t *= 1.7;
    }
    return vec4(0.0);
}
vec3 outside(vec3 P, vec3 d) {
    vec4 h = nearHit(P, d, 0.03);
    if (h.a > 0.5) return min(h.rgb, vec3(12.0 / uExp));
    vec3 s = around(P, d, 0.0) + panels(P, d, 0.0);
    for (int i = 0; i < uCount; i++) {                                    // focos y bombillas: los destellos
        int type = int(uLPos[i].w + 0.5);
        if (type != 1 && type != 2 || uLOn[i].y < 0.5) continue;
        vec3 q = uLPos[i].xyz - P;
        float mm = length(q), a = max(uLPar[i].w / mm, 0.06), c = dot(q / mm, d);
        if (type == 2 && dot(-q / mm, uLDir[i]) < uLPar[i].z) continue;
        s += uLCol[i] / (3.14159265 * a * a * mm * mm * 1e-6) * smoothstep(1.0 - a * a * 0.6, 1.0 - a * a * 0.4, c);
    }
    return min(s, vec3(12.0 / uExp));
}
vec3 gem(vec3 P, vec3 V, vec3 N, vec3 color, float index) {
    vec3 got = vec3(0.0), tint = max(color, vec3(0.002));
    for (int ch = 0; ch < 3; ch++) {
        float ior = index + float(ch - 1) * 0.022 * (index - 1.0), thr = 1.0, path = 0.0, sum = 0.0;
        vec3 d = refract(-V, N, 1.0 / ior), p = P;
        for (int b = 0; b < 8; b++) {
            float best = 1e9; vec3 n = N;
            for (int k = 0; k < uGemN; k++) {
                float dn = dot(uGem[k].xyz, d);
                if (dn < 1e-4) continue;
                float t = max((uGem[k].w - dot(uGem[k].xyz, p)) / dn, 0.0);
                if (t < best) { best = t; n = uGem[k].xyz; }
            }
            if (best > 1e8) break;
            p += d * best; path += best;
            float ci = dot(n, d), s2 = ior * ior * (1.0 - ci * ci), F = 1.0;
            if (s2 < 1.0) {
                float ct = sqrt(1.0 - s2), rs = (ior * ci - ct) / (ior * ci + ct), rp = (ior * ct - ci) / (ior * ct + ci);
                F = 0.5 * (rs * rs + rp * rp);
                sum += thr * (1.0 - F) * pow(tint[ch], path / uGemD) * outside(p, refract(d, -n, ior))[ch];
            }
            thr *= F;
            if (thr < 0.01) break;
            d = reflect(d, n);
        }
        got[ch] = sum;
    }
    return got;
}
// Lo que refleja un metal junto a la piedra: la piedra, tallada de verdad; w = si la ve.
vec4 beside(vec3 P, vec3 d) {
    float a = 1e-3 * uGemD, z = 1e9; vec3 n = vec3(0.0); bool ok = false, out_ = false;
    for (int k = 0; k < uGemN; k++) {
        float dn = dot(uGem[k].xyz, d), gap = uGem[k].w - dot(uGem[k].xyz, P);
        if (abs(dn) < 1e-6) { if (gap < 0.0) out_ = true; continue; }
        float t = gap / dn;
        if (dn < 0.0) { if (t > a) { a = t; n = uGem[k].xyz; ok = true; } }
        else z = min(z, t);
    }
    if (ok && !out_ && a < z) {
        vec3 p = P + d * a;
        float f0 = pow((uGemMat.w - 1.0) / (uGemMat.w + 1.0), 2.0), F = f0 + (1.0 - f0) * pow(1.0 - max(dot(-d, n), 0.0), 5.0);
        return vec4(gem(p, -d, n, uGemMat.rgb, uGemMat.w) * (1.0 - F) + outside(p, reflect(d, n)) * F, 1.0);
    }
    return vec4(0.0);
}
vec2 onTex(vec2 p) { return vec2(dot(uTexM.xy, p), dot(uTexM.zw, p)); }
void main() {
    vPos = vWorld;
    if (dot(uAway, vec4(vWorld, 1.0)) > 0.0) discard;
    vec3 V = uView.w > 0.5 ? normalize(uView.xyz - vPos) : normalize(uView.xyz);
    vec3 Ng = normalize(vNrm);
    bool cap = false;
    if (uSolid != 0.0 && gl_FrontFacing == (uSolid < 0.0)) {              // por el corte de una maciza se vería su espalda: ahí va la cara del corte
        float k = dot(uAway.xyz, V);
        if (k > 1e-5) { vPos -= V * dot(uAway, vec4(vPos, 1.0)) / k; Ng = uAway.xyz; cap = true; }
    }
    float side = dot(Ng, V) < 0.0 ? -1.0 : 1.0;
    Ng *= side;
    if (uMode == 4) { frag = vec4(vec3(clamp((uFlat.y - dot(vPos, uInk)) / max(uFlat.y - uFlat.x, 1e-6), 0.0, 1.0)), 1.0); return; }
    if (uMode == 2) {
        vec3 c = mix(uFlat, uSelC, uSel * uFill);
        // contorno de lo curvo: el ángulo con la vista al cuadrado crece de forma lineal desde el borde, en píxeles
        float g = pow(dot(Ng, V), 2.0), px = g / max(fwidth(g), 1e-6);
        c = mix(uInk, c, smoothstep(0.7, 1.5, px));
        frag = vec4(c, 1.0);
        return;
    }
    vec4 base = uBase;
    if (uWallA.w > 0.5) base.rgb = mix(uWallA.rgb, uWallB.rgb, smoothstep(0.0, 1.0, uWallA.w > 1.5 ? distance(vPos, uWallC) / uWallB.w : 1.0 - (vPos.y - uWallC.y) / uWallB.w));
    float metal = uMetal, rough = uRough, occ = 1.0;
    vec3 N = Ng, emis = uEmis;
    if (uMode == 0) {
        vec3 T0 = vTan.xyz, B0 = cross(Ng * side, vTan.xyz) * vTan.w;            // hacia +u y hacia arriba de la imagen
        vec2 st = vUV, dx = dFdx(vUV), dy = dFdy(vUV);
        if (uReal == 1) {                                                       // por la cara del cubo a la que mira
            vec3 qx = dFdx(vLoc), qy = dFdy(vLoc), n = abs(cross(qx, qy)), U = vec3(1.0, 0.0, 0.0), W = vec3(0.0, -1.0, 0.0);
            if (n.x >= n.y && n.x >= n.z) U = vec3(0.0, 0.0, vLNrm.x < 0.0 ? 1.0 : -1.0);
            else if (n.y >= n.z) W = vec3(0.0, 0.0, vLNrm.y < 0.0 ? -1.0 : 1.0);
            else U = vec3(vLNrm.z < 0.0 ? -1.0 : 1.0, 0.0, 0.0);
            st = vec2(dot(U, vLoc), dot(W, vLoc)); dx = vec2(dot(U, qx), dot(W, qx)); dy = vec2(dot(U, qy), dot(W, qy));
            T0 = mat3(uM) * (U / uScl); B0 = -(mat3(uM) * (W / uScl));
        }
        vec2 sn = vec2(dot(uDetM.xy, st), dot(uDetM.zw, st)) + uDetO;
        vec2 nx = vec2(dot(uDetM.xy, dx), dot(uDetM.zw, dx)), ny = vec2(dot(uDetM.xy, dy), dot(uDetM.zw, dy));
        vec4 M = uDetail == 1 ? uDetM : uTexM;
        st = onTex(st) + uTexO; dx = onTex(dx); dy = onTex(dy);
        if (uDetail == 0) { sn = st; nx = dx; ny = dy; }
        if (uHBase == 1 && !cap) { vec4 t = textureGrad(uTBase, st, dx, dy); base *= vec4(fromSrgb(t.rgb), t.a); }
        if (cap && uCap.w > 0.5) { base.rgb = uCap.rgb; metal = 0.0; rough = max(rough, 0.55); }      // un color puesto es pintura: en un metal salía casi negro
        if (uInside.w > 0.5 && !cap && !gl_FrontFacing) base.rgb = uInside.rgb;
        if (base.a < uCut) discard;
        if (uHOrm == 1 && !cap) { vec3 t = textureGrad(uTOrm, st, dx, dy).rgb; rough *= t.g; metal *= t.b; }
        if (uHOcc == 1 && !cap) occ = textureGrad(uTOcc, sn, nx, ny).r;
        if (uHEmis == 1) emis *= fromSrgb(textureGrad(uTEmis, st, dx, dy).rgb);
        if (uHNormal == 1 && !cap && dot(T0, T0) > 1e-12) {
            vec3 t = textureGrad(uTNormal, sn, nx, ny).xyz * 2.0 - 1.0;
            t.xy *= uNScale;
            T0 = normalize(T0 - Ng * dot(T0, Ng)); B0 = normalize(B0 - Ng * dot(B0, Ng));
            float k = sign(M.x * M.w - M.y * M.z);               // la colocación también gira el relieve
            vec3 T = normalize((T0 * M.w + B0 * M.z) * k), B = (T0 * M.y + B0 * M.x) * k;
            B = normalize(B - T * dot(B, T));
            N = normalize(T * t.x + B * t.y + Ng * max(t.z, 1e-3));
        }
    } else {
        base = vec4(cap && uHatch != 0.0 ? (uCap.w > 0.5 ? uCap.rgb : uBase.rgb) : vec3(0.42), 1.0); metal = 0.0; rough = 0.9; emis = vec3(0.0);
        if (uMode == 3) N = Ng = vec3(0.0, 1.0, 0.0);
    }
    float coat = uMode == 0 ? uCoat : 0.0, trans = uMode == 0 ? uTrans * (1.0 - metal) : 0.0;
    float f0 = pow((uIor - 1.0) / (uIor + 1.0), 2.0);
    vec3 F0 = mix(vec3(f0), base.rgb, metal);
    vec3 diff = base.rgb * (1.0 - metal) * (1.0 - trans);
    float nv = max(dot(N, V), 1e-3), a0 = max(rough * rough, 0.002), ac = max(uCoatRough * uCoatRough, 0.002);
    vec3 clear = vec3(0.0), dsum = vec3(0.0), ssum = vec3(0.0), csum = vec3(0.0);
    for (int i = 0; i < uCount; i++) {
        if (uLOn[i].x < 0.5) continue;
        int type = int(uLPos[i].w + 0.5);
        vec3 L = -uLDir[i];
        float att = 1.0, spread = 0.0;
        if (type > 0) {
            vec3 d = uLPos[i].xyz - vPos;
            float mm = max(length(d), 1e-3);
            L = d / mm;
            float rad = uLPar[i].w, m2 = (mm * mm + rad * rad) * 1e-6;       // de mm a metros: candelas → lux
            att = 1.0 / m2;
            if (uLPar[i].x > 0.0) att *= pow(clamp(1.0 - pow(mm / uLPar[i].x, 4.0), 0.0, 1.0), 2.0);
            float c = dot(-L, uLDir[i]);
            if (type == 2) att *= smoothstep(uLPar[i].z, uLPar[i].y, c);
            if (type == 3) { att *= max(c, 0.0); spread = clamp(rad / (mm * 3.0), 0.0, 1.0); }
        }
        float nl = dot(N, L);
        if (nl <= 0.0 || att <= 0.0) continue;
        if (uLSlot[i] >= 0) {
            vec4 lp = uLVP[uLSlot[i]] * vec4(vPos, 1.0);
            att *= goboF(i, lp);
            if (uMode == 3) clear += uLCol[i] * (att * nl / 3.14159265);
            if (uLGobo[i] >= 0) att *= shadowF(lp, uLSlot[i], max(dot(Ng, L), 0.0));
        } else if (uMode == 3) clear += uLCol[i] * (att * nl / 3.14159265);
        if (uMode == 3) { dsum += uLCol[i] * (att * nl / 3.14159265); continue; }
        vec3 E = uLCol[i] * att * nl, H = normalize(L + V);
        float nh = max(dot(N, H), 0.0), vh = max(dot(V, H), 0.0), a = min(a0 + spread, 1.0);
        float norm = (a0 / a) * (a0 / a);                                    // más ancho, igual de energía
        vec3 F = F0 + (1.0 - F0) * pow(1.0 - vh, 5.0);
        dsum += E * (1.0 - F) / 3.14159265;
        if (uLOn[i].y < 0.5) continue;
        ssum += E * F * min(ggx(nh, a) * norm * vis(nl, nv, a0), 200.0) * (type == 3 ? 1.0 - clearly(rough) : 1.0);
        if (coat > 0.0) csum += E * (type == 3 ? 1.0 - clearly(uCoatRough) : 1.0) * (0.04 + 0.96 * pow(1.0 - vh, 5.0)) * min(ggx(nh, ac) * vis(nl, nv, ac), 200.0);
    }
    float sky = 1.0;                                                         // en la media de las muestras, lo que tapa la escena
    if (uSky.w > -0.5) {
        float nl = dot(N, uSky.xyz);
        sky = 0.0;
        if (nl > 0.0) sky = 4.0 * nl * (uSky.y < 0.0 && uGround >= 0.0 ? uGround : shadowF(uLVP[int(uSky.w)] * vec4(vPos, 1.0), int(uSky.w), max(dot(Ng, uSky.xyz), 0.0)));
    }
    if (uMode == 3) {                                                        // un suelo que no se ve: solo la parte de la luz que le quitan
        const vec3 W = vec3(0.2126, 0.7152, 0.0722);
        float amb = dot(envD(N), W), dark = 1.0 - (dot(dsum, W) + amb * sky) / max(dot(clear, W) + amb, 1e-6);
        frag = vec4(vec3(0.0), uCatch > 0.0 ? (1.0 - pow(clamp(1.0 - dark, 0.0, 1.0), 1.0 / 2.2)) * uCatch : dark);
        return;
    }
    vec3 R = reflect(-V, N);
    vec3 seen = around(vPos, R, rough) * mix(1.0, sky, rough);
    if (clearly(rough) > 0.0) seen += panels(vPos, R, rough) * clearly(rough) * smoothstep(0.0, 0.12, nv);
    if (uSeeGem == 1 && metal > 0.5) {
        float k = clearly(rough) * (1.0 - smoothstep(1.2, 2.0, distance(vPos, uNearC.xyz) / uGemD));
        vec3 q = vPos - uNearC.xyz;                    // tapado desde la piedra (la pared del chatón, otra garra): tampoco la ve
        k *= 1.0 - smoothstep(0.03, 0.08, (length(q) - nearAt(q).a) / uGemD);
        if (k > 0.0) { vec4 h = beside(vPos + Ng * 0.002 * uGemD, R); seen = mix(seen, min(h.rgb, vec3(6.0 / uExp)), k * h.a); }
    }
    vec3 shine = ssum + envBRDF(F0, rough, nv) * seen * occ, col = diff * (dsum + envD(N) * occ * sky) + shine + emis;
    if (coat > 0.0) {
        float Fc = (0.04 + 0.96 * pow(1.0 - nv, 5.0)) * coat;
        col = col * (1.0 - Fc) + (around(vPos, R, uCoatRough) + panels(vPos, R, uCoatRough) * clearly(uCoatRough)) * Fc + csum * coat;
    }
    float alpha = base.a;
    if (trans > 0.0) {                                                       // cristal: se ve lo de detrás y el reflejo
        float F = f0 + (1.0 - f0) * pow(1.0 - nv, 5.0);
        if (uGemN > 0) col += gem(vPos, V, N, base.rgb, uIor) * (1.0 - F) * trans;     // ya lleva lo de detrás
        else {                                                               // el brillo tapa lo que haga falta para verse entero
            vec3 b = min(shine * uExp, vec3(1.0));
            float tint = 0.6 * (1.0 - min(base.r, min(base.g, base.b)));
            float A = clamp(max(max(0.10 + F * 1.2, tint), max(b.r, max(b.g, b.b))), 0.0, 1.0);
            col = mix(col, shine / A + (base.rgb * envD(V) * tint + emis) / A, trans);
            alpha *= mix(1.0, A, trans);
        }
    }
    if (uLook.w > 0.5) { frag = vec4(col, distance(vPos, uLook.xyz)); return; }
    col = shown(col * uExp);
    if (cap && uHatch != 0.0) col = mix(col, col * 0.62, smoothstep(1.3, 0.5, abs(fract((gl_FragCoord.x + sign(uHatch) * gl_FragCoord.y) / abs(uHatch)) - 0.5) * abs(uHatch)));
    if (uSel > 0.0) col = mix(col, uSelC, min(1.0, uSel * (0.18 + 0.5 * pow(1.0 - nv, 2.0))));
    frag = vec4(col, alpha * uXray);
}
"""

LINE_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
uniform mat4 uMVP;
uniform float uPull;
out vec3 vAt;
void main() { vAt = aPos / 100.0; gl_Position = uMVP * vec4(aPos, 1.0); gl_Position.z -= uPull * gl_Position.w; }
"""

TURN_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aMid;
layout(location = 2) in vec3 aN0;
layout(location = 3) in vec3 aN1;
uniform mat4 uMVP;
uniform vec4 uEye;                       // desde dónde se mira, en el objeto; w = 0: una dirección
out vec3 vAt;
void main() {
    vec3 v = uEye.xyz - aMid * uEye.w;
    vAt = aPos / 100.0;
    gl_Position = dot(aN0, v) * dot(aN1, v) <= 0.0 ? uMVP * vec4(aPos, 1.0) : vec4(2.0, 2.0, 2.0, 1.0);
}
"""

LINE_FRAG = """
#version 330 core
out vec4 frag;
in vec3 vAt;
uniform vec4 uColor;
uniform float uFade;                     // cuadrícula: se desvanece antes de acabarse
uniform vec4 uAway;              // lo que quita un corte (`render3d.exploded`), en los ejes de la pieza; a cero, nada
void main() { if (dot(uAway, vec4(vAt * 100.0, 1.0)) > 0.0) discard; frag = vec4(uColor.rgb, uColor.a * (1.0 - uFade * smoothstep(0.35, 0.95, length(vAt)))); }
"""


GRAD_FRAG = """
#version 330 core
in vec2 vAt;
out vec4 frag;
""" + SL.GRAD + """void main() { frag = vec4(gradient(vAt * 2.0 - 1.0) + grain(gl_FragCoord.xy) / 255.0, 1.0); }
"""


PLATE_FRAG = """
#version 330 core
in vec2 vAt;
out vec4 frag;
uniform sampler2D uTex;
uniform vec4 uMap;
void main() { vec2 q = uMap.xy + (vAt * 2.0 - 1.0) * uMap.zw; frag = vec4(texture(uTex, vec2(q.x, 1.0 - q.y)).rgb, 1.0); }
"""


def _lin3(hexc: str, k: float = 1.0) -> QVector3D:
    c = QColor(hexc)
    return QVector3D(*[float(srgb_to_linear(v) * k) for v in (c.redF(), c.greenF(), c.blueF())])


def _srgb3(hexc: str) -> tuple[float, float, float]:
    c = QColor(hexc)
    return c.redF(), c.greenF(), c.blueF()


def decode(data: bytes, side: int = MAX_TEX) -> QImage | None:
    """Imagen de una textura, reducida si pasa de `side`. None si no es una imagen."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    ba = QByteArray(data)
    buf = QBuffer(ba)
    buf.open(QIODevice.ReadOnly)
    rd = QImageReader(buf)
    s = rd.size()
    if s.isValid() and max(s.width(), s.height()) > side:
        k = side / max(s.width(), s.height())
        rd.setScaledSize(QSize(max(1, round(s.width() * k)), max(1, round(s.height() * k))))
    img = rd.read()
    return None if img.isNull() else img


def jitter(li: dict, u: float, v: float) -> dict:
    """La misma luz desde otro punto de lo que mide (u, v en 0..1): la media de muchas da la sombra suave de verdad."""
    d = np.asarray(li["dir"], float)
    d = d / np.linalg.norm(d)
    x, y, _z = look_at(-d, np.zeros(3), (0, 1, 0) if abs(d[1]) < 0.95 else (0, 0, 1))[:3, :3]
    if li["type"] == "area":
        return {**li, "pos": np.asarray(li["pos"], float) + x * (u - 0.5) * li["size"][0] + y * (v - 0.5) * li["size"][1]}
    r, a = math.sqrt(u), 2 * math.pi * v
    off = x * r * math.cos(a) + y * r * math.sin(a)
    if li["type"] == "sun":
        return {**li, "dir": d + off * math.tan(math.radians(li["angle"] / 2))}
    return {**li, "pos": np.asarray(li["pos"], float) + off * li["radius"]}


def gem_planes(p: dict) -> np.ndarray | None:
    """Las caras de una piedra tallada, [[normal, punto]…]: un sólido cerrado, convexo y de facetas planas (de 10 a 64)."""
    pos, tri = np.asarray(p["pos"], float), np.asarray(p["tri"])
    if not 10 <= len(tri) <= 4000:
        return None
    size = float(np.linalg.norm(np.ptp(pos, axis=0)))
    tri = tri[np.unique(np.round(pos[tri].mean(axis=1) / max(size, 1e-9), 5), axis=0, return_index=True)[1]]        # sin caras repetidas
    a, b, c = (pos[tri[:, k]] for k in range(3))
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1)
    keep = area > 1e-9 * size * size
    if size <= 0 or not keep.any() or np.linalg.norm(n.sum(axis=0)) > 1e-3 * area.sum():        # abierta por algún lado
        return None
    n, a, face = n[keep] / area[keep, None], a[keep], tri[keep]
    if ((n[:, None] * np.asarray(p["nrm"], float)[face]).sum(axis=2) < 0.995).any():            # suavizada: no son facetas
        return None
    _u, first = np.unique(np.round(np.column_stack([n, (n * a).sum(axis=1) / size]), 3), axis=0, return_index=True)
    if not 10 <= len(first) <= MAX_FACETS or ((pos @ n[first].T) - (n[first] * a[first]).sum(axis=1) > 1e-3 * size).any():
        return None
    return np.column_stack([n[first], a[first]])


def grid_step(mm_per_px: float, px: float = 14.0) -> float:
    """Paso de la cuadrícula (1, 10, 100… mm) para que las líneas queden a `px` píxeles o más."""
    return 10.0 ** math.ceil(math.log10(max(mm_per_px * px, 1e-6)))


class _Look:
    """Una de las seis caras de lo que se ve desde un punto, en el orden que lee `nearAt`."""
    ortho = False
    FACES = (((1, 0, 0), (0, 1, 0)), ((-1, 0, 0), (0, 1, 0)), ((0, 1, 0), (0, 0, 1)), ((0, -1, 0), (0, 0, 1)), ((0, 0, 1), (0, 1, 0)), ((0, 0, -1), (0, 1, 0)))

    def __init__(self, at, face: int, near: float, far: float):
        self.at, (self.to, self.up), self.near, self.far = np.asarray(at, float), self.FACES[face], near, far

    def eye(self):
        return self.at

    def matrices(self, aspect: float):
        return perspective(90.0, aspect, self.near, self.far), look_at(self.at, self.at + np.array(self.to, float), self.up)


class SceneRenderer:
    SHADOW = 2048

    def __init__(self):
        self.ok, self.err = False, ""
        self.sc: dict | None = None
        self.opts = dict(OPTS)
        self.selected: set = set()                    # objetos
        self.faces: list = []                         # caras: [(objeto, primitiva, máscara de triángulos)]
        self.hidden: set = set()
        self.prims: dict = {}                         # id de la primitiva → lo subido a la GPU
        self.textures: dict = {}
        self.shadow_fbo, self.tiles, self.empty = None, 1, None
        self.grid = None
        self._rim: tuple = (None, None)               # el contorno del corte ya subido
        self._solid: dict = {}                        # malla → si está cerrada (`exploded.solid`); se mira al cortarla
        self._sel_items: list = []
        self._sel_dirty = False
        self.sample, self.flip = None, False          # `flip` = se mira reflejado (`render3d.reflection`)
        self.gprog = None                             # el fondo degradado
        self.phprog, self.quad, self.plates = None, None, {}              # tu foto detrás y la sombra suelta (`render3d.plate`)
        self._cells: dict = {}
        self.gobo_tex, self._gobo_rows, self._gobo_src = None, [], []         # las imágenes que tapan luces (`render3d.gobo`)
        self.sprog, self.strokes, self.tprog = None, None, None         # `render3d.strokes`: el programa se hace la primera vez
        self.photo = None                             # (lo que la trae, `envmap.EnvMap`)
        self.around: dict = {}                        # (objeto, primitiva) → lo que ve esa piedra (`look_around`)
        self.main_gem = None                          # la que reflejan los metales de su alrededor

    # --- recursos
    def init(self, ctx) -> bool:
        self.f = ctx.functions()
        self.prog, e1 = RG.program(VERT, FRAG)
        self.dprog, e2 = RG.program(RG.DEPTH_VERT, RG.DEPTH_FRAG)
        self.lprog, e3 = RG.program(LINE_VERT, LINE_FRAG)
        self.eprog, e4 = RG.program(EM.FULL_VERT, EM.FILTER)
        self.bprog, e5 = RG.program(EM.FULL_VERT, EM.BACK)
        self.err = e1 or e2 or e3 or e4 or e5
        self.ok = None not in (self.prog, self.dprog, self.lprog, self.eprog, self.bprog)
        return self.ok

    def _lines(self, seg: np.ndarray, prog=None, parts=(3,)) -> dict:
        data, prog = np.asarray(seg, np.float32).reshape(-1, sum(parts)), prog or self.lprog
        vao, buf = QOpenGLVertexArrayObject(), QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
        vao.create()
        vao.bind()
        buf.create()
        buf.bind()
        raw = data.tobytes()
        buf.allocate(raw, len(raw))
        prog.bind()
        for k, n in enumerate(parts):
            prog.enableAttributeArray(k)
            prog.setAttributeBuffer(k, RG.GL_FLOAT, 4 * sum(parts[:k]), n, 4 * sum(parts))      # el programa se queda activo: se llama a medio dibujo
        vao.release()
        buf.release()
        return {"vao": vao, "buf": buf, "n": len(data)}

    def set_scene(self, sc: dict | None) -> None:
        """Pone o actualiza la escena (contexto activo). Solo se sube lo que cambia: una primitiva nueva es otro dict."""
        self.sc = sc
        live = {id(p): p for me in (sc or {"meshes": {}})["meshes"].values() for p in me["prims"] if len(p["tri"])}
        for k in [k for k, it in self.prims.items() if live.get(k) is not it["prim"]]:
            self._drop(self.prims.pop(k))
        for k, p in live.items():
            if k not in self.prims:
                tan = UV.tangents(p)
                it = RG.upload(self.prog, p["pos"], p["nrm"], p["uv"], p["tri"], tan)
                lo, hi = p["pos"].min(axis=0), p["pos"].max(axis=0)
                it.update(prim=p, gem=gem_planes(p), center=(lo + hi) / 2, edge=None, wire=None, turn=None,
                          corners=np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]))
                self.prims[k] = it
        self._solid = {k: v for k, v in self._solid.items() if all(live.get(i) is not None for i in k)}
        tex = (sc or {"textures": {}})["textures"]
        for k in [k for k, (src, _t) in self.textures.items() if tex.get(k) is not src]:
            t = self.textures.pop(k)[1]
            if t is not None:
                t.destroy()
        for k in [k for k, (src, _t) in self.plates.items() if tex.get(k) is not src]:
            t = self.plates.pop(k)[1]
            if t is not None:
                t.destroy()
        behind = (sc or {}).get("plates", ())
        for k, t in tex.items():
            if k not in self.textures and k not in behind and t["mime"] != "image/vnd.radiance":
                img = decode(t["data"])
                gt = None
                if img is not None:
                    gt = RG.texture(img, premultiplied=False)
                    gt.setWrapMode(QOpenGLTexture.ClampToEdge if t.get("wrap") == "clamp" else QOpenGLTexture.Repeat)
                self.textures[k] = (t, gt)
        self._set_gobos(sc, tex)
        self._sel_dirty = True
        env = (sc or {"env": {}})["env"]
        src = tex.get(env.get("texture")) if env.get("kind") == "photo" else None
        key = (src, env.get("clip", 0.0)) if src else None
        if self.photo and (key is None or self.photo[0][0] is not src or self.photo[0][1] != key[1]):
            self.photo[1].destroy()
            self.photo = None
        if key and self.photo is None:
            self.photo = (key, EM.EnvMap(self.f, src["data"], key[1], self.eprog))

    def _set_gobos(self, sc: dict | None, tex: dict) -> None:
        """Sube las imágenes que tapan luces, si han cambiado."""
        use = list(dict.fromkeys(li["gobo_tex"] for li in (sc or {"lights": []})["lights"] if li["gobo"] == GO.IMAGE and li.get("gobo_tex") in tex))
        cells = []
        for k in list(use):
            try:
                cells.append(self._gobo_cell(tex[k]))
            except (OSError, ValueError):
                use.remove(k)
        self._gobo_rows, src = use, [id(c) for c in cells]
        if src == self._gobo_src:
            return
        self._gobo_src = src
        if self.gobo_tex is not None:
            self.gobo_tex.destroy()
            self.gobo_tex = None
        if cells:
            t = self.gobo_tex = QOpenGLTexture(QOpenGLTexture.Target2D)
            t.setFormat(QOpenGLTexture.R8_UNorm)
            t.setSize(GO.SIDE, GO.SIDE * len(cells))
            t.setMipLevels(1)
            t.allocateStorage(QOpenGLTexture.Red, QOpenGLTexture.UInt8)
            t.setData(QOpenGLTexture.Red, QOpenGLTexture.UInt8, np.concatenate(cells).tobytes())
            t.setMinMagFilters(QOpenGLTexture.Linear, QOpenGLTexture.Linear)
            t.setWrapMode(QOpenGLTexture.ClampToEdge)

    def _gobo_cell(self, t: dict) -> np.ndarray:
        old = self._cells.get(id(t))
        if old is None or old[0] is not t:
            old = self._cells[id(t)] = (t, GO.cell(t["data"]))
        return old[1]

    def _env(self, o: dict) -> dict:
        """El entorno que toca: el de la opción o el de la escena (con una foto, el de estudio queda de reserva)."""
        kind = o["env"] or (self.sc["env"].get("kind") if self.sc else "")
        return SL.ENVIRONMENTS.get(kind, SL.ENVIRONMENTS["studio"])

    def _photo(self, o: dict):
        return self.photo[1] if self.photo and self.photo[1].ok and not o["env"] else None

    def _drop(self, it: dict) -> None:
        RG.destroy(it)
        for k in ("edge", "wire", "turn"):
            if it[k]:
                RG.destroy(it[k])

    def release(self) -> None:
        """Suelta todo lo de la GPU (contexto activo)."""
        self.set_scene(None)
        if self._rim[1]:
            RG.destroy(self._rim[1])
        self._rim = (None, None)
        self.around, self.main_gem = {}, None
        for it in self._sel_items:
            RG.destroy(it["gl"])
        self._sel_items = []
        if self.grid:
            RG.destroy(self.grid["lines"])
            RG.destroy(self.grid["bold"])
            RG.destroy(self.grid["axis"])
            self.grid = None
        if self.strokes:
            self.strokes.release()
        self.strokes = self.sprog = self.tprog = self.gprog = self.phprog = None
        if self.quad:
            RG.destroy(self.quad)
            self.quad = None
        self.shadow_fbo = None

    def select(self, nodes=(), faces=()) -> None:
        self.selected, self.faces, self._sel_dirty = set(nodes), list(faces), True

    def _upload_faces(self) -> None:
        for it in self._sel_items:
            RG.destroy(it["gl"])
        self._sel_items, self._sel_dirty = [], False
        for nid, k, mask in self.faces:
            nd = SC.node(self.sc, nid) if self.sc else None
            me = self.sc["meshes"].get(nd["mesh"]) if nd else None
            if me is None or k >= len(me["prims"]):
                continue
            p = me["prims"][k]
            t = p["tri"][np.asarray(mask)]
            if len(t):
                self._sel_items.append({"node": nid, "gl": RG.upload(self.prog, p["pos"], p["nrm"], p["uv"], t)})

    # --- luces
    def _lights(self, e: dict) -> list[dict]:
        out = [li for li in self.sc["lights"] if li["on"] and SC.power(li) > 0][:MAX_LIGHTS]
        if not out and not self._photo(self.opts):
            out = [SC.light("sun", id="env", dir=[-v for v in e["key"]], intensity=e["key_i"] * math.pi)]
        return out

    @staticmethod
    def _box(todo) -> tuple[np.ndarray, np.ndarray]:
        """Caja de lo que se ve, con las ocho esquinas de cada pieza (se pide en cada imagen: no recorre los vértices)."""
        c = np.concatenate([it["corners"] @ m[:3, :3].T + m[:3, 3] for _nid, m, it, _mat in todo])
        return c.min(axis=0), c.max(axis=0)

    def _shadow_matrix(self, li: dict, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, float]:
        """(matriz de la luz, margen de profundidad) que cubre la caja de la escena."""
        c, r = (lo + hi) / 2, max(float(np.linalg.norm(hi - lo) / 2), 1e-3) * 1.05
        d = np.asarray(li["dir"], float)
        d = d / np.linalg.norm(d)
        up = (0, 1, 0) if abs(d[1]) < 0.95 else (0, 0, 1)
        if li["type"] == "sun":
            return ortho(-r, r, -r, r, r * 0.5, r * 3.5) @ look_at(c - d * r * 2, c, up), 0.0012
        eye = np.asarray(li["pos"], float)
        if li["type"] == "spot":
            fov, tgt = min(li["outer"] * 2 + 2, 150.0), eye + d
        else:                                         # punto y área: solo hacia la escena
            dist = float(np.linalg.norm(c - eye))
            tgt = c if dist > 1e-6 else eye + d
            fov = 150.0 if dist <= r * 1.05 else min(150.0, math.degrees(2 * math.asin(r / dist)) + 2)
        v = tgt - eye
        up = (0, 1, 0) if abs(v[1]) < 0.95 * np.linalg.norm(v) else (0, 0, 1)
        dist = float(np.linalg.norm(c - eye))
        near = max(dist - r, (dist + r) * 0.02)
        return perspective(fov, 1.0, near, dist + r) @ look_at(eye, tgt, up), 0.0006

    # --- lo que rodea a una piedra
    def look_around(self, on: bool = True) -> int:
        """Pinta lo que se ve desde el centro de cada piedra tallada, para que refracte el metal que la sujeta y ese metal la refleje. Se hace una vez, para una
        imagen acabada (`render3d.still`): si algo se mueve, hay que repetirlo. Apagado, todo sale como siempre. Devuelve cuántas piedras miran.

        Cada una ve los objetos opacos, no las demás piedras ni el fondo elegido (ese ya se refleja). El metal solo refleja la piedra si hay una que
        manda: con muchas iguales, un pavé, no se sabría cuál toca a cada punto."""
        self.around, self.main_gem = {}, None
        if not on or self.sc is None or self.opts["mode"] != "shaded" or self.opts["xray"]:
            return 0
        f, o = self.f, {**self.opts, "exposure": 0.0, "tone": "linear", "edges": False}
        todo, cast, lights, slots = self._ready(None)
        gems = []
        for nid, m, it, mat in cast:
            if it["gem"] is not None and mat["transmission"] > 0:
                c = it["corners"] @ m[:3, :3].T + m[:3, 3]
                gems.append((float(np.ptp(c, axis=0).max()), (c.min(axis=0) + c.max(axis=0)) / 2, nid, m, it, mat))
        solid = [t for t in cast if t[3]["transmission"] == 0 and t[3]["opacity"] >= 1 and t[3]["alpha"] != "blend"]
        if not gems or not solid:
            return 0
        gems = sorted(gems, key=lambda g: -g[0])[:MAX_NEAR]
        side, e = 256 if len(gems) <= 4 else 128 if len(gems) <= 16 else 64, self._env(o)
        lo, hi = self._box(solid)
        for size, c, nid, m, it, mat in gems:
            far = float(np.linalg.norm(np.maximum(np.abs(lo - c), np.abs(hi - c)))) * 1.01 + size
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setInternalTextureFormat(EM.RGBA16F)
            fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
            fbo = QOpenGLFramebufferObject(side * 3, side * 2, fmt)
            if not fbo.isValid():                              # sin memoria: esa piedra se queda como siempre
                continue
            fbo.bind()
            for cap in (GL_SCISSOR_TEST, GL_CULL_FACE, RG.GL_BLEND):
                f.glDisable(cap)
            f.glEnable(RG.GL_DEPTH_TEST)
            f.glDepthMask(True)
            f.glDepthFunc(0x0201)
            f.glViewport(0, 0, side * 3, side * 2)
            f.glClearColor(0, 0, 0, 0)
            f.glClear(RG.GL_COLOR_BUFFER_BIT | RG.GL_DEPTH_BUFFER_BIT)
            self.prog.bind()
            self.prog.setUniformValue("uLook", QVector4D(*map(float, c), 1.0))
            for k in range(6):
                cam = _Look(c, k, 0.01 * size, far)
                proj, view = cam.matrices(1.0)
                f.glViewport(k % 3 * side, k // 3 * side, side, side)
                self._draw_solid(cam, view, proj @ view, "shaded", o, e, "#000000", solid, lights, slots)
            self.prog.bind()
            self.prog.setUniformValue("uLook", QVector4D())
            self.prog.release()
            fbo.release()
            self.around[(nid, id(it["prim"]))] = (fbo, c, size, m, it, mat)
        first = next(iter(self.around), None)
        if first and (len(gems) == 1 or gems[0][0] > 1.5 * gems[1][0]):
            self.main_gem = first
        return len(self.around)

    def _beside(self, nid: str, it: dict, mat: dict) -> None:
        """Lo que rodea a la piedra que se va a pintar o, si es un metal, a la que tiene cerca."""
        p, key = self.prog, (nid, id(it["prim"]))
        see = self.opts["mode"] == "shaded" and key not in self.around and self.main_gem is not None and mat["metallic"] > 0.5 and mat["transmission"] == 0
        got = self.around.get(self.main_gem if see else key) if self.opts["mode"] == "shaded" else None
        p.setUniformValue1i("uSeeGem", 1 if see else 0)
        if got is None:
            p.setUniformValue("uNearC", QVector4D())
            return
        fbo, c, _size, m, gem, stone = got
        p.setUniformValue("uNearC", QVector4D(*map(float, c), 1.0))
        self.f.glActiveTexture(RG.GL_TEXTURE0 + NEAR_UNIT)
        self.f.glBindTexture(RG.GL_TEXTURE_2D, fbo.texture())
        if see:
            self._facets(gem, m, stone)
            k = _lin3(stone["color"])
            p.setUniformValue("uGemMat", QVector4D(k.x(), k.y(), k.z(), float(stone["ior"])))

    # --- dibujo
    def _ready(self, sample: dict | None) -> tuple[list, list, list, list]:
        """(lo que se pinta, lo que da sombra, luces, sombras ya hechas)."""
        o = self.opts
        e = self._env(o)
        todo, slots, lights = [], [], []             # slots = [(luz, matriz, margen)]
        if self.sc is not None:
            wm = SC.world_matrices(self.sc)
            for nd in SC.visible_nodes(self.sc, self.hidden):
                me = self.sc["meshes"].get(nd["mesh"])
                for p in (me["prims"] if me else ()):
                    if id(p) in self.prims:
                        todo.append((nd["id"], wm[nd["id"]], self.prims[id(p)],
                                     self.sc["materials"].get(p["mat"]) or SC.MATERIAL))
            lights = self._lights(e)
        back = {n["id"] for n in self.sc["nodes"] if n.get("role") == "backdrop"} if self.sc else set()
        cast = [t for t in todo if t[0] not in back]
        if cast:
            box, gobos = self._box(cast), [*SL.GOBOS, *([GO.IMAGE] if self._gobo_rows else ())]
            use = [i for i, li in enumerate(lights) if (o["shadows"] and li["shadow"]) or li["gobo"] in gobos[1:]]
            at = (lambda i: jitter(lights[i], *sample["lights"][i])) if sample else lights.__getitem__
            unseen = [SC.kept_off(self.sc, li, "shadow") for li in lights]
            slots = [(i, *self._shadow_matrix(at(i), *box)) for i in sorted(use, key=lambda i: not lights[i]["gobo"])[:MAX_SHADOWS]]
            if sample and (sample["sky"][1] >= 0 or sample["ground"] < 0):      # y, en el último cuadro, lo que tapa la luz del entorno
                slots.append((-1, *self._shadow_matrix({"type": "sun", "dir": [-v for v in sample["sky"]]}, *box)))
        self.sample = sample if cast else None
        if slots:
            self._draw_shadow(cast, slots, unseen)
        return todo, cast, lights, slots

    def draw(self, panes: list, w: int, h: int, target_fbo: int, sample: dict | None = None) -> None:
        """`panes` = [(cámara, (x, y, ancho, alto) en px desde arriba, {opciones de esa vista})]; w×h, todo el lienzo.
        `sample` = una muestra de `render3d.still`: {"lights": (u, v) de cada luz, "sky": dirección, "ground"}."""
        f, o = self.f, self.opts
        todo, _cast, lights, slots = self._ready(sample)
        f.glBindFramebuffer(RG.GL_FRAMEBUFFER, target_fbo)
        f.glEnable(RG.GL_MULTISAMPLE)
        for cap in (GL_SCISSOR_TEST, GL_CULL_FACE, 0x0B90):          # 0x0B90 = plantilla: lo que deja QPainter
            f.glDisable(cap)
        f.glDepthMask(True)
        f.glDepthFunc(0x0201)
        f.glViewport(0, 0, w, h)
        f.glClearColor(*_srgb3(o["edge_color"]), 1.0)            # lo que queda entre las vistas
        f.glClear(RG.GL_COLOR_BUFFER_BIT | RG.GL_DEPTH_BUFFER_BIT)
        if self._sel_dirty:
            self._upload_faces()
        f.glEnable(GL_SCISSOR_TEST)
        for cam, (x, y, pw, ph), own in panes:
            self._port = (x, h - y - ph, pw, ph)
            f.glViewport(*self._port)
            f.glScissor(x, h - y - ph, pw, ph)
            self._draw_pane(cam, pw, ph, {**o, **(own or {})}, todo, lights, slots)
        f.glDisable(GL_SCISSOR_TEST)

    def _draw_shadow(self, todo, slots, unseen) -> None:
        f, n = self.f, math.ceil(math.sqrt(len(slots)))
        if self.shadow_fbo is None or self.shadow_fbo.width() < self.SHADOW * n:
            self.shadow_fbo = None
            self.shadow_fbo = RG.shadow_fbo(f, self.SHADOW * n)
        self.tiles = self.shadow_fbo.width() // self.SHADOW
        self.shadow_fbo.bind()
        f.glDisable(GL_SCISSOR_TEST)
        f.glViewport(0, 0, self.shadow_fbo.width(), self.shadow_fbo.width())
        f.glClearColor(1, 1, 1, 1)
        f.glClear(RG.GL_COLOR_BUFFER_BIT | RG.GL_DEPTH_BUFFER_BIT)
        f.glEnable(RG.GL_DEPTH_TEST)
        f.glDisable(RG.GL_BLEND)
        self.dprog.bind()
        for k, (i, lvp, _b) in enumerate(slots):
            f.glViewport(k % self.tiles * self.SHADOW, k // self.tiles * self.SHADOW, self.SHADOW, self.SHADOW)
            for nid, m, it, mat in todo:
                if mat["transmission"] > 0.5 or mat["opacity"] < 0.5 or i >= 0 and nid in unseen[i]:
                    continue
                self.dprog.setUniformValue("uLVP", RG.qmat(lvp @ m))
                self.dprog.setUniformValue("uAway", self._local(nid, m))
                it["vao"].bind()
                f.glDrawArrays(RG.GL_TRIANGLES, 0, it["n"])
                it["vao"].release()
        self.dprog.release()

    def _draw_pane(self, cam, w, h, o, todo, lights, slots) -> None:
        f = self.f
        e, env = self._env(o), self.sc["env"] if self.sc else SC.ENV
        bg = SHAPE[0] if o["mode"] == "shape" else o["bg"] or env.get("bg") or e["bg"]
        f.glClearColor(*((0, 0, 0, 0) if o["tone"] == "linear" else (*_srgb3(bg), 1.0)))        # al acumular, el fondo va al final
        f.glClear(RG.GL_COLOR_BUFFER_BIT | RG.GL_DEPTH_BUFFER_BIT)
        f.glEnable(RG.GL_DEPTH_TEST)
        f.glEnable(RG.GL_BLEND)
        f.glBlendFuncSeparate(RG.GL_SRC_ALPHA, RG.GL_ONE_MINUS_SRC_ALPHA, 1, RG.GL_ONE_MINUS_SRC_ALPHA)   # el lienzo, opaco
        proj, view = cam.matrices(w / max(h, 1))
        vp = proj @ view
        photo, plate = self._photo(o), o.get("plate") if o["mode"] in ("shaded", "clay") else None
        if plate:                                     # tu foto tapa el entorno y el fondo infinito; ilumina el entorno de siempre
            todo = self._draw_plate(plate, todo)
        elif env.get("grad") and not o["bg"] and o["tone"] != "linear" and not (photo and env.get("show", True)) and o["mode"] in ("shaded", "clay"):
            self._draw_grad(env["grad"], w / max(h, 1))
        elif photo and env.get("show", True) and not (o["bg"] or env.get("bg") or cam.ortho) and o["mode"] in ("shaded", "clay"):
            self._draw_photo(photo, cam, w / max(h, 1), o)
        if o["grid"] and o["mode"] != "shape":
            self._draw_grid(cam, vp, h, o)
        mode = "matte" if o.get("matte") is not None else o["mode"] if o["mode"] in MODES else "shaded"
        if mode != "wire" and todo:
            self._draw_solid(cam, view, vp, mode, o, e, bg, todo, lights, slots)
            if o.get("catch"):
                f.glDepthMask(False)
                self._draw_catch(*o["catch"])
                f.glDepthMask(True)
        if o["edges"] and mode != "shape" or mode in ("wire", "hidden"):
            self._draw_edges(cam, view, vp, mode, o, bg, todo)
        if o["strokes"] and todo:
            self._draw_strokes(o["strokes"], vp, w, h, mode == "wire" or o["xray"])
        f.glDisable(RG.GL_BLEND)

    def _draw_strokes(self, s, vp, w: int, h: int, through: bool) -> None:
        if self.sprog is None:
            self.sprog = RG.program(ST.VERT, ST.FRAG)[0] or False
        if s is not self.strokes:
            if self.strokes:
                self.strokes.release()
            self.strokes = s
        if self.sprog:
            s.draw(self.f, self.sprog, vp, w, h, through)

    def _env_uniforms(self, p, photo) -> None:
        a = math.radians(self.sc["env"].get("rotation", 0.0)) if self.sc else 0.0
        p.setUniformValue("uEnvR", QVector2D(math.cos(a), math.sin(a)))
        p.setUniformValue1i("uPhoto", 1 if photo else 0)
        p.setUniformValue1i("uEnvT", ENV_UNIT)
        p.setUniformValue1i("uEnvA", ENV_UNIT + 1)
        if photo:
            photo.bind(self.f, p, ENV_UNIT)

    def _draw_grad(self, g: dict, aspect: float) -> None:
        if self.gprog is None:
            self.gprog = RG.program(EM.FULL_VERT, GRAD_FRAG)[0] or False
        if not self.gprog:
            return
        f, p = self.f, self.gprog
        p.bind()
        SL.set_grad(p, g, aspect)
        self._full()
        p.release()

    def plate(self, tid: str):
        """La foto `tid` en la tarjeta, más grande que una textura de las piezas; None si no se puede leer."""
        t = self.sc["textures"].get(tid) if self.sc else None
        if t is None:
            return None
        if tid not in self.plates:
            img = decode(t["data"], PL.SIDE)
            self.plates[tid] = (t, RG.texture(img, premultiplied=False) if img is not None else None)
        return self.plates[tid][1]

    def _draw_plate(self, plate: tuple, todo: list) -> list:
        """La foto en su encuadre: `plate` = (los datos de la toma, x, y, ancho, alto en px de la vista desde abajo). Devuelve lo que sigue viéndose."""
        data, x, y, w, h = plate
        back = {n["id"] for n in self.sc["nodes"] if n.get("role") == "backdrop"}
        t = self.plate(data["tex"])
        if self.phprog is None:
            self.phprog = RG.program(EM.FULL_VERT, PLATE_FRAG)[0] or False
        if t is not None and self.phprog:
            f, p, was = self.f, self.phprog, self._port
            f.glViewport(*map(round, (was[0] + x, was[1] + y, w, h)))
            p.bind()
            f.glActiveTexture(RG.GL_TEXTURE0)
            t.bind()
            p.setUniformValue1i("uTex", 0)
            p.setUniformValue("uMap", QVector4D(*PL.placement(data, (t.width(), t.height()), w / h)))
            self._full()
            p.release()
            f.glViewport(*was)
        return [k for k in todo if k[0] not in back]

    def _draw_catch(self, y: float, strength: float, c, r: float) -> None:
        """La sombra que cae en un suelo que no se ve, justo después de `_draw_solid`: con sus mismas luces y cámara."""
        f, p = self.f, self.prog
        p.bind()
        if self.quad is None:
            q = np.array([[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1]], float)
            self.quad = RG.upload(p, q, np.tile([0.0, 1, 0], (4, 1)), np.zeros((4, 2)), np.array([[0, 2, 1], [0, 3, 2]]))
            p.bind()
        m = np.diag([r * 60, 1.0, r * 60, 1.0])
        m[:3, 3] = c[0], y, c[2]
        self._matrices(m)
        p.setUniformValue1i("uMode", 3)
        p.setUniformValue1f("uCatch", float(strength))
        f.glActiveTexture(RG.GL_TEXTURE0 + SHADOW_UNIT)
        f.glBindTexture(RG.GL_TEXTURE_2D, self.shadow_fbo.texture() if self.shadow_fbo is not None else 0)
        self.quad["vao"].bind()
        f.glDrawArrays(RG.GL_TRIANGLES, 0, self.quad["n"])
        self.quad["vao"].release()
        f.glActiveTexture(RG.GL_TEXTURE0)
        p.release()

    def catch(self, y: float, c, r: float) -> None:
        """Lo mismo, a solas, para `render3d.still`: en el lienzo ya puesto y sin que las piezas tapen nada. Detrás de un `draw`."""
        f = self.f
        for cap in (RG.GL_DEPTH_TEST, RG.GL_BLEND, GL_SCISSOR_TEST, GL_CULL_FACE):
            f.glDisable(cap)
        f.glClearColor(0, 0, 0, 0)
        f.glClear(RG.GL_COLOR_BUFFER_BIT)
        if self.sample is not None:                   # sin nada delante no hay sombra
            self._draw_catch(y, 0.0, c, r)

    def _full(self) -> None:
        """Un dibujo que llena la vista, detrás de todo."""
        f = self.f
        if self.empty is None:
            self.empty = QOpenGLVertexArrayObject()
            self.empty.create()
        f.glDisable(RG.GL_DEPTH_TEST)
        f.glDisable(RG.GL_BLEND)
        self.empty.bind()
        f.glDrawArrays(RG.GL_TRIANGLES, 0, 3)
        self.empty.release()
        f.glEnable(RG.GL_DEPTH_TEST)
        f.glEnable(RG.GL_BLEND)

    def _draw_photo(self, photo, cam, aspect: float, o: dict) -> None:
        f, p, env = self.f, self.bprog, self.sc["env"]
        right, up, back = cam.axes()
        t = cam.half / cam.dist
        if hasattr(cam, "ray_back"):
            back = cam.ray_back(aspect)
        p_tone = SL.TONES.get(o["tone"], 0)
        p.bind()
        self._env_uniforms(p, photo)
        for k, v in (("uRight", right * t * aspect), ("uUp", up * t), ("uBack", back)):
            p.setUniformValue(k, QVector3D(*map(float, v)))
        p.setUniformValue1f("uK", float(env["strength"] * 2.0 ** max(-10.0, min(10.0, o["exposure"]))))
        p.setUniformValue1i("uTone", p_tone)
        p.setUniformValue1f("uBlur", float(env.get("blur", 0.0)))
        self._full()
        p.release()

    def _draw_solid(self, cam, view, vp, mode, o, e, bg, todo, lights, slots) -> None:
        f, p = self.f, self.prog
        p.bind()
        p.setUniformValue("uVP", RG.qmat(vp))
        eye = cam.eye()
        is_ortho = getattr(cam, "ortho", False)
        v = view[2, :3] if is_ortho else eye
        p.setUniformValue("uView", QVector4D(*map(float, v), 0.0 if is_ortho else 1.0))
        SL.set_env(p, e)
        photo = self._photo(o)
        self._env_uniforms(p, photo)
        p.setUniformValue1f("uAmb", float((1.0 if photo else e["amb"]) * self.sc["env"].get("strength", 1.0)))
        p.setUniformValue1f("uExp", float(2.0 ** max(-10.0, min(10.0, o["exposure"]))))
        flat = mode == "shape"
        p.setUniformValue1i("uMode", {"clay": 1, "hidden": 2, "shape": 2}.get(mode, 0))
        p.setUniformValue("uFlat", QVector3D(*_srgb3(SHAPE[1] if flat else bg)))
        p.setUniformValue("uInk", QVector3D(*(_srgb3(SHAPE[1]) if flat else self._ink(o, bg, mode))))
        p.setUniformValue1f("uFill", 0.0 if flat else 0.35)
        veil = XRAY if o["xray"] else 1.0
        p.setUniformValue1f("uXray", veil)
        p.setUniformValue("uSelC", QVector3D(*_srgb3(o["select"])))
        p.setUniformValue1i("uCount", len(lights))
        p.setUniformValue1f("uTexel", 1.0 / self.SHADOW)
        p.setUniformValue1f("uTiles", float(self.tiles))
        p.setUniformValue1i("uTone", SL.TONES.get(o["tone"], 0))
        s = self.sample
        slot = len(slots) - 1 if slots and slots[-1][0] == -1 else 0
        p.setUniformValue("uSky", QVector4D(*(map(float, s["sky"]) if s else (0.0, 1.0, 0.0)), float(slot) if s else -1.0))
        p.setUniformValue1f("uGround", float(s["ground"]) if s else -1.0)
        at = {}
        for k, (i, lvp, bias) in enumerate(slots):
            at[i] = k
            p.setUniformValue(f"uLVP[{k}]", RG.qmat(lvp))
            p.setUniformValue1f(f"uSBias[{k}]", bias)
        p.setUniformValue("uFloor", self._floor(lights, e, photo))
        gobos = [*SL.GOBOS, GO.IMAGE]
        rows = self._gobo_rows
        p.setUniformValue1f("uGoboN", float(max(len(rows), 1)))
        for i, li in enumerate(lights):
            own = li["gobo"] == GO.IMAGE and li.get("gobo_tex") in rows
            if own:
                p.setUniformValue(f"uLGoboP[{i}]", QVector4D(*GO.placement(li, rows.index(li["gobo_tex"]))))
            d = np.asarray(li["dir"], float)
            d = d / np.linalg.norm(d)
            kind = SC.LIGHT_TYPES.index(li["type"])
            rad = math.sqrt(li["size"][0] * li["size"][1] / math.pi) if li["type"] == "area" else 0.0
            g = gobos.index(li["gobo"]) if li["gobo"] in gobos and (own or li["gobo"] != GO.IMAGE) else 0
            p.setUniformValue1i(f"uLSlot[{i}]", at.get(i, -1))
            p.setUniformValue1i(f"uLGobo[{i}]", g if o["shadows"] and li["shadow"] else -g or -9)
            p.setUniformValue1f(f"uLGoboS[{i}]", float(li["gobo_strength"]))
            p.setUniformValue(f"uLPos[{i}]", QVector4D(*map(float, li["pos"]), float(kind)))
            p.setUniformValue(f"uLDir[{i}]", QVector3D(*map(float, d)))
            p.setUniformValue(f"uLCol[{i}]", _lin3(li["color"], SC.power(li)))
            if li["type"] == "area":
                x, y = look_at(-d, np.zeros(3), (0, 1, 0) if abs(d[1]) < 0.95 else (0, 0, 1))[:2, :3]
                p.setUniformValue(f"uLRX[{i}]", QVector3D(*map(float, x * 2 / li["size"][0])))
                p.setUniformValue(f"uLRY[{i}]", QVector3D(*map(float, y * 2 / li["size"][1])))
            p.setUniformValue(f"uLPar[{i}]", QVector4D(float(li["range"]), math.cos(math.radians(li["inner"])),
                                                       math.cos(math.radians(li["outer"])), rad))
        for k, unit in (("uTBase", 0), ("uTOrm", 1), ("uTNormal", 2), ("uTOcc", 3), ("uTEmis", 4), ("uShadow", SHADOW_UNIT), ("uNear", NEAR_UNIT), ("uTGobo", GOBO_UNIT)):
            p.setUniformValue1i(k, unit)
        f.glActiveTexture(RG.GL_TEXTURE0 + GOBO_UNIT)
        if self.gobo_tex is not None:
            self.gobo_tex.bind()
        else:
            f.glBindTexture(RG.GL_TEXTURE_2D, 0)
        f.glActiveTexture(RG.GL_TEXTURE0 + SHADOW_UNIT)
        f.glBindTexture(RG.GL_TEXTURE_2D, self.shadow_fbo.texture() if slots else 0)
        if o["edges"] or mode == "hidden":
            f.glEnable(GL_POLYGON_OFFSET_FILL)
            f.glPolygonOffset(1.0, 1.0)
        back = view[2, :3]
        plain = {n["id"] for n in self.sc["nodes"] if n.get("role") == "backdrop"}     # el fondo elegido no tiñe: taparía toda la escena

        see = (self.sc.get("see") or {}) if mode in ("shaded", "clay") else {}          # lo que cada objeto deja ver, sin tocar su material

        def clear(m, nid=""):
            return nid in see or mode in ("shaded", "clay") and o["xray"] or mode == "shaded" and (m["transmission"] > 0 or m["opacity"] < 1 or m["alpha"] == "blend")
        solid = [t for t in todo if not clear(t[3], t[0])]
        seen = sorted((t for t in todo if clear(t[3], t[0])), key=lambda t: float((t[1][:3, :3] @ t[2]["center"] + t[1][:3, 3]) @ back))
        ways = [(GL_FRONT, GL_BACK)] * len(seen)
        if see:                                       # una dentro de otra: el fondo de la de fuera, la de dentro y la cara de la de fuera
            ends = [self._reach(it, m, back) for _n, m, it, _mt in seen]
            turn = sorted([(lo, i, GL_FRONT) for i, (lo, _hi) in enumerate(ends)] + [(hi, i, GL_BACK) for i, (_lo, hi) in enumerate(ends)], key=lambda t: t[0])
            seen, ways = [seen[i] for _z, i, _s in turn], [(side,) for _z, _i, side in turn]
        off = [(SC.kept_off(self.sc, li, "light"), SC.kept_off(self.sc, li, "shine")) for li in lights]
        for i in range(len(lights)):
            p.setUniformValue(f"uLOn[{i}]", QVector2D(1.0, 1.0))
        some = [i for i, (a, b) in enumerate(off) if a or b]
        for part, glass in ((solid, False), (seen, True)):
            if glass and self.sc.get("full") and self.sc.get("away"):
                p.release()
                self._cap_depth(vp, solid)
                p.bind()
            f.glDepthMask(not glass)
            for k, (nid, m, it, mat) in enumerate(part):
                self._material(mat, mode)
                if see:
                    p.setUniformValue1f("uXray", veil * float(see.get(nid, 1.0)))
                if mode == "matte":                   # para `render3d.layers`: cada objeto, de su color plano; o lo lejos que está
                    go, near, far = o.get("depth") or ((0, 0, 0), 0, 0)
                    c = QVector3D(*map(float, o["matte"].get(nid, (0, 0, 0))))
                    p.setUniformValue1i("uMode", 4 if o.get("depth") else 2)
                    p.setUniformValue("uFlat", QVector3D(float(near), float(far), 0.0) if o.get("depth") else c)
                    p.setUniformValue("uInk", QVector3D(*map(float, go)) if o.get("depth") else c)
                p.setUniformValue1f("uSel", o.get("select_k", 1.0) if nid in self.selected and nid not in plain and o.get("tint", True) else 0.0)
                self._matrices(m)
                self._opened(nid, it, mat)
                self._wall(nid in plain)
                for i in some:
                    lit = nid not in off[i][0]
                    p.setUniformValue(f"uLOn[{i}]", QVector2D(float(lit), float(lit and nid not in off[i][1])))
                self._facets(it, m, mat)
                self._beside(nid, it, mat)
                it["vao"].bind()
                f.glFrontFace(GL_CCW if (np.linalg.det(m[:3, :3]) >= 0) != self.flip else GL_CW)
                if glass:                             # primero su cara de atrás y luego la de delante
                    f.glEnable(GL_CULL_FACE)
                    for side in ways[k]:
                        f.glCullFace(side)
                        f.glDrawArrays(RG.GL_TRIANGLES, 0, it["n"])
                    f.glDisable(GL_CULL_FACE)
                else:
                    f.glDrawArrays(RG.GL_TRIANGLES, 0, it["n"])
                it["vao"].release()
        if see:
            p.setUniformValue1f("uXray", veil)
        f.glFrontFace(GL_CCW)
        f.glDepthMask(True)
        f.glDisable(GL_POLYGON_OFFSET_FILL)
        if self._sel_items:                           # las caras elegidas, encima de su objeto
            mats = {nid: m for nid, m, _it, _mat in todo}
            p.setUniformValue1i("uMode", 2)
            p.setUniformValue1f("uSel", 1.0)
            p.setUniformValue1f("uFill", 1.0)
            p.setUniformValue("uInk", QVector3D(*_srgb3(o["select"])))
            for s in self._sel_items:
                if s["node"] in mats:
                    self._matrices(mats[s["node"]])
                    self._opened(s["node"], None, None)
                    s["gl"]["vao"].bind()
                    f.glDepthFunc(0x0203)             # GL_LEQUAL
                    f.glDrawArrays(RG.GL_TRIANGLES, 0, s["gl"]["n"])
                    f.glDepthFunc(0x0201)             # GL_LESS
                    s["gl"]["vao"].release()
        self._opened("", None, None)
        f.glActiveTexture(RG.GL_TEXTURE0)
        p.release()

    @staticmethod
    def _reach(it: dict, m: np.ndarray, back) -> tuple[float, float]:
        """Lo más lejos y lo más cerca que llega un objeto hacia quien mira."""
        if "ends" not in it:
            q = np.asarray(it["prim"]["pos"], float)
            it["ends"] = (q.min(axis=0), q.max(axis=0)) if len(q) else (np.zeros(3), np.zeros(3))
        lo, hi = it["ends"]
        c, h, d = (lo + hi) / 2, (hi - lo) / 2, m[:3, :3].T @ back
        mid, r = float(d @ c + m[:3, 3] @ back), float(np.abs(d) @ h)
        return mid - r, mid + r

    def _cap_depth(self, vp: np.ndarray, solid: list) -> None:
        """La cara del corte se pinta con lo que hay al fondo: aquí se le da la profundidad de su plano, y lo de detrás (una arista) ya no asoma por ella."""
        f, d, a = self.f, self.dprog, np.asarray(next(iter(self.sc["away"].values())), float)
        f.glClearStencil(0)
        f.glClear(0x0400)                                        # GL_STENCIL_BUFFER_BIT
        f.glEnable(0x0B90)                                       # GL_STENCIL_TEST
        f.glStencilFunc(0x0207, 1, 0xFF)                         # GL_ALWAYS
        f.glStencilOp(0x1E00, 0x1E00, 0x1E01)                    # GL_KEEP, GL_KEEP, GL_REPLACE
        f.glColorMask(False, False, False, False)
        f.glDepthMask(False)
        f.glDepthFunc(0x0203)                                    # GL_LEQUAL
        was = f.glIsEnabled(GL_POLYGON_OFFSET_FILL)
        f.glEnable(GL_POLYGON_OFFSET_FILL)                       # donde una pared se junta con un escalón empatan: gana la pared, que es la del corte
        f.glPolygonOffset(*((-1.0, -8.0) if was else (-2.0, -8.0)))
        d.bind()
        f.glEnable(GL_CULL_FACE)
        for nid, m, it, _mat in solid:                           # lo que se ve de espaldas es la cara del corte
            if self._away(nid) is None:
                continue
            prims = self.sc["meshes"][SC.node(self.sc, nid)["mesh"]]["prims"]
            full = self._solid.get(tuple(id(q) for q in prims if len(q["tri"])), (1, 1))
            turned = ((full[0] or full[1]) < 0) != (np.linalg.det(m[:3, :3]) < 0)
            f.glFrontFace(GL_CW if turned else GL_CCW)
            f.glCullFace(GL_FRONT)
            d.setUniformValue("uLVP", RG.qmat(vp @ m))
            d.setUniformValue("uAway", self._local(nid, m))
            it["vao"].bind()
            f.glDrawArrays(RG.GL_TRIANGLES, 0, it["n"])
            it["vao"].release()
        d.release()
        f.glDisable(GL_CULL_FACE)
        f.glFrontFace(GL_CCW)
        n = a[:3] / np.linalg.norm(a[:3])
        u = np.cross(n, (0.0, 1.0, 0.0) if abs(n[1]) < 0.9 else (1.0, 0.0, 0.0))
        u /= np.linalg.norm(u)
        lo, hi = SC.bbox(self.sc) or (np.zeros(3), np.ones(3))
        c, big = (np.asarray(lo) + hi) / 2, float(np.linalg.norm(np.asarray(hi) - lo)) + 1.0
        c = c - n * ((a[:3] @ c + a[3]) / np.linalg.norm(a[:3]))
        q = [c + u * (x * big) + np.cross(n, u) * (y * big) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, -1), (1, 1), (-1, 1))]
        quad = self._lines(np.array(q))
        f.glStencilFunc(0x0202, 1, 0xFF)                         # GL_EQUAL
        f.glStencilOp(0x1E00, 0x1E00, 0x1E00)
        f.glDepthMask(True)
        f.glDepthFunc(0x0207)
        f.glPolygonOffset(1.0, 1.0)
        self.lprog.bind()
        self.lprog.setUniformValue1f("uPull", 0.0)
        self.lprog.setUniformValue("uAway", QVector4D())
        self.lprog.setUniformValue("uMVP", RG.qmat(vp))
        quad["vao"].bind()
        f.glDrawArrays(RG.GL_TRIANGLES, 0, 6)
        quad["vao"].release()
        self.lprog.release()
        RG.destroy(quad)
        if not was:
            f.glDisable(GL_POLYGON_OFFSET_FILL)
        f.glDepthFunc(0x0201)
        f.glColorMask(True, True, True, True)
        f.glDisable(0x0B90)

    def _away(self, nid: str):
        return ((self.sc or {}).get("away") or {}).get(nid)

    def _local(self, nid: str, m: np.ndarray) -> QVector4D:
        """El plano del corte en los ejes de la pieza."""
        a = self._away(nid)
        return QVector4D() if a is None else QVector4D(*map(float, np.asarray(a) @ m))

    def _opened(self, nid: str, it: dict | None, mat: dict | None) -> None:
        """Lo que un corte le quita a la pieza, y si su interior es macizo."""
        p, a = self.prog, self._away(nid)
        p.setUniformValue("uAway", QVector4D() if a is None else QVector4D(*map(float, a)))
        full, c = 0, self.sc.get("cap") if a is not None else ""
        if a is not None and it is not None and not (it["gem"] is not None and mat["transmission"] > 0):
            prims = self.sc["meshes"][SC.node(self.sc, nid)["mesh"]]["prims"]
            k = tuple(id(q) for q in prims if len(q["tri"]))
            if k not in self._solid:
                self._solid[k] = (EX.solid(prims), EX.side(prims))
            full = self._solid[k][0] or (self._solid[k][1] if self.sc.get("full") else 0)      # las piezas de FORMS son macizas aunque a su malla le falte algo
        p.setUniformValue1f("uSolid", float(full))
        p.setUniformValue1f("uHatch", float((self.sc.get("hatch") or {}).get(nid, 0)) if full else 0.0)
        c = _lin3(c) if c else None
        p.setUniformValue("uCap", QVector4D(c.x(), c.y(), c.z(), 1.0) if c else QVector4D())

    def _wall(self, on: bool) -> None:
        """El degradado, pintado en el fondo infinito: el suelo conserva su sombra."""
        p, g = self.prog, self.sc["env"].get("grad") if on else None
        if not g:
            p.setUniformValue("uWallA", QVector4D())
            return
        lo, hi = SC.bbox(self.sc) or (np.zeros(3), np.ones(3))
        r, c = max(float(np.linalg.norm(hi - lo)) / 2, 1e-3), (lo + hi) / 2
        up = g["kind"] == "up"
        a, b = _lin3(g["a"]), _lin3(g["b"])
        p.setUniformValue("uWallA", QVector4D(a.x(), a.y(), a.z(), SL.GRAD_KINDS[g["kind"]]))
        p.setUniformValue("uWallB", QVector4D(b.x(), b.y(), b.z(), WALL[g["kind"]] * r))
        p.setUniformValue("uWallC", QVector3D(float(c[0]), float(lo[1] if up else c[1]), float(c[2] - (0 if up else 2.4 * r))))       # el centro, en la pared de detrás

    @staticmethod
    def _ink(o: dict, bg: str, mode: str) -> tuple[float, float, float]:
        """Color de las aristas; sobre un fondo oscuro y sin material debajo, tinta clara."""
        return (0.86, 0.87, 0.9) if mode in ("wire", "hidden") and QColor(bg).lightnessF() < 0.45 else _srgb3(o["edge_color"])

    def _floor(self, lights: list, e: dict, photo) -> QVector4D:
        """Lo que devuelve el suelo del fondo infinito, para los reflejos: su color por la luz que le llega."""
        nd = next((n for n in SC.visible_nodes(self.sc, self.hidden) if n.get("role") == "backdrop"), None) if self.sc else None
        me = self.sc["meshes"].get(nd["mesh"]) if nd else None
        if me is None:
            return QVector4D()
        mat = self.sc["materials"].get(me["prims"][0]["mat"]) or SC.MATERIAL
        lo, hi = SC.bbox(self.sc) or (np.zeros(3), np.ones(3))
        c, lux = (lo + hi) / 2, np.zeros(3)
        for li in lights:
            if nd["id"] in SC.kept_off(self.sc, li, "light"):
                continue
            d = np.asarray(li["dir"], float) if li["type"] == "sun" else c - li["pos"]
            m2 = 1.0 if li["type"] == "sun" else float(d @ d) * 1e-6 + (li["size"][0] * li["size"][1] / math.pi * 1e-6 if li["type"] == "area" else 0)
            k = _lin3(li["color"], SC.power(li) / max(m2, 1e-9) * max(0.0, -d[1] / max(np.linalg.norm(d), 1e-9)) / math.pi)
            lux += np.array([k.x(), k.y(), k.z()]) * (0.3 if li["gobo"] else 1.0)          # por la ventana o las hojas entra una parte
        if not photo:
            lux += np.asarray(e["top"]) * e["amb"] * self.sc["env"].get("strength", 1.0)
        self.prog.setUniformValue("uPool", QVector4D(float(c[0]), float(lo[1]), float(c[2]), 1.6 * max(float(np.linalg.norm(hi - lo)) / 2, 1e-3)))
        g = self.sc["env"].get("grad")
        a = _lin3(g["b"] if g else mat["color"])
        if g and g["kind"] == "center":
            a = (a + _lin3(g["a"])) / 2
        return QVector4D(*(float(v) for v in np.array([a.x(), a.y(), a.z()]) * lux), 1.0)

    def _facets(self, it: dict, m: np.ndarray, mat: dict) -> None:
        g = it["gem"] if mat["transmission"] > 0 else None
        self.prog.setUniformValue1i("uGemN", 0 if g is None else len(g))
        if g is None:
            return
        n = g[:, :3] @ np.linalg.inv(m[:3, :3])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        w = (n * (g[:, 3:] @ m[:3, :3].T + m[:3, 3])).sum(axis=1)
        for k, v in enumerate(np.column_stack([n, w]).tolist()):
            self.prog.setUniformValue(f"uGem[{k}]", QVector4D(*v))
        c = it["corners"] @ m[:3, :3].T
        self.prog.setUniformValue1f("uGemD", float(np.ptp(c, axis=0).max()))

    def _matrices(self, m: np.ndarray) -> None:
        nm = np.eye(4)
        a = m[:3, :3]
        nm[:3, :3] = np.linalg.inv(a).T if abs(np.linalg.det(a)) > 1e-15 else a
        s = np.maximum(np.linalg.norm(a, axis=0), 1e-9)
        self.prog.setUniformValue("uScl", QVector3D(*map(float, s)))
        self.prog.setUniformValue("uM", RG.qmat(m))
        self.prog.setUniformValue("uNM", RG.qmat(nm))

    def _material(self, m: dict, mode: str) -> None:
        p, f = self.prog, self.f
        c = _lin3(m["color"])
        p.setUniformValue("uBase", QVector4D(c.x(), c.y(), c.z(), float(m["opacity"])))
        p.setUniformValue("uEmis", _lin3(m["emissive"], m["emissive_strength"]))
        for k, u in (("metallic", "uMetal"), ("roughness", "uRough"), ("clearcoat", "uCoat"), ("clearcoat_roughness", "uCoatRough"),
                     ("ior", "uIor"), ("transmission", "uTrans"), ("normal_scale", "uNScale")):
            p.setUniformValue1f(u, float(m[k]))
        place = m.get("tex") or SC.TEX
        p.setUniformValue1i("uReal", 1 if place["map"] == "real" else 0)
        p.setUniformValue("uTexM", QVector4D(*map(float, SC.tex_matrix(place).reshape(-1))))
        p.setUniformValue("uTexO", QVector2D(*map(float, place["offset"])))
        det = m.get("detail")
        p.setUniformValue1i("uDetail", 1 if det else 0)
        if det:
            p.setUniformValue("uDetM", QVector4D(*map(float, SC.tex_matrix(det).reshape(-1))))
            p.setUniformValue("uDetO", QVector2D(*map(float, det["offset"])))
        c = _lin3(m["inside"]) if m.get("inside") else QVector3D()
        p.setUniformValue("uInside", QVector4D(c.x(), c.y(), c.z(), 1.0 if m.get("inside") else 0.0))
        p.setUniformValue1f("uCut", float(m["cutoff"]) if m["alpha"] == "mask" else -1.0)
        for k, name in (("base", "Base"), ("orm", "Orm"), ("normal", "Normal"), ("occlusion", "Occ"), ("emissive", "Emis")):
            t = self.textures.get(m["maps"].get(k), (None, None))[1] if mode == "shaded" else None
            p.setUniformValue1i("uH" + name, 0 if t is None else 1)
            f.glActiveTexture(RG.GL_TEXTURE0 + MAP_UNIT[k])
            if t is None:
                f.glBindTexture(RG.GL_TEXTURE_2D, 0)
            else:
                t.bind()

    def _draw_edges(self, cam, view, vp, mode, o, bg, todo) -> None:
        f, p, key = self.f, self.lprog, "wire" if mode == "wire" else "edge"
        p.bind()
        p.setUniformValue1f("uPull", 0.00002)
        p.setUniformValue1f("uFade", 0.0)
        ink, sel = self._ink(o, bg, mode), _srgb3(o["select"])
        for nid, m, it, _mat in todo:
            if it[key] is None:
                own = it["prim"].get("lines")                  # un sólido de FORMS trae sus aristas: su alambre no es la malla
                it[key] = self._lines((it["prim"]["drawn"] if "drawn" in it["prim"] else ED.feature_edges(it["prim"])) if key == "edge" else ED.all_edges(it["prim"]) if own is None else own)
            if not it[key]["n"]:
                continue
            p.setUniformValue("uMVP", RG.qmat(vp @ m))
            p.setUniformValue("uAway", self._local(nid, m))
            p.setUniformValue("uColor", QVector4D(*(sel if nid in self.selected else ink), (0.9 if key == "edge" else 0.6) * (0.25 + 0.75 * (self.sc.get("see") or {}).get(nid, 1.0))))
            it[key]["vao"].bind()
            f.glDrawArrays(GL_LINES, 0, it[key]["n"])
            it[key]["vao"].release()
        p.setUniformValue("uAway", QVector4D())
        rim = (self.sc or {}).get("rim")                                   # el contorno del corte, en los ejes de la escena
        if rim is not None and len(rim):
            if self._rim[0] is not rim:
                if self._rim[1]:
                    RG.destroy(self._rim[1])
                self._rim = (rim, self._lines(rim))
                p.bind()
            p.setUniformValue("uMVP", RG.qmat(vp))
            p.setUniformValue("uColor", QVector4D(*ink, 1.0))
            self._rim[1]["vao"].bind()
            f.glDrawArrays(GL_LINES, 0, self._rim[1]["n"])
            self._rim[1]["vao"].release()
        p.release()
        if key == "wire":
            self._draw_turning(view, vp, cam.ortho, ink, sel, [x for x in todo if x[2]["prim"].get("lines") is not None])

    def _draw_turning(self, view, vp, ortho: bool, ink, sel, todo) -> None:
        """El contorno de las caras curvas, que no es una arista: sin él, una esfera en alambre no se vería."""
        if self.tprog is None:
            self.tprog = RG.program(TURN_VERT, LINE_FRAG)[0] or False
        if not todo or not self.tprog:
            return
        p, eye = self.tprog, np.linalg.inv(view)[:, 2 if ortho else 3]
        p.bind()
        p.setUniformValue1f("uFade", 0.0)
        for nid, m, it, _mat in todo:
            if it["turn"] is None:
                t = ED.turning(it["prim"])
                both = np.stack([np.c_[t[:, k], t[:, :2].mean(1), t[:, 2], t[:, 3]] for k in (0, 1)], 1)
                it["turn"] = self._lines(both.reshape(-1, 12), p, (3, 3, 3, 3))
            if it["turn"]["n"]:
                p.setUniformValue("uMVP", RG.qmat(vp @ m))
                p.setUniformValue("uAway", self._local(nid, m))
                p.setUniformValue("uEye", QVector4D(*map(float, np.linalg.inv(m) @ eye)))
                p.setUniformValue("uColor", QVector4D(*(sel if nid in self.selected else ink), 0.6))
                it["turn"]["vao"].bind()
                self.f.glDrawArrays(GL_LINES, 0, it["turn"]["n"])
                it["turn"]["vao"].release()
        p.release()

    def _draw_grid(self, cam, vp, h, o) -> None:
        """Cuadrícula del plano de la vista (el suelo en 3D): cada línea, `grid_step` mm; cada diez, más marcada."""
        f, p = self.f, self.lprog
        if self.grid is None:
            n = 100

            def lines(ks):
                return [seg for k in ks for seg in ([(k, 0, -n), (k, 0, n)], [(-n, 0, k), (n, 0, k)])]
            ks = [k for k in range(-n, n + 1) if k]
            self.grid = {"lines": self._lines(np.array(lines([k for k in ks if k % 10]))),
                         "bold": self._lines(np.array(lines([k for k in ks if k % 10 == 0]))),
                         "axis": self._lines(np.array([[(-n, 0, 0), (n, 0, 0)], [(0, 0, -n), (0, 0, n)]]))}
        step = grid_step(cam.half * 2 / max(h, 1))
        m = np.diag([step, step, step, 1.0])
        view = getattr(cam, "view", "persp")
        names = "xz"
        if getattr(cam, "ortho", False) and view in ("front", "back"):
            m, names = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1.0]]) @ m, "xy"
        elif getattr(cam, "ortho", False) and view in ("left", "right"):
            m, names = np.array([[0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]]) @ m, "yz"
        # la cuadrícula acompaña a la cámara de diez en diez pasos: nunca se acaba y no baila
        axes = {"xz": (0, 2), "xy": (0, 1), "yz": (1, 2)}[names]
        off = np.zeros(3)
        for k in axes:
            off[k] = round(cam.target[k] / (step * 10)) * step * 10
        shift = np.eye(4)
        shift[:3, 3] = off
        f.glDepthMask(False)
        p.bind()
        p.setUniformValue1f("uPull", 0.0)
        p.setUniformValue1f("uFade", 0.0 if getattr(cam, "ortho", False) else 1.0)
        ink = _srgb3(o["grid_color"])
        for part, alpha, mat in (("lines", 0.16, shift @ m), ("bold", 0.34, shift @ m)):
            p.setUniformValue("uMVP", RG.qmat(vp @ mat))
            p.setUniformValue("uColor", QVector4D(*ink, alpha))
            self.grid[part]["vao"].bind()
            f.glDrawArrays(GL_LINES, 0, self.grid[part]["n"])
            self.grid[part]["vao"].release()
        self.grid["axis"]["vao"].bind()               # ejes: X rojo, Y verde, Z azul
        colors = {"x": (0.86, 0.30, 0.32), "y": (0.36, 0.72, 0.36), "z": (0.32, 0.52, 0.92)}
        if o["z_up"]:
            colors["y"], colors["z"] = colors["z"], colors["y"]
        for k, axis in enumerate(names):
            j = "xyz".index(axis)
            s = np.eye(4)
            s[j, 3] = off[j]
            p.setUniformValue("uMVP", RG.qmat(vp @ s @ m))
            p.setUniformValue("uColor", QVector4D(*colors[axis], 0.85))
            f.glDrawArrays(GL_LINES, k * 2, 2)
        self.grid["axis"]["vao"].release()
        p.release()
        f.glDepthMask(True)


class SceneOffscreen:
    """El mismo pintor sin ventana (miniaturas, imágenes y pruebas). `ok` es False sin OpenGL 3.3."""

    def __init__(self, surface=None):
        self.gl = RG.Offscreen(surface)
        self.r = SceneRenderer()
        self.ok, self.err = self.gl.ok, self.gl.err
        if self.ok:
            self.ok = self.gl.make_current() and self.r.init(self.gl.ctx)
            self.err = self.r.err or self.err
            self.gl.done()

    def render(self, sc: dict, cam=None, size: QSize = QSize(960, 640), layout=None, opts: dict | None = None,
               selected=(), faces=(), hidden=(), pane_opts: dict | None = None, samples: int = 4) -> QImage:
        """Una vista (`cam`; sin ella, tres cuartos encuadrada) o el reparto de `layout` (`views.ViewLayout`)."""
        w, h = size.width(), size.height()
        self.gl.make_current()
        try:
            self.r.opts = {**OPTS, **(opts or {})}
            self.r.hidden = set(hidden)
            self.r.set_scene(sc)
            self.r.select(selected, faces)
            if layout is not None:
                panes = [(layout.cams[i], r, (pane_opts or {}).get(i)) for i, r in layout.rects(w, h).items()]
            else:
                if cam is None:
                    cam = ViewCamera()
                    cam.fit(SC.bbox(sc) or (np.full(3, -100.0), np.full(3, 100.0)), w / max(h, 1))
                panes = [(cam, (0, 0, w, h), None)]
            return RG.render_to_image(lambda fbo: self.r.draw(panes, w, h, fbo), w, h, samples)
        finally:
            self.gl.done()

    def close(self) -> None:
        if self.ok:
            self.gl.make_current()
            self.r.release()
            self.gl.done()

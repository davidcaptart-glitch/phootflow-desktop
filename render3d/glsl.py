"""Trozos de sombreador que comparten los pintores de `render3d` (GLSL 3.30) y cómo se les pasa el entorno.

El entorno es un estudio procedural, sin HDR: degradado cielo/horizonte/suelo y hasta tres softboxes analíticas
(`ENVIRONMENTS`: dirección, tamaño angular en coseno, intensidad). `rough` lo difumina para los reflejos mates.
"""
from __future__ import annotations

from PySide6.QtGui import QVector3D, QVector4D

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
    # para metal pulido: claro por arriba, por abajo y a los lados, con una franja más oscura en medio que le da forma
    "tent": {"name": "Caja de luz", "top": (0.62, 0.62, 0.62), "horizon": (0.30, 0.30, 0.31), "ground": (0.56, 0.55, 0.54),
             "bg": "#D9D8D5", "floor": "#CFCDC9",
             "boxes": [((0.0, 1.0, 0.0), 0.92, 1.2), ((0.8, -0.5, 0.45), 0.93, 1.1), ((-0.7, -0.6, 0.5), 0.95, 1.3)],
             "key": (0.3, 0.85, 0.4), "key_i": 1.0, "amb": 0.85},
}

# Ruido y sombras proyectadas (gobos: ventana, persiana, hojas…). Los usan FASHION y el pintor de escenas: una letra
# distinta aquí cambia el aspecto de las prendas.
GOBOS = {"": "Ninguna", "window": "Ventana", "blinds": "Persiana", "leaves": "Hojas", "palm": "Palmera", "branches": "Ramas",
         "spot": "Foco"}                 # en el orden de `uGobo`
NOISE = """float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
"""
FBM = """float fbm(vec2 p) { return 0.5 * vnoise(p) + 0.27 * vnoise(p * 2.03) + 0.14 * vnoise(p * 4.1) + 0.09 * vnoise(p * 8.3); }
"""
GOBO = """float segD(vec2 p, vec2 a, vec2 b) {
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
"""

ENV_UNIFORMS = """
uniform vec3 uEnvTop, uEnvHor, uEnvGround;
uniform vec4 uBox0, uBox1, uBox2;    // xyz dirección, w = coseno del tamaño (0 = apagada)
uniform vec3 uBoxI;
"""

COMMON = """
vec3 toLin(vec3 c) { return pow(c, vec3(2.2)); }
float unpackD(vec4 c) { return dot(c, vec4(1.0, 1.0 / 255.0, 1.0 / 65025.0, 1.0 / 16581375.0)); }
vec3 tone(vec3 c) {
    c *= 1.15;
    c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
    return pow(c, vec3(1.0 / 2.2));
}
"""

# Cómo se pasa la luz a la pantalla: 0 = la curva de película de siempre (`tone`); 1 = colores fieles, el «PBR Neutral» de
# Khronos para producto: hasta el 80 % el color del material sale tal cual y solo se comprimen las luces altas
# (sin restar el 4 % del reflejo, como hace el suyo: aquí el entorno no es blanco y los colores oscuros se apagaban); 2 = sin
# curva, para acumular muestras.
TONES = {"filmic": 0, "neutral": 1, "linear": 2}
VIEW = """
uniform int uTone;
vec3 toSrgb(vec3 c) { return mix(12.92 * c, 1.055 * pow(max(c, vec3(1e-6)), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
vec3 fromSrgb(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 neutral(vec3 c) {
    float p = max(c.r, max(c.g, c.b)), s = 0.8;
    if (p < s) return c;
    float d = 1.0 - s, n = 1.0 - d * d / (p + d - s), g = 1.0 - 1.0 / (0.15 * (p - n) + 1.0);
    return mix(c * n / p, vec3(n), g);
}
vec3 shown(vec3 c) { return uTone == 2 ? min(c, vec3(64.0)) : uTone == 1 ? clamp(toSrgb(neutral(c)), 0.0, 1.0) : tone(c); }
"""

# Fondo degradado (`scene.gradient`), en los colores que se ven: `at` va de −1 a 1 por el encuadre entero.
GRAD = """
uniform vec4 uGA, uGB;           // arriba o en el centro, y abajo o en los bordes; uGA.w = 0 no hay, 1 de arriba abajo, 2 desde el centro
uniform vec4 uGF;                // qué trozo del encuadre es esto: centro y parte
uniform float uGR;               // ancho entre alto del encuadre
vec3 gradient(vec2 at) {
    vec2 q = uGF.xy + at * uGF.zw;
    if (uGA.w < 1.5) return mix(uGB.rgb, uGA.rgb, clamp(q.y * 0.5 + 0.5, 0.0, 1.0));
    return mix(uGA.rgb, uGB.rgb, smoothstep(0.0, 1.0, length(q * vec2(uGR, 1.0)) / length(vec2(uGR, 1.0))));
}
float grain(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))) - 0.5; }
"""
GRAD_KINDS = {"up": 1.0, "center": 2.0}

ENV = """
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
"""


def set_grad(p, g: dict | None, aspect: float = 1.0, crop=(0.0, 0.0, 1.0, 1.0)) -> None:
    from PySide6.QtGui import QColor, QVector4D
    for k, u in (("a", "uGA"), ("b", "uGB")):
        c = QColor(g[k] if g else "#000000")
        p.setUniformValue(u, QVector4D(c.redF(), c.greenF(), c.blueF(), GRAD_KINDS[g["kind"]] if g and k == "a" else 0.0))
    p.setUniformValue("uGF", QVector4D(*map(float, crop)))
    p.setUniformValue1f("uGR", float(aspect))


def set_env(p, e: dict) -> None:
    """Uniformes de `ENV_UNIFORMS` (con el programa `p` ya activo)."""
    p.setUniformValue("uEnvTop", QVector3D(*e["top"]))
    p.setUniformValue("uEnvHor", QVector3D(*e["horizon"]))
    p.setUniformValue("uEnvGround", QVector3D(*e["ground"]))
    boxes = list(e["boxes"]) + [((0, 1, 0), 0.0, 0.0)] * 3
    for k in range(3):
        d, cs, _i = boxes[k]
        p.setUniformValue(f"uBox{k}", QVector4D(float(d[0]), float(d[1]), float(d[2]), float(cs)))
    p.setUniformValue("uBoxI", QVector3D(*[float(b[2]) for b in boxes[:3]]))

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
}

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

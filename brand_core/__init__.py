"""PHOOTFLOW · marca única (sin Qt).

La única fuente de verdad de una marca para todo PhootFlow (docs/brand_studio_arquitectura.md §3). Graphics, Flow,
Vector y los workspaces **leen** las marcas de aquí; BRAND STUDIO las edita y gestiona.

- `model`   archivo `.pfbrand`: identidad, voz, logos por variante, colores, tipografía, reglas, revisión.
- `color`   conversiones (HEX, RGB, HSL, Lab), tintes, contraste WCAG, CMYK con perfil ICC o aproximado.
- `store`   `%APPDATA%\\PhootFlow\\marcas\\proyectos\\<id>\\proyecto.pfbrand` con versiones y papelera.
- `apply`   aplicar una marca a un documento de Flow o a un diseño de Graphics (una sola implementación).
- `migrate` el kit de Graphics y las marcas de la biblioteca de Flow pasan aquí una vez, sin borrar nada.
- `kit`     el «kit de marca» de Graphics como vista de la marca activa.
"""

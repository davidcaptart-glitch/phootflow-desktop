"""FORMS — sólidos exactos (prueba de concepto del §9.1 de `docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md`; sin Qt ni entorno).

- `engine`: el motor de sólidos (OCCT) en un **proceso aparte** (D-184): si se cae, se cuelga o se mata, PhootFlow
  sigue y el documento, que nunca sale de aquí, no se toca.
- `kinds`: las tres extensiones; `package`: el archivo que se guarda en una carpeta; `out`: para otros programas;
  `doc`: el documento (varias piezas; hoy se enseña una); `store`: guardarlo, versiones y daños.
- `occt_worker`: ese proceso. Es lo único que importa OCCT.

El motor no viene con PhootFlow ni está en `requirements.txt`: se busca en `PHOOTFLOW_OCCT` y en
`%APPDATA%\\PhootFlow\\motores\\occt` (`engine.find`), donde lo pone `installer` si el usuario lo pide. Sin él, FORMS lo dice y las
pruebas que lo necesitan se saltan.
"""

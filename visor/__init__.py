"""PhootFlow Visor (D-280, D-284): una ventana aparte que enseña un archivo con doble clic. Solo mira.

No importa `app.py` ni arranca el programa. Gratis, sin cuenta, sin licencia y sin marca: la licencia solo entra en
«Abrir en…», ya dentro de PhootFlow.

- `files` (sin Qt): qué se abre, qué es de verdad cada archivo, los de su carpeta y los topes.
- `read` (sin ventana): leer cada formato con los motores que ya hay. Corre en otro proceso, `worker`.
- `client`: ese proceso visto desde la ventana; se cancela matándolo, así que un archivo que cuelga o tumba a LibRaw
  no se lleva la ventana.
- `loader` (Qt): lo rápido primero y lo completo después, sin esperar nunca en la ventana.
- `window`, `canvas`, `space`: la ventana, la imagen y el 3D. `opening`: «Abrir en…» y «Ver en su carpeta».
- `bridge`: lo que PhootFlow pone de su parte para recibir el archivo. `assoc`: «Abrir con» de Windows.

Nunca escribe en el archivo ni en su carpeta. Lo suyo (tamaño de la ventana, si ya preguntó) va en
`%APPDATA%\\PhootFlow\\visor.ini`. Se arranca con `phootflow_visor.py <archivo>`; en el .exe, `PhootFlow.exe --visor <archivo>`.
"""

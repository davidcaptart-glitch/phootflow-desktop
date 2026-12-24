# «Grabar y relieve»: qué caras admite FORMS (D-392)

Medido el 24/12/2026 con el motor de sólidos de PhootFlow (OCCT) y `python tools/medir_relieve_forms.py`: un dibujo de 34 × 10 mm con una O (con hueco), una E y una S,
a 1 mm de hondo y a 1 mm de alto. «Sí» = sale un sólido válido, de una sola pieza y con el volumen que toca. Tiempos sin contar la malla de pantalla.

| Cara | Envolver | Recto, como un sello | Tiempo |
|---|---|---|---|
| Plana | Sí | es lo mismo | 0,2 s |
| Cilindro por fuera (Ø 80) | Sí | Sí | 0,3–0,5 s |
| Cilindro por fuera (Ø 24) | Sí | No con ese ancho: la cara se vuelve de canto | 0,3 s |
| Cilindro por dentro (Ø 64: un tubo, un aro) | Sí | Sí | 0,3–0,4 s |
| Cono (40 → 25 y 10 → 40) | Sí | Sí | 0,3–0,5 s |
| Pared de una curva libre extruida | No se ofrece | Sí | 0,7 s |
| Esfera (Ø 80 y Ø 40) | No se puede sin estirar | Sí | 0,4–0,7 s |
| Rosco | No se puede sin estirar | Sí | 1 s |
| Jarrón (una curva que gira) | No se puede sin estirar | Sí | 1 s |
| Redondeo de una arista | Sí, si cabe en el redondeo | Si no llega a ponerse de canto | 0,3 s |

- **Envolver** conserva las medidas del dibujo alrededor de la pieza. Solo es posible en lo que se desenrolla sin estirarlo: plano, cilindro y cono.
- **Recto** estira el dibujo donde la cara se inclina: en la esfera de Ø 40, el dibujo de 34 mm ocupa un 25 % más de lo que mide. A menos de 10° de quedar de canto se para y lo dice.
- **Salirse de la cara** no vale: en el redondeo de 12 mm, el mismo dibujo (que no cabe) dio un sólido malo al hundirlo. Hay que comprobar que cabe antes de hacerlo.
- La pared de una curva libre también se podría desenrollar; queda para más adelante.
- El volumen de «envolver» en un cilindro cambia justo lo que debe: h / 2R (1,25 % en Ø 80 y 4,2 % en Ø 24).

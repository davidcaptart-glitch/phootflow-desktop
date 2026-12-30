# Engineering: en qué se basa el cálculo de resistencia

Hoja escrita por `python -m engineering.validation`; no se edita a mano. Los topes de error se fijaron el 30/12/2026, antes de escribir el motor.

**Estado:** todavía no hay motor ni resultados. Esta hoja solo dice con qué se va a comprobar.

Pasar estos casos quiere decir que las cuentas están bien hechas en piezas sencillas de respuesta conocida. **No quiere decir** que el resultado de otra pieza sea correcto: depende de cómo se sujete, cuánto cargue y el material que se ponga. No es una certificación, ni NAFEMS ha revisado PhootFlow.

## Casos con respuesta conocida

Acero de los casos: rigidez 210000 MPa, Poisson 0,3.

| Caso | Qué se mira | Tiene que dar | Nos da | Error | Tope | ¿Pasa? | Fuente |
|---|---|---|---|---|---|---|---|
| **Prueba del parche.** Un cubo de 10 mm con la malla desordenada, estirado por igual: todo él tiene que dar lo mismo | tensión en cualquier punto | 10 MPa | sin calcular | — | 0,0001 % | — | [MacNeal y Harder, 1985](https://help.altair.com/hwsolvers/os/topics/solvers/os/elements_macneal_harder_solid_patch_test_verification_r.htm) |
| **Barra a tracción.** Barra de 10 × 10 × 100 mm, 1000 N, libre para estrecharse | tensión en el centro | 10 MPa | sin calcular | — | 0,5 % | — | Fórmula de libro (teoría de vigas) |
| **Barra a tracción.** La misma | lo que se alarga | 0,004762 mm | sin calcular | — | 0,5 % | — | Fórmula de libro (teoría de vigas) |
| **Viga en voladizo.** Viga de 10 × 20 × 200 mm, sujeta por un extremo, 100 N en el otro | tensión arriba, a mitad del largo | 15 MPa | sin calcular | — | 2 % | — | Fórmula de libro (teoría de vigas) |
| **Viga en voladizo.** La misma | lo que baja la punta | 0,192 mm | sin calcular | — | 2 % | — | Fórmula de libro (teoría de vigas) |
| **Placa con agujero.** Agujero de Ø 10 mm; en el borde de la placa se pone la tensión exacta de una placa sin fin estirada a 10 MPa | tensión en el borde del agujero | 30 MPa | sin calcular | — | 3 % | — | [Roylance, MIT](https://ocw.mit.edu/courses/3-91-mechanical-behavior-of-plastics-spring-2007/b593eef6e37f19f0ea3a7bcc7063f5f8_16_airy.pdf) |
| **Tubo con presión.** Radios de 50 y 100 mm, 10 MPa dentro, sin poder alargarse | tensión circular por dentro | 16,67 MPa | sin calcular | — | 2 % | — | [Fórmula de Lamé; el planteamiento, en Roylance, MIT](https://ocw.mit.edu/courses/3-91-mechanical-behavior-of-plastics-spring-2007/b593eef6e37f19f0ea3a7bcc7063f5f8_16_airy.pdf) |
| **Tubo con presión.** El mismo | lo que se abre por dentro | 0,00454 mm | sin calcular | — | 1 % | — | [Fórmula de Lamé; el planteamiento, en Roylance, MIT](https://ocw.mit.edu/courses/3-91-mechanical-behavior-of-plastics-spring-2007/b593eef6e37f19f0ea3a7bcc7063f5f8_16_airy.pdf) |
| **Esfera hueca con presión.** Radios de 50 y 100 mm, 10 MPa dentro | tensión circular por dentro | 7,143 MPa | sin calcular | — | 3 % | — | [Fórmula de Lamé; el problema, en TU Darmstadt](https://tuprints.ulb.tu-darmstadt.de/16989/7/10.1177_1081286517713243.pdf) |
| **NAFEMS LE10, placa gruesa.** Un cuarto de placa elíptica de 600 mm de grueso (semiejes 3250 × 2750 por fuera y 2000 × 1000 por dentro), 1 MPa encima | tensión a lo largo de y en el punto D | -5,38 MPa | sin calcular | — | 5 % | — | [NAFEMS LE10, publicado en la guía de Abaqus](https://ceae-server.colorado.edu/v2016/books/bmk/ch04s02anf10.html); [su geometría, en Fino](https://www.seamplex.com/fino/cases/012-nafems-le10) |

**Más adelante, con la temperatura** (este cálculo aún no la tiene en cuenta): barra sujeta por los dos lados y calentada, -126 MPa, tope 0,5 %.

En LE10, la guía de Abaqus publica errores del 1 al 9,5 % con sus elementos de cuatro caras según la malla: el 5 % es un tope exigente, no holgado.

Las fórmulas del agujero, el tubo y la esfera se comprueban además con las ecuaciones del equilibrio en `tests/test_engineering_trust.py`.

## Casos en los que tiene que avisar

Aquí acertar es no dar por buena la cifra.

| Caso | Qué tiene que pasar | ¿Avisa? | Fuente |
|---|---|---|---|
| Ángulo con la esquina de dentro viva | La tensión de la esquina crece cada vez que se afina la malla: tiene que avisar y no dar esa cifra por buena | sin calcular | [COMSOL, singularidades](https://www.comsol.com/blogs/how-identify-resolve-singularities-model-meshing) |
| Viga sujeta por una cara entera | En las esquinas de la sujeción la tensión tampoco se asienta: tiene que avisar | sin calcular | [COMSOL, singularidades](https://www.comsol.com/blogs/how-identify-resolve-singularities-model-meshing) |
| Fuerza en un solo punto | Lo mismo, donde se aprieta | sin calcular | [COMSOL, singularidades](https://www.comsol.com/blogs/how-identify-resolve-singularities-model-meshing) |
| Pieza sin sujetar | No hay respuesta posible: tiene que decir qué falta y no calcular | sin calcular | — |

## Lo que se comprueba en cada cálculo

- Las sujeciones aguantan justo lo que se carga (diferencia de menos del 0,1 %).
- Se calcula con tres mallas, cada una más fina. Si la tensión máxima cambia más del 5 % en la última, no se da por buena; siempre se dice cuánto cambia.
- Si al afinar no se asienta (una esquina viva, el borde de una sujeción, una fuerza en un punto), se avisa de que esa cifra no significa nada ahí.
- Si la pieza se dobla más del 1 % de su tamaño o pasa de lo que aguanta el material sin deformarse para siempre, se dice que este cálculo ya no vale.
- Si falta la rigidez o el límite del material, se piden: no se inventan.

## Lo que se supone siempre

- El material se estira en proporción a la fuerza, igual en todas las direcciones, y vuelve a su sitio.
- La pieza se deforma poco.
- La carga está quieta: se pone despacio y no cambia.
- La pieza es de una sola pieza, sin huecos ni defectos por dentro. Una impresa en 3D no es así.

## Lo que no se comprueba

- Cansancio: cargas que se repiten muchas veces.
- Pandeo: piezas finas que se doblan de golpe al apretarlas.
- Golpes y vibraciones.
- Calor, y materiales que ceden con el tiempo.
- Uniones: tornillos, soldaduras, pegamento y el contacto entre piezas.

Orientativo: no sustituye la revisión de un técnico competente ni un ensayo.

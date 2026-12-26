# Revelado más rápido: la limpieza previa (D-452) y la gráfica (D-453)

Medido el 26/12/2026 en el PC de David (12 hilos, Radeon RX 6800) **con el PC muy cargado**: valen las comparaciones, no los segundos sueltos.
Fotos reales leídas solo para sacar números, y las mismas con ruido añadido en memoria para simular ISO altos.

## 1. La limpieza previa de LibRaw (FBDD)

Costaba ≈ 15–20 s por foto de 26 MP, delante de la limpieza de ruido de PhootFlow. Ahora solo se hace si la foto trae mucho ruido.

**Manda el ruido de la foto, no el ISO:** una toma muy oscura a ISO 3200 trae más ruido que una bien expuesta simulada a 12 800. Por eso
`engine.raw_noise` lo mide en el propio RAW (0,2 s), en niveles de 8 bits y ya con su exposición, y FBDD entra por encima de
`RAW_CLEAN_FROM` = 4. Si no se puede medir, se limpia como antes.

Diferencias sobre el revelado final, en niveles de 0 a 255 (ruido = lo que queda en zonas lisas; color = ΔE medio en bloques de 24 px):

| Foto | Ruido del RAW | Revelado | Dif. media | Ruido con → sin | Bordes con → sin | Color ΔE |
|---|---|---|---|---|---|---|
| ISO 640 | 1,3 | Events | 0,56 | 0,58 → 0,68 | 1,97 → 1,99 | 0,14 |
| ISO 640 | 1,3 | Como la cámara | 0,90 | 0,36 → 0,54 | 3,52 → 3,56 | 0,33 |
| ISO 1000 | 2,2 | Events | 1,23 | 1,12 → 1,31 | 3,36 → 3,38 | 0,45 |
| ISO 1000 | 2,2 | Como la cámara | 1,02 | 0,57 → 0,77 | 3,80 → 3,85 | 0,50 |
| ISO 1000 | 2,2 | Studio | 1,78 | 1,75 → 2,02 | 3,62 → 3,65 | 0,42 |
| ISO 2000 | 3,7 | Events | 2,38 | 2,26 → 2,84 | 2,70 → 3,00 | 0,46 |
| ISO 4000 simulado | 3,9 | Como la cámara | 1,98 | 0,87 → 1,14 | 3,88 → 3,99 | 1,39 |
| **Desde aquí se sigue limpiando** | **4** | | | | | |
| ISO 6400 simulado | 4,9 | Studio | 3,90 | 3,38 → 3,76 | 4,35 → 4,43 | 1,48 |
| ISO 3200, muy oscura | 11,7 | Studio | 8,54 | 6,64 → 7,15 | 6,23 → 6,51 | 3,10 |

- Por debajo del límite quedan, como mucho, 0,6 niveles más de grano fino, sin manchas de color y con los bordes igual o algo más vivos.
- Contra la misma foto sin el ruido añadido, Events y «Como la cámara» quedan igual de cerca o más cerca **sin** FBDD.
- Por encima se nota en Studio, que no limpia por su cuenta: en la más oscura las manchas de color pasan de 1,9 a 4,1. Por eso ahí se queda.
- Es una comparación con números: nadie ha mirado las fotos.
- La vista previa (media resolución) nunca llevó FBDD, así que ahora se parece más a lo exportado. Studio, Graphics y Events pasan por el
  mismo `_develop_raw`.
- Lo ya exportado no se rehace: `export_state` compara lo decidido, no el código.

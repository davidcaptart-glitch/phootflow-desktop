# JOYERÍA: repaso de cierre

Recorrido con la ventana real y el motor de verdad, una vez por cada tipo: **anillo, colgante, pendientes y pulsera**.
Elegir, taller, sólido, peso, las seis páginas, el archivo para imprimir y las dos fichas, cerrar y volver a abrir con el
mismo peso. Cada uno, con la primera de sus formas. Las fotos, el grabado (en FORMS y vuelta), el relieve de SCULPT y
verla puesta se han repasado con sus propias pruebas. Después, a romperlo.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Con el disco lleno, abrir otra joya, hacer una nueva, duplicar o cerrar perdía los cambios** | Disco lleno, cambiar el metal y abrir otra | Pregunta antes, lo intenta solo cada 20 s, y al cerrar deja hacer sitio y probar otra vez |
| **Una joya dañada desaparecía de «Los míos»** | Cortar o dejar a ceros su archivo | Sigue en la lista, lo dice, y al abrirla ofrece la última versión buena. El dañado se aparta, no se borra |
| Llevarla a otro módulo sin poder guardar llevaba lo de antes | Disco lleno y llevarla | No se lleva, y se dice |
| Volver a una versión borraba de la lista lo ya entregado | Entregar y volver a una versión anterior | Lo entregado sigue apuntado, con su huella |
| Si fallaba el segundo de «Guardar los tres juntos», decía que no se había guardado nada | Disco que se llena a mitad | Apunta los que ya están y dice cuál falta |
| Una ficha en PDF podía salir cortada con el disco lleno | Lo mismo | Se comprueba que está entera antes de darla por buena |
| Una foto a medias podía acabar en la ficha | Lo mismo | O entera, o ninguna |
| El taller perdido no se avisaba al abrir | Quitar su archivo, o abrir la joya en otro equipo | Se dice, y que elijas otro |
| Mensajes en inglés, o ningún aviso, al fallar una versión, la papelera, un taller nuevo o RENDER | Disco lleno | En palabras |
| Los cierres de golpe al azar | Ver `docs/forms_cierre.md` | El mismo arreglo vale aquí |

## Lo que se ha comprobado y estaba bien

- Un archivo que no es una joya (vacío, a ceros, cortado): se dice y la que tienes no cambia.
- El PDF abierto en otro programa: el de antes queda entero y no se apunta como entregado.
- Deshacer, rehacer, guardar y volver a abrir: la misma joya.

## Lo que falta

- **Un anillo no se puede ver puesto**: el maniquí solo lleva colgantes, pendientes y pulseras. Necesita lámina (la mano).
- El recorrido con el motor usa una forma de cada tipo; las demás pasan por las seis páginas con un motor de mentira.

## Lo que solo se sabrá con un taller

Todavía no se ha fundido nada hecho aquí: el encogido, las paredes mínimas y el asiento de la piedra los tiene que
confirmar quien funda. Ningún número de taller viene puesto.

## Cómo repetirlo

```
python -m unittest tests.test_jewelry_recorrido.Roturas      # roturas (con QT_QPA_PLATFORM=windows)
python -m unittest tests.test_jewelry_recorrido.Recorrido    # los cuatro tipos, con el motor
```

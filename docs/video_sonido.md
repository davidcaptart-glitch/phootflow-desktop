# El sonido de VIDEO (página «Sonido» del Editor)

Motor común sin ventana en `sound_core/` (lo usarán otros módulos): `levels` (medir, panorama, volumen dibujado, nivel final), `clean`
(limpiar a otro archivo), `record` (grabar un WAV) y `mic_qt` (el micrófono de verdad). En VIDEO: `video/sound.py` (mezcla), `video/voice.py`
(grabar sobre el vídeo) y `video/sound_ui.py` (cabeceras de pista, medidores y los paneles Grabar, Pistas, Limpiar y Nivel).

## Qué se guarda en el montaje
- Pista: `volume`, `mute`, `solo`, `pan` (−1…1) y `name`.
- Trozo: `points` (`[[segundo del archivo, 0…2]]`, así partir o mover no los descoloca), `clean` (ajustes de `sound_core.clean`), `even` (lo que
  sube o baja para sonar como los demás) y `takes` (tomas de la misma voz).
- Vídeo: `final.target` = `social`, `voice` o `tv`. Sin él, sale como siempre: nada cambia en los vídeos de antes.

Ningún archivo se cambia. La copia limpia es caché (`S.clean_path`) y lo grabado va a `proyectos/<id>/voz/voz-001.wav`, en la carpeta del vídeo.

## Nivel final: de dónde sale cada cifra
Se mide con ITU-R BS.1770 (LUFS con las dos puertas, y pico real a ×4) y se sube o baja el vídeo entero; un limitador con anticipación no deja
pasar del techo. No sube más de 18 dB, y si casi no hay sonido (menos de −50 LUFS) no sube nada.

| Nivel | LUFS | Pico máximo | Fuente |
|---|---|---|---|
| Redes | −14 | −1 dBTP | Spotify: https://support.spotify.com/artists/article/loudness-normalization/ |
| Voz | −16 | −1 dBTP | Apple Podcasts (−16 ±1): https://podcasters.apple.com/support/audio-requirements |
| Televisión | −23 | −1 dBTP | EBU R 128: https://tech.ebu.ch/docs/r/r128v4_0.pdf |

YouTube no publica su cifra en una página oficial: los −14 que se le atribuyen vienen de terceros. El MP4 comprime el sonido, así que el pico del
archivo final puede moverse unas décimas respecto al medido antes de comprimir.

## Límites conocidos
- «Quitar ruido» es para ruido seguido (ventilador, soplido, zumbido). No quita eco ni voces de fondo; con mucho ruido se lleva algo de voz.
- El retardo entre micrófono y vídeo se calcula con el primer segundo de cada toma. Lo que tarde el propio aparato en entregar el sonido no se
  puede medir desde aquí: se comprueba con un micrófono real.
- En Mac el paquete necesita `NSMicrophoneUsageDescription` en su `Info.plist`; sin él, el sistema no deja abrir el micrófono.

"""Motor de sonido común de PhootFlow (D-467, D-468): lo usan VIDEO, PODCAST y MUSIC. Solo numpy; Qt, únicamente en `mic_qt` y `read_qt`.

    levels   medir (LUFS y pico real, ITU-R BS.1770), panorama, volumen por puntos, limitadores y nivel final
    clean    quitar ruido, cortar graves, igualar y aclarar la voz; siempre a otro archivo, nunca sobre el original
    record   grabar de un micrófono a un WAV, con su nivel; el aparato llega de fuera (`mic_qt.Mic`, o uno simulado)
    many     varias grabaciones de lo mismo: ponerlas a la vez, mezclarlas y reparar una con otra
    files    la caché común del sonido de los archivos y su onda       read_qt  sacar el sonido de un vídeo o una canción

El sonido va a 48 kHz en matrices (muestras, canales): de −1 a 1 en coma flotante o en 16 bits. Todo da lo mismo pedido de una vez o a trozos."""
RATE = 48000

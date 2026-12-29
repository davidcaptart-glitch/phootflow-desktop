"""Motor de sonido común de PhootFlow (D-467, D-468): lo usa VIDEO y lo usarán Podcast y Music. Solo numpy y OpenCV; Qt, únicamente en `mic_qt`.

    levels   medir (LUFS y pico real, ITU-R BS.1770), panorama, volumen por puntos, limitador y nivel final
    clean    quitar ruido, cortar graves, igualar y aclarar la voz; siempre a otro archivo, nunca sobre el original
    record   grabar de un micrófono a un WAV, con su nivel; el aparato llega de fuera (`mic_qt.Mic`, o uno simulado)

El sonido va a 48 kHz en matrices (muestras, canales): de −1 a 1 en coma flotante o en 16 bits. Todo da lo mismo pedido de una vez o a trozos."""
RATE = 48000

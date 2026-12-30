"""MUSIC, módulo Compose (D-483, D-526): el motor, sin ventana. Apagado de fábrica (`wanted`).

    model    la canción (`.pfmusic`): pistas, trozos y notas en pasos enteros de compás
    store    guardar, autoguardar, recuperar y versiones (el almacén común de los espacios)
    ops      lo que se le hace a la canción; deshacer = `video.ops.Editor` con este modelo
    synth    los instrumentos, calculados aquí: ningún sonido grabado por otros
    harmony  notas, tonos y acordes con sus nombres
    loops    ritmos, bajos y acompañamientos propios, y los que guarda cada uno
    sounds   traer un archivo de sonido
    mix      la mezcla: las muestras de cada instante, iguales pedidas a trozos o de una vez
    export   el WAV
    player   tocar y parar (Qt)
    live     tocar en directo: el sonido va en otro proceso, `live_child` (Qt)

Medir, colocar a izquierda y derecha, limitar, limpiar y grabar es de `sound_core`; sacar el sonido de un archivo y su caché, de `video.sound_qt`
y `video.sound`: aquí no se repite nada de eso. El plan y las cifras de retraso: `tools/medir_sonido_music.py`."""
import os

KEY, ENV_VAR = "music/encendido", "PHOOTFLOW_MUSIC"


def wanted(settings=None) -> bool:
    """¿Está encendido? La variable manda; si no, el ajuste. De fábrica, no."""
    v = os.environ.get(ENV_VAR)
    if v is not None:
        return v == "1"
    return bool(settings is not None and str(settings.value(KEY, "")).lower() in ("1", "true"))

"""VIDEO, módulo Editor (D-479, D-481): el motor, sin ventana.

    model    el proyecto (`.pfvideo`): pistas y trozos con tiempos exactos, en fracciones
    store    guardar, autoguardar, recuperar y versiones (el almacén común de los espacios)
    ops      añadir, cortar, partir, unir, mover… y `Editor`, con deshacer
    media    leer vídeos (OpenCV) y fotos por referencia: nunca se copian ni se tocan
    paint    la imagen del instante t: el mismo pintor para la vista y para exportar
    sound    la mezcla de sonido; `sound_qt` saca el sonido de los archivos
    export   el MP4 en un proceso aparte (`export_child`), comprobado al terminar

Solo `sound_qt` y `export_child` usan Qt (QtMultimedia, sin ventana)."""

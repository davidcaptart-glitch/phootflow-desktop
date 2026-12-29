"""MOTION, módulo del entorno Video: rótulos, logos y gráficos que se mueven.

    model   el proyecto (`.pfmotion`): capas, puntos y valores en un instante (sin Qt)
    moves   los seis movimientos preparados y las curvas (sin Qt); los mismos de Graphics (`graphics_state`)
    ops     todo lo que cambia el proyecto, con deshacer
    paint   un instante como imagen con transparencia (QtGui, sin ventanas); el lienzo y la exportación usan este mismo
    store   los proyectos en disco

Va detrás del interruptor de Video, apagado de fábrica.
"""

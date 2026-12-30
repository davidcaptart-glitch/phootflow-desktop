"""ENGINEERING · Resistencia e Informe: elegir la pieza, su material, sujetar, cargar, la malla, calcular, el resultado, comparar y el informe.
Una palanca dibujada aquí; los resultados son los del cálculo de verdad."""
from tools.capturas_recetas import cinematics as RC

ENVIRONMENT, MODULE, LIMIT = "3D Design", "Engineering resistencia", 1500
GL = True


def run(c) -> None:
    import numpy as np

    import captura_cinematics as K
    import engineering.materials as MA
    import engineering.study as S
    from tools.capturas import pump
    sh, sp, v, bring, page, until = RC.enter(c, "engineering")
    K.lever(v.cfg)
    sp.go_scene()
    pump(.6)
    c.save("proyecto_vacio", "Un proyecto nuevo: traer una pieza de Forms", True)
    bring("part", "Palanca")
    v.doc["name"] = "Palanca de freno"
    v.go_part("strength")
    pump(.6)
    page("piece", "elegir", "Qué pieza se calcula", True)
    page("calc", "falta_algo", "Calcular sin haber puesto nada: dice qué falta")
    v.set_case("Elegir el material", MA.take, "S235")
    page("material", "material", "Cifras de una norma, propuestas: hay que confirmarlas", True)
    v.set_case("Confirmar el material", MA.confirm)
    v.show_page("hold")
    pc = v.piece()
    ax = int(np.ptp(pc.pos, axis=0).argmax())
    n, _a = S.MS.normals(pc.pos, pc.tri)
    mid = pc.pos[pc.tri].mean(1)

    def touch(sign):
        i = int(np.where(n[:, ax] * sign > .99, mid[:, ax] * sign, -9e9).argmax())
        v.touched({"node": pc.id, "point": mid[i] + pc.off, "normal": n[i]})
        pump(.4)
    touch(-1)
    page("hold", "sujetar", "La cara que no se mueve", True)
    v.show_page("force")
    touch(1)
    c.save("cargar_falta", "Una fuerza recién puesta: falta cuánta")
    v._newtons(v.case()["forces"][0]["id"], "400")
    page("force", "cargar", "Cuánta fuerza, dónde y hacia dónde", True)
    page("mesh", "malla", "Cuánto detalle tiene el cálculo", True)
    v.set_case("Cuánto detalle", lambda k: {**k, "level": "fast"})
    v.press("calc")
    until(lambda: v._calc_said[0] > .1, 60)
    c.save("calculando", "Por dónde va, y cancelar", True)
    until(lambda: v._calc_work is None, 900)
    pump(1)
    c.save("resultado", "Dónde sufre, cuánto se dobla y si te puedes fiar", True)
    v._see(seen="move")
    v._sync()
    pump(.4)
    c.save("resultado_dobla", "Lo mismo, viendo cuánto se dobla")
    v._see(seen="margin")
    v._sync()
    pump(.4)
    c.save("resultado_margen", "Lo mismo, viendo el margen")
    v._see(seen="mises")
    v.see_top()
    pump(.4)
    c.save("lo_mas_cargado", "Ir a lo más cargado")
    v.stage.fit()
    page("compare", "comparar", "Los cálculos hechos con esta pieza", True)
    v.go_part("report")
    pump(.8)
    c.save("informe", "El informe, tal como sale en el PDF", True)
    page("notes", "informe_notas", "Añadir una nota")
    v.go_part("strength")
    v._newtons(v.case()["forces"][0]["id"], "40000")
    page("result", "ya_no_vale", "Al cambiar algo, el resultado de antes ya no vale", True)
    v.press("calc")
    until(lambda: v._calc_work is None, 900)
    pump(1)
    c.save("pasa_de_lo_que_aguanta", "Con mucha más fuerza: se quedaría deformada", True)

"""Enciende la cuenta PhootFlow en este PC: escribe cuenta.json (identity_encender.md, paso 13). Nada de esto es
secreto. `--quitar` la apaga (no borra la sesión ni ningún trabajo).

    python tools/conectar_cuenta.py [--quitar]
"""
import json
import os
import sys

CONFIG = {
    "server": "https://exlegzodfrydddgcvbrp.supabase.co",
    "client_id": "1966ab9e-c2b5-4772-b878-20562c98ba73",
    "anon": "sb_publishable_y2DC-fOdpF0m_l0b5Vb35A_cr8HAHny",
    "web": "https://cuenta.phootflow.com",
}


def main(argv):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import cuenta_phootflow as CP
    from storage import home
    base = str(home.base())
    if "--quitar" in argv:
        CP.write_config(base, None)
        print("Cuenta apagada en este PC.")
        return
    CP.write_config(base, CONFIG["server"])
    path = os.path.join(base, CP.CONFIG)
    d = {**CP.read_config(base), **CONFIG}
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    print("Cuenta conectada en este PC. Abre PhootFlow de nuevo.")


if __name__ == "__main__":
    main(sys.argv[1:])

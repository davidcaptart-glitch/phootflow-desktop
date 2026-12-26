"""Las claves al azar del servidor de cuentas (identity_encender.md, pasos 9 y 10) y de la tienda (licencias).

La ejecuta David en su PC. Las claves se guardan en admin.env (la carpeta de datos de PhootFlow) y van al portapapeles:
nunca se escriben en la pantalla ni en el repositorio.

    python tools/claves_cuenta.py          copia las cuatro, para pegarlas en Supabase › Edge Functions › Secrets
                                           (CUENTA_SECRETO y CUENTA_CRON de `cuenta`, TIENDA_SECRETO de `tienda`,
                                           ADMIN_SECRETO de `admin`)
    python tools/claves_cuenta.py --cron   copia solo la de la limpieza, para pegarla en Supabase › Vault
"""
import os
import re
import secrets
import subprocess
import sys

NAMES = ("CUENTA_SECRETO", "CUENTA_CRON", "TIENDA_SECRETO", "ADMIN_SECRETO")


def ensure(path):
    """{nombre: clave}; las que faltan se crean y se añaden al final, sin tocar lo que ya hay."""
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    got = {n: m.group(1) for n in NAMES if (m := re.search(rf"(?m)^{n}=([0-9a-f]{{64}})\s*$", text))}
    new = {n: secrets.token_hex(32) for n in NAMES if n not in got}
    if new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(("" if not text or text.endswith("\n") else "\n") + "".join(f"{n}={v}\n" for n, v in new.items()))
    return {**got, **new}


def main(argv):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from storage import home   # el mismo admin.env que lee admin_licencias.py
    keys = ensure(str(home.data("admin.env")))
    cron = "--cron" in argv
    out = keys["CUENTA_CRON"] if cron else "\n".join(f"{n}={keys[n]}" for n in NAMES)
    subprocess.run(["clip"], input=out.encode("ascii"), check=True)
    print("Copiada la clave de la limpieza." if cron else "Copiadas las claves.", "Ya puedes pegar con Ctrl+V.")


if __name__ == "__main__":
    main(sys.argv[1:])

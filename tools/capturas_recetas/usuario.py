"""El usuario, arriba a la izquierda (D-537): su foto, el logo de su estudio o sus iniciales, y su menú. Persona inventada y dibujada."""
import os

ENVIRONMENT, MODULE, LIMIT = "Comun", "Usuario", 300


def logo(path: str) -> str:
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((30, 30, 570, 570), outline=(190, 84, 60, 255), width=44)
    d.ellipse((190, 190, 410, 410), fill=(190, 84, 60, 255))
    im.save(path)
    return path


def run(c) -> None:
    import usuario as U
    from tools import escenas_dibujadas as D
    from tools.capturas import pump
    from PIL import Image
    sh = c.start("PF-CRV")
    sh.switch("graphics", quiet=True)
    pump(.8)
    u = sh.user
    u.watch.stop()
    u.show_snapshot(U.Snapshot("Ana Ribera", "ana@ejemplo.com", U.WARN, [
        U.Row("licence", U.OK, "Licencia activa", "PhootFlow Completo"), U.Row("cloud", U.OK, "Google Drive", "Conectado"),
        U.Row("copies", U.WARN, "Faltan 3 archivos", "Se copian solos, sin parar tu trabajo", "Ver ›")]))
    pump(.3)
    c.save("iniciales", "Sin foto: las iniciales de nombre y apellido", True)
    d = os.path.join(c.tmp, "fotos")
    D.camera(d, "wedding", 1)
    src = os.path.join(d, sorted(os.listdir(d))[0])
    face = os.path.join(c.tmp, "ana.jpg")
    with Image.open(src) as im:
        w, h = im.size
        im.crop((int(w * .36), int(h * .04), int(w * .36 + h * .55), int(h * .59))).save(face)
    U.set_image(u.cfg, face)
    u.open_menu()
    pump(.4)
    c.save("menu", "Su menú, con su foto", True)
    u.menu.close()
    U.set_image(u.cfg, logo(os.path.join(c.tmp, "logo.png")))
    u.open_menu()
    pump(.4)
    c.save("logo", "Con el logo de su estudio")
    u.menu.close()

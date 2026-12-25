"""PDF pequeños escritos a mano para las pruebas de abrir PDF y AI (nada real, sin red)."""
import hashlib


def build(objs, extra=b"", key=None):
    """Un PDF con esos objetos (el 1 es el catálogo). `key` = función que cifra los flujos: (n, datos) → datos."""
    out, off = b"%PDF-1.7\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(out))
        if key and b"stream\n" in o:
            a, b = o.split(b"stream\n", 1)
            o = a + b"stream\n" + key(i, b[:-len(b"\nendstream")]) + b"\nendstream"
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in off)
    return out + b"trailer\n<</Size %d/Root 1 0 R%s>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, extra, x)


def stream(d, b):
    return b"<<" + d + b"/Length %d>>\nstream\n" % len(b) + b + b"\nendstream"


def simple(content, box=b"[0 0 300 200]", page=b"", pages=1, res=b"/Font<</T1<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold>>>>", **kw):
    """`pages` páginas iguales con ese contenido."""
    kids = b" ".join(b"%d 0 R" % (4 + i) for i in range(pages))
    return build([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[" + kids + b"]/Count %d>>" % pages, stream(b"", content)] +
                 [b"<</Type/Page/Parent 2 0 R/MediaBox" + box + page + b"/Contents 3 0 R/Resources<<" + res + b">>>>"] * pages, **kw)


PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def _rc4(key, data):
    s, j, out = list(range(256)), 0, bytearray()
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    for c in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(c ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def locked(content, password=b"clave"):
    """El mismo PDF, cifrado (RC4 de 40 bits) con contraseña para abrirlo."""
    pw, fid = (password + PAD)[:32], b"0123456789abcdef"
    o = _rc4(hashlib.md5(pw).digest()[:5], pw)
    k = hashlib.md5(pw + o + (-4 & 0xFFFFFFFF).to_bytes(4, "little") + fid).digest()[:5]
    u = _rc4(k, PAD)
    enc = b"/ID[<%s><%s>]/Encrypt<</Filter/Standard/V 1/R 2/P -4/O<%s>/U<%s>>>" % ((fid.hex().encode(),) * 2 + (o.hex().encode(), u.hex().encode()))
    return simple(content, extra=enc, key=lambda n, d: _rc4(hashlib.md5(k + n.to_bytes(3, "little") + b"\0\0").digest()[:10], d))


# de todo un poco: opacidad, multiplicar, máscara suave, degradados lineal y radial, grupo, recortes, capas (una apagada),
# dos textos seguidos, discontinuo estirado e imagen con transparencia
CONTENT = b"""q 1 0 0 rg 10 10 50 50 re f Q
q /GA gs 0 0 1 rg 30 30 50 50 re f Q
q /GM gs 0 1 0 rg 40 10 50 50 re f Q
q /GS gs 0 1 1 rg 100 10 50 50 re f Q
q /Pattern cs /P1 scn 160 10 60 50 re f Q
q 230 10 60 50 re W n 0.5 0 0 0.5 230 10 cm /SH2 sh Q
q /GA gs 1 0 0 1 10 100 cm /F1 Do Q
q 10 10 m 60 80 l 90 20 l h W* n 20 20 40 40 re W n .5 g 0 0 200 200 re f Q
/OC /OC1 BDC 0 1 1 0 k 200 100 30 30 re f EMC
/OC /OC2 BDC 1 0 0 0 k 240 100 30 30 re f EMC
BT /T1 20 Tf 10 170 Td (Hola mundo) Tj 0 -26 Td (otro) Tj ET
q 1 0 0 RG 3 w [6 2] 1 d 1 J 1 j 2 0 0 1 0 0 cm 20 190 60 5 re S Q
q /GA gs 60 0 0 40 230 150 cm /I1 Do Q
"""
FN = b"<</FunctionType 2/Domain[0 1]/C0[1 0 0]/C1[0 0 1]/N 1>>"
OBJS = [b"<</Type/Catalog/Pages 2 0 R/OCProperties<</OCGs[10 0 R 11 0 R]/D<</OFF[11 0 R]>>>>>>",
b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Properties<</OC1 10 0 R/OC2 11 0 R>>/Font<</T1 8 0 R>>/XObject<</F1 7 0 R/I1 9 0 R>>/ExtGState<</GA<</ca .5>>/GM<</BM/Multiply>>/GS<</SMask<</S/Luminosity/G 12 0 R>>>>>>/Pattern<</P1<</PatternType 2/Shading 5 0 R>>>>/Shading<</SH2 6 0 R>>>>>>",
stream(b"",CONTENT),
b"<</ShadingType 2/ColorSpace/DeviceRGB/Coords[160 10 220 60]/Function "+ FN +b"/Extend[true true]>>",
b"<</ShadingType 3/ColorSpace/DeviceRGB/Coords[60 50 0 60 50 50]/Function "+ FN +b"/Extend[true true]>>",
stream(b"/Type/XObject/Subtype/Form/BBox[0 0 60 60]/Group<</S/Transparency>>/Resources<<>>",b"0 .5 0 rg 0 0 40 40 re f .8 .5 0 rg 20 20 60 30 re f"),
b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold>>",
stream(b"/Type/XObject/Subtype/Image/Width 2/Height 2/BitsPerComponent 8/ColorSpace/DeviceRGB/SMask 13 0 R",bytes([255,0,0,0,255,0,0,0,255,255,255,0])),
b"<</Type/OCG/Name(Capa roja)>>",b"<</Type/OCG/Name(Oculta)>>",
stream(b"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Group<</S/Transparency/CS/DeviceGray>>/Resources<</Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[100 0 150 0]/Function<</FunctionType 2/Domain[0 1]/C0[1]/C1[0]/N 1>>>>>>>>",b"/S sh"),
stream(b"/Type/XObject/Subtype/Image/Width 2/Height 2/BitsPerComponent 8/ColorSpace/DeviceGray",bytes([255,128,128,255])),
]


def everything():
    return build(OBJS)


def ai_without_pdf():
    """Lo que escribe Illustrator sin «Crear archivo compatible con PDF»: una página que lo dice."""
    return simple(b"BT /T1 10 Tf 10 100 Td (This is an Adobe Illustrator File that was) Tj 0 -14 Td (saved without PDF Content.) Tj ET")

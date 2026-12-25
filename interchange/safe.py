"""Leer archivos de otros programas como datos sin confianza (D-431).

- ZIP: topes de número de entradas, de tamaño de cada una y del total descomprimido (contra bombas); nombres con
  «..», absolutos o con unidad se rechazan; nunca se extrae nada al disco.
- XML: sin DOCTYPE ni entidades (se rechaza el archivo antes de leerlo: ni entidades internas, que multiplican el
  tamaño, ni externas, que leen el disco o la red), con tope de tamaño.
- Rutas de los enlaces: solo archivos que ya están dentro de la carpeta del documento (o de su carpeta «Links»);
  nada de internet ni de otras carpetas. Lo que no se encuentra así se dice, no se busca más lejos.
"""
from __future__ import annotations

import os
import posixpath
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

MAX_ENTRIES = 20000
MAX_ENTRY = 64 * 1024 * 1024          # una entrada descomprimida
MAX_TOTAL = 512 * 1024 * 1024         # todo lo que se lee de un archivo
MAX_RATIO = 400                       # descomprimido / comprimido de una entrada


class UnsafeFile(ValueError):
    """El archivo no se abre: está dañado, es demasiado grande o trae algo que no se acepta."""


_BAD_XML = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)


def parse_xml(data: bytes, what: str = "XML") -> ET.Element:
    if len(data) > MAX_ENTRY:
        raise UnsafeFile(f"{what}: demasiado grande")
    if _BAD_XML.search(data):
        raise UnsafeFile(f"{what}: trae declaraciones DOCTYPE o ENTITY, que no se aceptan")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise UnsafeFile(f"{what}: XML dañado ({e})") from None


class SafeZip:
    """Un ZIP abierto para leer entradas sueltas, con topes."""

    def __init__(self, path: str):
        try:
            self.z = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as e:
            raise UnsafeFile(f"no es un archivo ZIP válido ({e})") from None
        infos = self.z.infolist()
        if len(infos) > MAX_ENTRIES:
            self.z.close()
            raise UnsafeFile("demasiadas entradas en el archivo")
        self.names = {}
        for i in infos:
            n = i.filename
            if n.startswith(("/", "\\")) or ":" in n or ".." in n.replace("\\", "/").split("/"):
                self.z.close()
                raise UnsafeFile(f"nombre de entrada no aceptado: {n!r}")
            self.names[n] = i
        self.read_total = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.z.close()

    def has(self, name: str) -> bool:
        return name in self.names

    def list(self, prefix: str = "") -> list[str]:
        return sorted(n for n in self.names if n.startswith(prefix) and not n.endswith("/"))

    def read(self, name: str) -> bytes:
        info = self.names.get(name)
        if info is None:
            raise UnsafeFile(f"falta {name}")
        if info.file_size > MAX_ENTRY:
            raise UnsafeFile(f"{name}: demasiado grande")
        if info.compress_size and info.file_size / max(1, info.compress_size) > MAX_RATIO and info.file_size > 1 << 20:
            raise UnsafeFile(f"{name}: comprimido de forma sospechosa")
        if self.read_total + info.file_size > MAX_TOTAL:
            raise UnsafeFile("el archivo es demasiado grande")
        with self.z.open(info) as f:
            data = f.read(MAX_ENTRY + 1)
        if len(data) > MAX_ENTRY:
            raise UnsafeFile(f"{name}: demasiado grande")
        self.read_total += len(data)
        return data

    def xml(self, name: str) -> ET.Element:
        return parse_xml(self.read(name), name)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def resolve_link(uri: str, folder: str) -> tuple[str | None, str]:
    """(ruta, motivo) del archivo enlazado: solo dentro de `folder` o de su carpeta «Links» (como empaqueta
    InDesign), por la ruta escrita o por el nombre. Nunca internet ni otras carpetas. Sin ruta, el motivo."""
    if not uri:
        return None, "sin enlace"
    low = uri.lower()
    if low.startswith(("http:", "https:", "ftp:", "//")):
        return None, "enlace a internet: no se descarga"
    path = uri
    if low.startswith("file:"):
        path = urllib.parse.unquote(urllib.parse.urlparse(uri).path or uri[5:])
        if re.match(r"^/[A-Za-z]:", path):
            path = path[1:]
    name = posixpath.basename(path.replace("\\", "/"))
    if not name:
        return None, "enlace sin nombre de archivo"
    root = os.path.realpath(folder)

    def inside(p: str) -> bool:
        rp = os.path.realpath(p)
        return (rp == root or rp.startswith(root + os.sep)) and os.path.isfile(rp)

    cands = []
    if os.path.isabs(path):
        cands.append(path)
    cands += [os.path.join(folder, path), os.path.join(folder, name), os.path.join(folder, "Links", name)]
    for c in cands:
        if inside(c):
            return os.path.realpath(c), ""
    return None, f"no está en la carpeta del documento ni en «Links» ({name})"

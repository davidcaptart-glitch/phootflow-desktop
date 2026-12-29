"""La primera página de un PDF como imagen, con el lector de PDF de Windows (Windows.Data.Pdf, sin nada que
instalar). Sin Qt. Lo usan los planos de REAL ESTATE; cualquier módulo que necesite ver un PDF puede usarlo.

`render(pdf, png, width)` escribe un PNG de ese ancho (transparente donde la página no pinta: `flatten` lo pone
sobre blanco). Si Windows no lo puede leer (dañado, con contraseña, sin el lector), `PdfUnreadable` con una frase.
"""
from __future__ import annotations

import os
import subprocess

import temporales

TIMEOUT = 60
_PS = r"""
param([string]$src,[string]$dst,[int]$width)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$m = [System.WindowsRuntimeSystemExtensions].GetMethods()
$op = ($m | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$act = ($m | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' })[0]
function Await($o, [Type]$t) { $k = $op.MakeGenericMethod($t).Invoke($null, @($o)); $k.Wait() | Out-Null; $k.Result }
[void][Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
[void][Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$f = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($src)) ([Windows.Storage.StorageFile])
$doc = Await ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($f)) ([Windows.Data.Pdf.PdfDocument])
$page = $doc.GetPage(0)
$opt = New-Object Windows.Data.Pdf.PdfPageRenderOptions
$opt.DestinationWidth = $width
$dir = Await ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync([IO.Path]::GetDirectoryName($dst))) ([Windows.Storage.StorageFolder])
$out = Await ($dir.CreateFileAsync([IO.Path]::GetFileName($dst), [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile])
$st = Await ($out.OpenAsync([Windows.Storage.FileAccessMode]::ReadWrite)) ([Windows.Storage.Streams.IRandomAccessStream])
$k = $act.Invoke($null, @($page.RenderToStreamAsync($st, $opt))); $k.Wait() | Out-Null
$st.Dispose()
Write-Output ("pages=" + $doc.PageCount)
"""


class PdfUnreadable(ValueError):
    pass


def render(pdf: str, png: str, width: int = 3000) -> int:
    """Primera página → PNG. Devuelve cuántas páginas tiene el PDF."""
    pdf, png = os.path.abspath(pdf), os.path.abspath(png)
    if not os.path.isfile(pdf):
        raise PdfUnreadable(f"No se encuentra {os.path.basename(pdf)}.")
    if os.name != "nt":
        raise PdfUnreadable("Aquí todavía no se puede leer un PDF. Guárdalo como imagen y ábrelo así.")
    tmp = temporales.carpeta("pf_pdf_")
    script = os.path.join(tmp, "pagina.ps1")
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(_PS)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                            script, pdf, png, str(int(width))], capture_output=True, text=True, timeout=TIMEOUT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        raise PdfUnreadable("Windows no ha podido abrir el PDF. Guárdalo como imagen y ábrelo así.") from None
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    if r.returncode != 0 or not os.path.isfile(png):
        raise PdfUnreadable(f"Windows no puede leer {os.path.basename(pdf)} (¿dañado o con contraseña?). "
                            "Guárdalo como imagen y ábrelo así.")
    try:
        return int(r.stdout.strip().split("=")[-1])
    except ValueError:
        return 1


def flatten(png: str) -> None:
    """Lo transparente, sobre blanco (un plano se mira sobre papel)."""
    from PIL import Image
    with Image.open(png) as im:
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[3])
            bg.save(png)

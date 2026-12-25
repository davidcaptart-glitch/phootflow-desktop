"""La red de este PC, vista por Windows (sin Qt). Solo pregunta: no cambia ningún permiso ni ajuste.

`look(dirección)` -> {name, wifi, public, wall}. `name` = cómo llama Windows a la red (con wifi, el nombre de la wifi); `wall` = qué hará el
cortafuegos con quien llame a este programa: «ok», «ask» (aún no tiene permiso: Windows lo pide al abrir), «no» (hay una regla que lo
impide) o «» si no se sabe. Tarda más de un segundo: en un hilo.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

_ASK = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$o=@{name='';wifi=$false;public=$false;fire=$true;block=$true;rules=@()}
$i=(Get-NetIPAddress -IPAddress $env:PF_IP).InterfaceIndex
$c=Get-NetConnectionProfile -InterfaceIndex $i
$o.name=[string]$c.Name
$o.public=([string]$c.NetworkCategory -eq 'Public')
$t=@{Public=4;Private=2;DomainAuthenticated=1}[[string]$c.NetworkCategory]
$o.wifi=((Get-NetAdapter -InterfaceIndex $i).PhysicalMediaType -like '*802.11*')
$p=New-Object -ComObject HNetCfg.FwPolicy2
$o.fire=[bool]$p.FirewallEnabled($t)
$o.block=([int]$p.DefaultInboundAction($t) -eq 0)
foreach($r in $p.Rules){ if($r.Direction -eq 1 -and $r.Enabled -and ($r.Profiles -band $t) -and $r.ApplicationName -and
  ([Environment]::ExpandEnvironmentVariables($r.ApplicationName) -eq $env:PF_EXE)){ $o.rules+=[int]$r.Action } }
$o | ConvertTo-Json -Compress
"""


def wall(d: dict) -> str:
    """El cortafuegos, de lo leído: una regla que impide gana a otra que permite."""
    if not d.get("fire", True):
        return "ok"
    rules = d.get("rules") or []
    if 0 in rules:
        return "no"
    return "ok" if 1 in rules or not d.get("block", True) else "ask"


def look(address: str, exe: str = "", run=subprocess.run) -> dict:
    out = {"name": "", "wifi": False, "public": False, "wall": ""}
    if os.name != "nt" or not re.fullmatch(r"[\d.]+", address or "") or address.startswith("127."):
        return out
    try:
        r = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _ASK], capture_output=True, timeout=20,
                env=dict(os.environ, PF_IP=address, PF_EXE=exe or sys.executable), creationflags=0x08000000)
        d = json.loads(r.stdout.decode("utf-8", "replace").strip().lstrip("\ufeff"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return out
    if not isinstance(d, dict):
        return out
    # Windows numera las redes que se llaman igual: «Finca El Olivar 2»
    return {"name": re.sub(r" \d{1,2}$", "", str(d.get("name") or "")), "wifi": bool(d.get("wifi")), "public": bool(d.get("public")), "wall": wall(d)}


def wifi_code(name: str, password: str) -> str:
    """Lo que va en el código «Conéctate a la wifi»: lo entienden las cámaras de iPhone y Android."""
    def q(t):
        return re.sub(r'([\\;,":])', r"\\\1", t)
    return f"WIFI:T:WPA;S:{q(name)};P:{q(password)};;" if password else f"WIFI:T:nopass;S:{q(name)};;"

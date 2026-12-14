"""Uso:
  python -m lector leer ARCHIVO [--rubro construccion] [--plantilla cotizacion] [--catalogo cat.csv] [--salida x.json] [--cache carpeta] [--sin-texto]
  python -m lector probar RUBRO        corre los casos de prueba del rubro
  python -m lector listar              rubros y plantillas disponibles
  python -m lector clave               genera una clave larga al azar para LECTOR_API_KEY
"""
from __future__ import annotations

import argparse
import json
import sys
import tomllib

from . import plantillas
from .motor import leer, paquete_para_ia
from .rubros import CARPETA_RUBROS, Rubro, listar


def probar(nombre: str) -> int:
    r = Rubro.cargar(nombre)
    casos = tomllib.loads((CARPETA_RUBROS / nombre / "casos.toml").read_text(encoding="utf-8"))["caso"]
    fallas = 0
    for c in casos:
        ents = r.entidades(c["entrada"])
        meds = [e["valor"] for e in ents if e["tipo"] == "medida_pulg"]
        otros = [e["valor"] for e in ents if e["tipo"] != "medida_pulg"]
        ok = True
        if "medidas" in c and meds != c["medidas"]:
            ok = False
        if "otros" in c and not all(o in otros for o in c["otros"]):
            ok = False
        if "revisar" in c and any(e.get("revisar") for e in ents) != c["revisar"]:
            ok = False
        if "sinonimos" in c and r.aplicar_sinonimos(c["entrada"]) != c["sinonimos"]:
            ok = False
        fallas += not ok
        print(("OK   " if ok else "FALLA"), c["entrada"], "->", meds + otros,
              r.aplicar_sinonimos(c["entrada"]) if "sinonimos" in c else "")
    print(f"{len(casos) - fallas}/{len(casos)} casos bien")
    return 1 if fallas else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="lector")
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("leer")
    l.add_argument("archivo")
    l.add_argument("--rubro")
    l.add_argument("--plantilla")
    l.add_argument("--catalogo")
    l.add_argument("--salida")
    l.add_argument("--cache")
    l.add_argument("--sin-texto", action="store_true", help="no incluir el texto completo (salida más corta)")
    p = sub.add_parser("probar")
    p.add_argument("rubro")
    sub.add_parser("listar")
    sub.add_parser("clave")
    a = ap.parse_args(argv)
    if a.cmd == "clave":
        from .acceso import nueva_clave
        print(nueva_clave())
        return 0
    if a.cmd == "listar":
        print("rubros:", ", ".join(listar()))
        print("plantillas:", ", ".join(plantillas.listar()))
        return 0
    if a.cmd == "probar":
        return probar(a.rubro)
    res = leer(a.archivo, a.rubro, a.plantilla, a.catalogo, a.cache)
    salida = res.a_dict(con_texto=not a.sin_texto)
    paquete = paquete_para_ia(res, a.plantilla)
    if paquete:
        salida["paquete_para_ia"] = paquete
    txt = json.dumps(salida, ensure_ascii=False, indent=2)
    if a.salida:
        open(a.salida, "w", encoding="utf-8").write(txt)
        print(f"{a.salida}: revisar={res.necesita_revision}, problemas={len(res.problemas)}")
    else:
        print(txt)
    return 2 if res.necesita_revision else 0


if __name__ == "__main__":
    sys.exit(main())

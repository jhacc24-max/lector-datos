"""Paquetes de rubro: diccionario + patrones + confusiones + medidas.

Cada rubro es una carpeta en rubros/<nombre>/ con:
  rubro.toml     sinónimos, patrones protegidos, confusiones de OCR, medidas
  catalogo.csv   (opcional) codigo,nombre[,medida]: contra esto se valida
  casos.toml     (opcional) ejemplos con la respuesta correcta
"""
from __future__ import annotations

import csv
import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import product
from pathlib import Path

from .seguridad import nombre_simple, ruta_dentro

CARPETA_RUBROS = Path(__file__).resolve().parent.parent / "rubros"
UNICODE_FRAC = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
PULG = r'(?:\s*(?:"|”|″|\'\'|pulg(?:adas?)?\.?|plg\.?|in\b))'


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def clave(s: str) -> str:
    return re.sub(r"\s+", " ", sin_tildes(s).lower()).strip()


@dataclass
class Rubro:
    nombre: str
    sinonimos: dict[str, str] = field(default_factory=dict)       # variante -> canónico
    patrones: list[dict] = field(default_factory=list)
    confusiones: list[tuple[str, str]] = field(default_factory=list)
    medidas: dict = field(default_factory=dict)
    catalogo: list[dict] = field(default_factory=list)
    codigos: set[str] = field(default_factory=set)

    # ---------------- carga ----------------
    @classmethod
    def cargar(cls, nombre: str, carpeta: Path | None = None, catalogo: Path | None = None) -> "Rubro":
        if not nombre_simple(nombre):
            raise ValueError(f"Nombre de rubro no válido: {nombre!r}")
        base = ruta_dentro(carpeta or CARPETA_RUBROS, nombre)
        cfg = tomllib.loads((base / "rubro.toml").read_text(encoding="utf-8"))
        r = cls(nombre=nombre)
        for canon, variantes in cfg.get("sinonimos", {}).items():
            for v in [canon, *variantes]:
                r.sinonimos[clave(v)] = canon
        r.patrones = cfg.get("patrones", [])
        for p in r.patrones:
            p["_re"] = re.compile(p["regex"], re.I)
        r.confusiones = [tuple(x) for x in cfg.get("confusiones", {}).get("pares", [])]
        r.medidas = cfg.get("medidas", {})
        cat = catalogo or (base / "catalogo.csv")
        if cat.exists():
            with open(cat, encoding="utf-8-sig", newline="") as f:
                r.catalogo = list(csv.DictReader(f))
            r.codigos = {fila["codigo"].upper() for fila in r.catalogo if fila.get("codigo")}
        return r

    # ---------------- sinónimos ----------------
    def canonico(self, termino: str) -> str | None:
        return self.sinonimos.get(clave(termino))

    def aplicar_sinonimos(self, texto: str) -> str:
        """Reemplaza variantes por su nombre canónico (frases largas primero)."""
        out = texto
        for var in sorted(self.sinonimos, key=len, reverse=True):
            canon = self.sinonimos[var]
            if var == clave(canon):
                continue
            out = re.sub(rf"(?<!\w){re.escape(var)}(?!\w)", canon, out, flags=re.I)
        return out

    # ---------------- códigos con letras confundidas ----------------
    def corregir_codigo(self, codigo: str) -> tuple[str, float, str]:
        """Devuelve (codigo, confianza, nota). Solo corrige si el resultado existe en el catálogo."""
        c = codigo.upper()
        if not self.codigos or c in self.codigos:
            return c, (1.0 if c in self.codigos else 0.7), ("en catálogo" if c in self.codigos else "sin catálogo")
        opciones = []
        for ch in c:
            alts = {ch}
            for a, b in self.confusiones:
                if ch == a:
                    alts.add(b)
                if ch == b:
                    alts.add(a)
            opciones.append(sorted(alts))
        if len(c) > 16:
            return c, 0.3, "código largo, no se prueban variantes"
        candidatos = {"".join(t) for t in product(*opciones)} & self.codigos
        if len(candidatos) == 1:
            nuevo = candidatos.pop()
            return nuevo, 0.85, f"corregido de {c} (letra confundida)"
        if len(candidatos) > 1:
            return c, 0.3, "varias correcciones posibles: " + ", ".join(sorted(candidatos))
        return c, 0.3, "no existe en el catálogo"

    # ---------------- medidas en pulgadas ----------------
    def _comerciales(self) -> set[Fraction]:
        return {Fraction(_a_fraccion(m)) for m in self.medidas.get("comerciales", [])}

    def leer_medidas(self, texto: str, espacios: set[int] | None = None) -> list[dict]:
        """Encuentra medidas en pulgadas y resuelve '11/4' vs '1 1/4'.

        espacios: posiciones del texto donde el OCR vio un hueco entre cajas
        (si hay hueco entre '1' y '1/4', es mixta aunque el texto venga pegado).
        """
        if not self.medidas.get("fracciones"):
            return []
        t = texto
        for u, f in UNICODE_FRAC.items():
            t = re.sub(rf"(\d)\s*{u}", rf"\1 {f}", t).replace(u, f)
        denoms = set(self.medidas.get("denominadores", [2, 4, 8, 16, 32, 64]))
        comerciales = self._comerciales()
        hallazgos, ocupado = [], []
        mixta = re.compile(rf"(?<![\d/.])(\d{{1,2}})(?:\s+|\s*-\s*|\.)(\d{{1,2}})/(\d{{1,2}})(?![\d/]){PULG}?")
        simple = re.compile(rf"(?<![\d/.])(\d{{1,3}})/(\d{{1,2}})(?![\d/]){PULG}?")
        entera = re.compile(rf"(?<![\d/.])(\d{{1,2}}){PULG}")
        for m in mixta.finditer(t):
            e, n, d = map(int, m.groups())
            if d in denoms and n < d:
                v = e + Fraction(n, d)
                hallazgos.append(_medida(m, v, 1.0 if (not comerciales or v in comerciales) else 0.8, "mixta"))
                ocupado.append(m.span())
        for m in simple.finditer(t):
            if any(a <= m.start() < b for a, b in ocupado):
                continue
            n, d = int(m.group(1)), int(m.group(2))
            if d not in denoms:
                continue
            if n < d:
                v = Fraction(n, d)
                hallazgos.append(_medida(m, v, 1.0 if (not comerciales or v in comerciales) else 0.8, "fracción"))
            else:
                hallazgos.append(self._ambigua(m, n, d, comerciales, espacios))
            ocupado.append(m.span())
        for m in entera.finditer(t):
            if any(a <= m.start() < b for a, b in ocupado):
                continue
            v = Fraction(int(m.group(1)))
            hallazgos.append(_medida(m, v, 1.0 if (not comerciales or v in comerciales) else 0.8, "entera"))
        return sorted(hallazgos, key=lambda h: h["inicio"])

    def _ambigua(self, m, n, d, comerciales, espacios) -> dict:
        """'11/4': ¿once cuartos (2 3/4) o uno y un cuarto (1 1/4)?"""
        s = str(n)
        partidas = []
        for i in range(1, len(s)):
            e, nn = int(s[:i]), int(s[i:])
            if 0 < nn < d:
                partidas.append(e + Fraction(nn, d))
        impropia = Fraction(n, d)
        hueco = espacios and any(m.start() < p < m.start() + len(s) for p in espacios)
        if partidas and hueco:
            return _medida(m, partidas[0], 0.95, "mixta (hueco visto por OCR)")
        en_cat = [p for p in partidas if p in comerciales]
        imp_cat = impropia in comerciales
        if len(en_cat) == 1 and not imp_cat:
            h = _medida(m, en_cat[0], 0.75, f"leída como mixta: {m.group(0).strip()} no es medida comercial")
            h["revisar"] = True
            return h
        # En comercio casi nadie escribe fracciones impropias: si hay lectura mixta va primero, pero se revisa.
        h = _medida(m, partidas[0] if partidas else impropia, 0.3, "ambigua: puede ser " + " o ".join(
            [_texto_pulg(p) for p in partidas] + [_texto_pulg(impropia)]))
        h["revisar"] = True
        return h

    # ---------------- patrones protegidos ----------------
    def leer_patrones(self, texto: str) -> list[dict]:
        out = []
        for p in self.patrones:
            for m in p["_re"].finditer(texto):
                g = {k: (v or "") for k, v in m.groupdict().items()}
                valor = p.get("formato", "{0}").format(m.group(0), **g).upper() if p.get("mayusculas") else \
                    p.get("formato", "{0}").format(m.group(0), **g)
                valor = re.sub(r"[\s-]+$", "", valor)
                out.append({"tipo": p["nombre"], "original": m.group(0), "valor": valor,
                            "inicio": m.start(), "fin": m.end(), "confianza": 1.0, "nota": p.get("nota", "")})
        return out

    # ---------------- todo junto ----------------
    def entidades(self, texto: str, espacios: set[int] | None = None) -> list[dict]:
        pats = self.leer_patrones(texto)
        protegido = [(e["inicio"], e["fin"]) for e in pats]
        meds = [h for h in self.leer_medidas(texto, espacios)
                if not any(a <= h["inicio"] < b for a, b in protegido)]
        for e in pats:
            if e["tipo"] == "codigo" and self.codigos:
                e["valor"], e["confianza"], e["nota"] = self.corregir_codigo(e["valor"])
                e["revisar"] = e["confianza"] < 0.5
        return sorted(pats + meds, key=lambda e: e["inicio"])


def _a_fraccion(s: str) -> Fraction:
    s = s.strip().replace('"', "")
    if " " in s:
        e, f = s.split()
        return int(e) + Fraction(f)
    return Fraction(s)


def _texto_pulg(v: Fraction) -> str:
    e, r = divmod(v.numerator, v.denominator)
    if r == 0:
        return f'{e}"'
    return f'{e} {r}/{v.denominator}"' if e else f'{r}/{v.denominator}"'


def _medida(m, v: Fraction, conf: float, nota: str) -> dict:
    return {"tipo": "medida_pulg", "original": m.group(0).strip(), "valor": _texto_pulg(v),
            "decimal": round(float(v), 4), "inicio": m.start(), "fin": m.end(),
            "confianza": conf, "nota": nota, "revisar": conf < 0.5}


def listar() -> list[str]:
    return sorted(p.name for p in CARPETA_RUBROS.iterdir() if (p / "rubro.toml").exists() and not p.name.startswith("_"))

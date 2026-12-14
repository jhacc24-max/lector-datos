"""Plantillas por tipo de documento: de texto a campos y filas con confianza, sin IA.

Cada plantilla es un TOML en plantillas/<nombre>.toml con:
  [[campo]]  nombre, regex (grupo 1 = valor), tipo, requerido
  [filas]    regex con grupos con nombre, una fila por línea
  [validar]  reglas de cuadre (cantidad x precio = parcial, suma = subtotal, IGV)
"""
from __future__ import annotations

import re
import tomllib
from datetime import date
from pathlib import Path

from .resultado import Campo, Resultado
from .seguridad import nombre_simple, ruta_dentro

CARPETA = Path(__file__).resolve().parent.parent / "plantillas"
NUMEROS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
           "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15,
           "veinte": 20, "media": 0.5, "medio": 0.5, "docena": 12, "una docena": 12}
MESES = {m: i for i, m in enumerate(["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"], 1)}


def cargar(nombre: str) -> dict:
    if not nombre_simple(nombre):
        raise ValueError(f"Nombre de plantilla no válido: {nombre!r}")
    cfg = tomllib.loads(ruta_dentro(CARPETA, f"{nombre}.toml").read_text(encoding="utf-8"))
    for c in cfg.get("campo", []):
        c["_re"] = re.compile(c["regex"], re.I | re.M)
    if "filas" in cfg:
        cfg["filas"]["_re"] = re.compile(cfg["filas"]["regex"], re.I | re.M)
    return cfg


def listar() -> list[str]:
    return sorted(p.stem for p in CARPETA.glob("*.toml"))


# ---------------- conversión de tipos ----------------
def numero(s: str) -> float | None:
    """'1,234.50' '1.234,50' '1234,5' 'S/ 12.00' -> float."""
    if s is None:
        return None
    t = re.sub(r"[^\d,.\-]", "", str(s).strip())
    if not t or not re.search(r"\d", t):
        return None
    if "," in t and "." in t:
        t = t.replace(",", "") if t.rfind(".") > t.rfind(",") else t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".") if re.search(r",\d{1,2}$", t) else t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def palabras_a_numeros(texto: str) -> str:
    """'dos kilos' -> '2 kilos' (para audios y chats)."""
    for p in sorted(NUMEROS, key=len, reverse=True):
        texto = re.sub(rf"(?<!\w){p}(?!\w)", str(NUMEROS[p]), texto, flags=re.I)
    return texto


def ruc_valido(ruc: str) -> bool:
    """Dígito verificador del RUC peruano (módulo 11)."""
    if not re.fullmatch(r"(10|15|17|20)\d{9}", ruc):
        return False
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    r = 11 - sum(int(d) * p for d, p in zip(ruc[:10], pesos)) % 11
    return int(ruc[10]) == (r if r < 10 else r - 10)


def fecha(s: str) -> str | None:
    s = s.strip().lower()
    m = re.match(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)
    if m:
        d, mth, a = map(int, m.groups())
    else:
        m = re.match(r"(\d{1,2})\s*(?:de\s*)?([a-zé]{3})[a-zé]*\.?\s*(?:de(?:l)?\s*)?(\d{2,4})", s)
        if not m or m.group(2)[:3] not in MESES:
            return None
        d, mth, a = int(m.group(1)), MESES[m.group(2)[:3]], int(m.group(3))
    a = a + 2000 if a < 100 else a
    try:
        return date(a, mth, d).isoformat()
    except ValueError:
        return None


def convertir(valor: str, tipo: str) -> tuple[object, float, str]:
    """Devuelve (valor, confianza, nota)."""
    v = valor.strip()
    if tipo in ("dinero", "numero"):
        n = numero(v)
        return (round(n, 2) if n is not None else v), (1.0 if n is not None else 0.2), ""
    if tipo == "entero":
        return (int(v) if v.isdigit() else v), (1.0 if v.isdigit() else 0.3), ""
    if tipo == "fecha":
        f = fecha(v)
        return (f or v), (1.0 if f else 0.3), ("" if f else "fecha no reconocida")
    if tipo == "ruc":
        r = re.sub(r"\D", "", v)
        ok = ruc_valido(r)
        return r, (1.0 if ok else 0.4), ("" if ok else "dígito verificador no cuadra")
    return re.sub(r"\s+", " ", v), 1.0, ""


# ---------------- aplicar ----------------
def aplicar(res: Resultado, cfg: dict, rubro=None, base_conf: float = 1.0) -> Resultado:
    texto = res.texto
    if cfg.get("meta", {}).get("palabras_a_numeros"):
        texto = palabras_a_numeros(texto)
    if rubro is not None:
        texto = rubro.aplicar_sinonimos(texto)
    for c in cfg.get("campo", []):
        m = c["_re"].search(texto)
        if not m:
            if c.get("requerido"):
                res.campos[c["nombre"]] = Campo(None, 0.0, "", revisar=True)
                res.problema("ERROR", "falta_campo", f"No se encontró {c['nombre']}")
            continue
        val, conf, nota = convertir(m.group(1), c.get("tipo", "texto"))
        conf = round(conf * base_conf, 3)
        res.campos[c["nombre"]] = Campo(val, conf, m.group(0).strip()[:120], revisar=conf < 0.6)
        if nota:
            res.problema("AVISO", f"{c['nombre']}_dudoso", f"{c['nombre']}: {nota}")
    f = cfg.get("filas")
    if f:
        tipos = f.get("tipos", {})
        if f.get("modo") == "trozos":
            # Pedidos hablados o de chat: se corta por comas / "y" y cada trozo que empieza con cantidad es una fila.
            campos_re = [c["_re"] for c in cfg.get("campo", [])]
            trozos = [t.strip() for t in re.split(f.get("separador", r",|;|\.\s|\by\b"), texto) if t and t.strip()]
            coincidencias = []
            for t in trozos:
                if any(r.match(t) or r.search(t) and r.search(t).start() == 0 for r in campos_re):
                    continue
                for r in campos_re:          # quita del trozo la dirección u hora pegadas al final
                    mm = r.search(t)
                    if mm:
                        t = t[:mm.start()].strip()
                m = f["_re"].search(t)
                if m:
                    coincidencias.append(m)
        else:
            coincidencias = list(f["_re"].finditer(texto))
        for m in coincidencias:
            fila = {}
            for k, v in m.groupdict().items():
                if v is None:
                    continue
                val, conf, _ = convertir(v, tipos.get(k, "texto"))
                fila[k] = Campo(val, round(conf * base_conf, 3), revisar=conf * base_conf < 0.6)
            if rubro is not None and "descripcion" in fila:
                ents = rubro.entidades(str(fila["descripcion"].valor))
                if ents:
                    fila["medidas"] = Campo([e["valor"] for e in ents], min(e["confianza"] for e in ents),
                                            "; ".join(e["nota"] for e in ents if e.get("nota")),
                                            revisar=any(e.get("revisar") for e in ents))
            res.filas.append(fila)
    _validar(res, cfg.get("validar", {}))
    return res


def _validar(res: Resultado, v: dict) -> None:
    tol = v.get("tolerancia", 0.06)
    if v.get("cantidad_por_precio"):
        for i, f in enumerate(res.filas, 1):
            c, p, t = (f.get(k) for k in ("cantidad", "precio", "parcial"))
            if all(isinstance(x and x.valor, (int, float)) for x in (c, p, t)):
                if abs(c.valor * p.valor - t.valor) > max(tol, t.valor * 0.005):
                    res.problema("AVISO", "fila_no_cuadra", f"Fila {i}: {c.valor} x {p.valor} ≠ {t.valor}")
                    t.revisar = True
                else:
                    for x in (c, p, t):
                        x.confianza = min(1.0, round(x.confianza + 0.1, 3))  # cuadrar sube la confianza
    def val(k):
        c = res.campos.get(k)
        return c.valor if c and isinstance(c.valor, (int, float)) else None
    if v.get("suma_filas") and res.filas:
        suma = round(sum(f["parcial"].valor for f in res.filas
                         if "parcial" in f and isinstance(f["parcial"].valor, (int, float))), 2)
        obj = val(v["suma_filas"])
        if obj is not None and abs(suma - obj) > tol:
            res.problema("AVISO", "suma_no_cuadra", f"Suma de filas {suma} ≠ {v['suma_filas']} {obj}")
            res.campos[v["suma_filas"]].revisar = True
    if v.get("igv") and None not in (val("subtotal"), val("igv"), val("total")):
        if abs(val("subtotal") * v["igv"] - val("igv")) > tol or abs(val("subtotal") + val("igv") - val("total")) > tol:
            res.problema("AVISO", "igv_no_cuadra", "Subtotal + IGV no da el total")
            res.campos["total"].revisar = True

"""Facturas y boletas de proveedor leídas por posición (no solo por texto).

Por qué existe: en una foto de factura las columnas se leen como cajas sueltas. Unir todo en
texto y buscar con regex pierde las filas. Aquí se usan las cajas del OCR:

* formato "columnas" (factura con tabla UBIC/CODIGO/CANT/UNID/DESCRIPCION | LOTE/VCTO/PRECIO/SUBTOT):
  el bloque izquierdo y el derecho se leen por separado y se emparejan por orden. Muchas
  impresoras corren el bloque derecho una fila hacia abajo, así que emparejar por altura falla.
  El emparejamiento se elige con la cuenta cantidad x precio = subtotal.
* formato "dos_lineas" (boletas de ticket): una línea con la descripción y debajo la línea
  de números (ubicación o laboratorio, cantidad, unidad, lote, precio, descuento, total).

Siempre se revisa: cantidad x precio = subtotal por línea, suma de líneas = total,
gravado + IGV = total, y el total escrito en palabras ("TRESCIENTOS ... y 18/100 SOLES").
Lo que no cuadra no se adivina: se marca para revisar.
"""
from __future__ import annotations

import math
import re
import statistics
import unicodedata

from .plantillas import fecha as a_fecha, ruc_valido
from .resultado import Campo, Resultado

DEC = r"\d{1,3}(?:,\d{3})*[.,]\d{2,3}"
UNIDADES = ["SOBx2", "SOBX2", "SOBx", "SOB", "SACH", "TAB", "CAP", "COMP", "COM", "FCO", "AMP", "CAJA", "CJA",
            "TUBO", "TUB", "UND", "UNI", "UNID", "PQTE", "PQT", "POTE", "BLS", "GAL", "LT", "KG", "AMPOLLA", "OVU",
            "SUP", "JBE", "SOBRE", "DOC"]
UNIDAD_CANON = {"SOBX2": "SOBx2", "SOBX": "SOBx2", "SOBx": "SOBx2", "CJA": "CAJA", "TUB": "TUBO", "UNI": "UND",
                "UNID": "UND", "COM": "COMP", "PQT": "PQTE", "SOBRE": "SOB", "AMPOLLA": "AMP",
                # confusiones del OCR en la columna de unidad
                "ECO": "FCO", "FC0": "FCO", "EC0": "FCO", "JAB": "TAB", "TA8": "TAB", "CAJ": "CAJA", "GAJA": "CAJA",
                "CAP.": "CAP", "UNO": "UND", "SACHE": "SACH", "SACHET": "SACH"}
MARCAS = "√✓✔✗✘"
UNIDADES_PAL = {"cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
                "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14,
                "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
                "veintiun": 21, "veintiuno": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24,
                "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
                "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
                "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200, "trescientos": 300,
                "cuatrocientos": 400, "quinientos": 500, "seiscientos": 600, "setecientos": 700,
                "ochocientos": 800, "novecientos": 900}
# formas pegadas o con errores frecuentes en comprobantes ("CUARENTIOCHO", "SESENTIDOS", "DOSCIENTOS")
PEGADAS = {"cuarenti": "cuarenta y ", "treinti": "treinta y ", "cincuenti": "cincuenta y ", "sesenti": "sesenta y ",
           "setenti": "setenta y ", "ochenti": "ochenta y ", "noventi": "noventa y ", "doscientos": "doscientos",
           "docientos": "doscientos"}


def _sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def num(s: str | None) -> float | None:
    if not s:
        return None
    s = s.strip().replace("O", "0").replace("o", "0")
    if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", s):
        s = s.replace(",", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def palabras_a_monto(texto: str) -> float | None:
    """'TRESCIENTOS OCHENTA Y SIETE y 18/100 SOLES' -> 387.18 (toma solo las palabras de número
    que van justo antes de 'y NN/100', así no le estorba otro texto en la misma fila)."""
    t = _sin_tildes(texto).lower()
    ms = list(re.finditer(r"(\d{1,2})\s*/\s*100", t))
    if not ms:
        return None
    m = ms[-1]
    antes = t[:m.start()]
    for k, v in PEGADAS.items():
        antes = antes.replace(k, v)
    antes = re.sub(r"(nta)y\b", r"\1 y", antes)            # "OCHENTAY" -> "ochenta y"
    palabras = re.findall(r"[a-z]+", antes)
    while palabras and palabras[-1] in ("y", "con"):
        palabras.pop()
    tomadas = []
    for w in reversed(palabras):
        if w in UNIDADES_PAL or w in ("y", "mil"):
            tomadas.append(w)
        else:
            break
    tomadas.reverse()
    while tomadas and tomadas[0] == "y":
        tomadas.pop(0)
    if not tomadas:
        return None
    total, actual = 0, 0
    for w in tomadas:
        if w == "y":
            continue
        if w == "mil":
            total += (actual or 1) * 1000
            actual = 0
        else:
            actual += UNIDADES_PAL[w]
    return round(total + actual + int(m.group(1)) / 100, 2)


def limpiar_desc(s: str) -> str:
    s = s.strip().strip(MARCAS).strip()
    s = re.sub(rf"\s*[{MARCAS}]+\s*$", "", s)
    s = re.sub(r"\s+[/\\]$", "", s)                       # visto a mano leído como "/"
    s = re.sub(r"(?<=\d)O+(?=\d|O|und|ml|mg|g\b|AMP|CAP|TAB)", lambda m: "0" * len(m.group()), s)  # 1O0, 5OOmg
    s = re.sub(r"([x×]\s?\d*)O(?=\d|\s|und|ml|$)", lambda m: m.group(1) + "0", s)
    s = re.sub(r"(?<=\d)mI\b", "ml", s)                  # 60mI -> 60ml
    s = s.replace("×", "x")
    return re.sub(r"\s{2,}", " ", s).strip()


def unidad_canon(u: str) -> str:
    u = u.strip().rstrip(".")
    return UNIDAD_CANON.get(u, UNIDAD_CANON.get(u.upper(), u.upper() if u.upper() != "SOBX2" else "SOBx2"))


def presentacion(desc: str) -> dict:
    """Separa lo que sirve para comparar con la base: concentración, forma, contenido, laboratorio."""
    d = desc.upper()
    lab = None
    m = re.search(r"\s-\s*([A-Z][A-Z .&]+?)(?:\s*\(.*\))?$", d)
    if m and not re.search(r"\d", m.group(1)):
        lab = m.group(1).strip()
    conc = re.findall(r"\d+(?:[.,]\d+)?\s?(?:MG|MCG|G|GR|ML|UI|%)(?:/\d*(?:[.,]\d+)?\s?(?:ML|G))?", d)
    cont = re.search(r"X\s?(\d+(?:[.,]\d+)?)\s?(UND|TAB|CAP|COMP|AMP|SOBRES?|SOB|ML|GR?|MONODOSIS|SACHETS)?", d)
    base = re.split(r"\s\d|\sX\s|\s-\s", d, maxsplit=1)[0].strip()
    return {"nombre_base": base, "concentracion": [c.replace(" ", "") for c in conc],
            "contenido": (cont.group(1) + (" " + cont.group(2) if cont.group(2) else "")) if cont else None,
            "laboratorio": lab}


# ------------------------------------------------------------------ geometría
class Caja:
    __slots__ = ("t", "c", "x0", "y0", "x1", "y1", "yc", "xc", "ym", "ang")

    def __init__(self, l, pend: float):
        self.t, self.c = l.texto.strip(), l.confianza
        self.x0, self.y0, self.x1, self.y1 = l.caja
        self.xc = (self.x0 + self.x1) / 2
        self.ym = (self.y0 + self.y1) / 2                    # altura real del centro
        self.ang = getattr(l, "angulo", 0.0) if abs(getattr(l, "angulo", 0.0)) < 0.25 else 0.0
        self.yc = self.ym - pend * self.xc                   # altura corregida por inclinación de la foto

    def y_izq(self) -> float:
        return self.ym - math.tan(self.ang) * (self.x1 - self.x0) / 2

    def y_der(self) -> float:
        return self.ym + math.tan(self.ang) * (self.x1 - self.x0) / 2


def _siguiente(c: Caja, cajas: list[Caja], alto: float, hueco: float = 260) -> Caja | None:
    """La caja que sigue a la derecha en la misma fila: se compara el borde derecho de una con el
    borde izquierdo de la otra, así la foto inclinada o curvada no mezcla filas."""
    cand = [o for o in cajas if o is not c and c.x1 - 20 < o.x0 < c.x1 + hueco and abs(o.y_izq() - c.y_der()) < alto * 0.5]
    return min(cand, key=lambda o: abs(o.y_izq() - c.y_der()) + 0.04 * (o.x0 - c.x1)) if cand else None


def _anterior(c: Caja, cajas: list[Caja], alto: float, hueco: float = 200) -> Caja | None:
    cand = [o for o in cajas if o is not c and c.x0 - hueco < o.x1 < c.x0 + 20 and abs(o.y_der() - c.y_izq()) < alto * 0.5]
    return min(cand, key=lambda o: abs(o.y_der() - c.y_izq()) + 0.04 * (c.x0 - o.x1)) if cand else None


def _cajas(lineas) -> list[Caja]:
    angs = [l.angulo for l in lineas if (l.caja[2] - l.caja[0]) > 150 and abs(getattr(l, "angulo", 0)) < 0.2]
    pend = math.tan(statistics.median(angs)) if angs else 0.0
    return [Caja(l, pend) for l in lineas if l.texto.strip()]


def _filas(cajas: list[Caja], tol: float | None = None) -> list[list[Caja]]:
    if not cajas:
        return []
    alto = statistics.median([c.y1 - c.y0 for c in cajas])
    tol = tol or alto * 0.55
    filas: list[list[Caja]] = []
    for c in sorted(cajas, key=lambda c: c.yc):
        if filas and abs(c.yc - statistics.mean(x.yc for x in filas[-1])) < tol:
            filas[-1].append(c)
        else:
            filas.append([c])
    return [sorted(f, key=lambda c: c.x0) for f in filas]


def _texto(fila: list[Caja]) -> str:
    return " ".join(c.t for c in fila)


def _conf(fila: list[Caja]) -> float:
    return round(min(c.c for c in fila), 3) if fila else 0.0


# ------------------------------------------------------------------ cabecera
def cabecera(cajas: list[Caja]) -> dict:
    filas = _filas(cajas)
    textos = [_texto(f) for f in filas]
    todo = "\n".join(textos)
    out: dict = {}
    # comprobante: F004-1466499 / B012 - 178614 / Nro. :B002 - 00452544
    comp = None
    for i, t in enumerate(textos):
        t2 = t.replace("O", "0").replace("N°", " ")
        m = re.search(r"\b([FB][A-Z0-9]\d{2})\s*[-–]?\s*(\d{5,8})\b", t2) or \
            re.search(r"(?:N\s*[°º]|Nro\.?\s*:?)\s*([FB][A-Z0-9]\d{2})\b\D{0,25}?(\d{6,8})\b", t.replace("O", "0"))
        if m:
            comp = (m.group(1), m.group(2), i)
            break
    if comp:
        out["serie"], out["numero"] = comp[0], comp[1]
        out["tipo"] = "factura" if comp[0].startswith("F") else "boleta"
    # RUC emisor: el RUC válido que empieza con 20 o 10 más cercano a la fila del número de comprobante
    rucs = []
    for i, t in enumerate(textos):
        for m in re.finditer(r"(?<!\d)(\d{11})(?!\d)", t.replace(" ", "")):
            if ruc_valido(m.group(1)):
                rucs.append((i, m.group(1), t))
    if rucs:
        ref = comp[2] if comp else 0
        # el del cliente suele ir con "R.U.C.:" en el bloque del cliente; el del emisor con "R.U.C.N°" o "RUC:"
        emisor = [r for r in rucs if re.search(r"R\.?U\.?C\.?\s*N|RUC\s*:", r[2], re.I) and not re.search(r"^\s*R\.U\.C\.:", r[2])]
        cand = emisor or rucs
        best = min(cand, key=lambda r: abs(r[0] - ref))
        out["ruc_emisor"] = best[1]
        otros = [r[1] for r in rucs if r[1] != best[1] and r[1].startswith(("10", "20")) and abs(r[0] - ref) < 15]
        if otros:
            out["ruc_cliente"] = otros[0]
        lejos = [r[1] for r in rucs if abs(r[0] - ref) >= 15]
        if lejos:
            out["_rucs_lejanos"] = lejos
    # razón social del emisor: la línea con S.A.C./SA/E.I.R.L. más cercana arriba
    for t in textos[:12]:
        m = re.search(r"([A-Z&][A-Z&.\s]{3,}?\s(?:S\.?A\.?C\.?|S\.?A\.?|E\.?I\.?R\.?L\.?))(?=\s|$|-)", t)
        if m and "RUC" not in m.group(1):
            out["emisor"] = m.group(1).strip()
            break
    m = re.search(r"FECHA\s*(?:DE\s*)?EMISI[OÓ]N\s*:?[^\n]*?(\d{1,2}/\d{1,2}/\d{2,4})", todo, re.I) or \
        re.search(r"(?:^|\n)\S{0,3}echa\s*:?\s*(\d{1,2}/\d{1,2}/\d{2,4})", todo, re.I)
    if not m:  # etiqueta y valor en filas distintas (foto inclinada)
        for i, t in enumerate(textos):
            if re.search(r"FECHA\s*DE\s*EMISI", t, re.I):
                for t2 in textos[max(0, i - 2): i + 3]:
                    m = re.search(r"(?<![\d/])(\d{1,2}/\d{1,2}/\d{2,4})(?![\d/])", t2)
                    if m:
                        break
                break
    if m:
        out["fecha"] = a_fecha(m.group(1))
    m = re.search(r"MONEDA\s*:?\s*([A-Z]+)", todo)
    out["moneda"] = "PEN" if (not m or m.group(1).startswith("SOL")) else m.group(1)
    return out


def totales(cajas: list[Caja]) -> dict:
    filas = _filas(cajas)
    out: dict = {}
    for f in filas:
        t = _texto(f)
        nums = re.findall(DEC, t)
        if not nums:
            continue
        if re.search(r"GRAVAD", t, re.I):
            k = "gravado"
        elif re.search(r"EXONER|INAFECT|GRATUIT|ICBPER|CBPER|RETENCI", t, re.I):
            continue
        elif re.search(r"DESCUENTO", t, re.I):
            k = "descuento"
        elif re.search(r"I\.?\s*G\.?\s*V\b|\bG?V\s*18\s*%", t, re.I):
            k = "igv"
        elif re.search(r"IMPORTE\s*TOTAL|mporte\s*a\s*Pagar|(?:^|\s)\S?OTAL\b", t, re.I):
            k = "total"
        else:
            continue
        if k not in out:
            out[k] = num(nums[-1])
    lineas = [_texto(f) for f in filas]
    for i, t in enumerate(lineas):
        if re.search(r"\d{1,2}\s*/\s*100", t):
            v = palabras_a_monto(t)
            if v is None and i:                      # el monto en letras partido en dos renglones
                v = palabras_a_monto(lineas[i - 1] + " " + re.sub(r"^\D{0,2}(?=\d/100)", "0", t))
            if v is not None:
                out["total_en_letras"] = v
                break
    return out


# ------------------------------------------------------------------ filas: formato columnas
RX_IZQ = re.compile(
    rf"^(?:(?P<ubic>[A-Z]{{1,3}}\d?\s\d{{2}}(?=\s)|[A-Z]{{1,4}}\d{{2}}|[A-Z]{{2,4}}\d)\s+)?(?P<codigo>\d{{5,8}})\s+(?P<cant>\d+[.,]\d{{2}})\s*"
    rf"(?P<unid>{'|'.join(sorted(UNIDADES, key=len, reverse=True))})\.?\s*(?P<desc>.+)$", re.I)
RX_DER = re.compile(rf"^(?P<lote>\S+)?\s*(?P<vcto>\d{{2}}\s*-\s*\d{{4}})\s+(?P<precio>{DEC})(?:\s+(?P<subtot>{DEC}))?")


def _columnas(cajas: list[Caja]) -> tuple[list[dict], list[str]] | None:
    hdr_lote = next((c for c in cajas if re.fullmatch(r"LOTE", c.t, re.I)), None)
    hdr_desc = next((c for c in cajas if re.search(r"DESCRIPCI", c.t, re.I)), None)
    if not hdr_lote and not hdr_desc:
        return None
    notas = []
    y_ini = min(c.yc for c in (hdr_lote, hdr_desc) if c) - 5
    pie = [c for c in cajas if re.search(r"TOTAL\s*GRAVADO|SIRVASE|/100\s*SOLES", c.t, re.I) and c.yc > y_ini]
    y_fin = min(c.yc for c in pie) if pie else 1e9
    corte = (hdr_lote.x0 - 25) if hdr_lote else None
    if corte is None:  # foto sin columna de lote visible
        corte = max((c.x1 for c in cajas if c.yc > y_ini and RX_IZQ.match(c.t)), default=1e9) + 10
    cuerpo = [c for c in cajas if y_ini < c.yc < y_fin and not re.fullmatch(r"(LOTE|VCTO|PRECIO|SUBTOT\w*|DESCRIPCION|UNID|UBIC.*)", c.t, re.I)]
    izq = [c for c in cuerpo if c.xc < corte]
    der = [c for c in cuerpo if c.xc >= corte]
    alto = statistics.median([c.y1 - c.y0 for c in cuerpo]) if cuerpo else 20
    filas_i = _filas_izq(izq, alto)
    filas_d = _filas_der(der, alto)
    if not filas_i and not filas_d:
        return None
    items = _emparejar(filas_i, filas_d, notas)
    return items, notas


RX_UNID = re.compile(rf"^({'|'.join(sorted(set(UNIDADES) | set(UNIDAD_CANON), key=len, reverse=True))})\.?(?=[A-Z0-9(]|\s|$)\s*(.*)$", re.I)


def _filas_izq(izq: list[Caja], alto: float) -> list[dict]:
    """Una fila por cada código de proveedor (columna CODIGO): se sigue la fila caja por caja."""
    filas = []
    for cod in sorted((c for c in izq if re.fullmatch(r"\d{5,8}", c.t)), key=lambda c: c.ym):
        ubic = _anterior(cod, izq, alto)
        cant = _siguiente(cod, izq, alto, 120)
        if not cant or not re.match(r"\d+[.,]\d{2}", cant.t):
            continue
        sig = _siguiente(cant, izq, alto)
        unidad, desc, conf = None, None, [cod.c, cant.c]
        if sig:
            m = RX_UNID.match(sig.t)
            if m and m.group(2):            # unidad pegada a la descripción: "SOBx2PANADOL ..."
                unidad, desc = m.group(1), m.group(2)
            elif m or len(sig.t) <= 5:
                unidad = sig.t
                d = _siguiente(sig, izq, alto, 80)
                desc = d.t if d else None
                conf += [sig.c] + ([d.c] if d else [])
            else:
                desc = sig.t
            conf.append(sig.c)
        filas.append({"ubicacion": ubic.t.replace(" ", "") if ubic and re.fullmatch(r"[A-Z]{1,4}\d?\s?\d{1,2}", ubic.t) else None,
                      "codigo_proveedor": cod.t, "cantidad": num(re.match(r"\d+[.,]\d{2}", cant.t).group(0)),
                      "unidad": unidad_canon(unidad) if unidad else None,
                      "descripcion": limpiar_desc(desc) if desc else None, "_conf": round(min(conf), 3), "_y": cod.ym})
    return filas


def _filas_der(der: list[Caja], alto: float) -> list[dict]:
    """Una fila por cada vencimiento (MM-AAAA): lote a la izquierda, precio y subtotal a la derecha."""
    filas = []
    for v in sorted((c for c in der if re.fullmatch(r"\d{2}\s*-\s*\d{4}", c.t)), key=lambda c: c.ym):
        lote = _anterior(v, der, alto, 120)
        pre = _siguiente(v, der, alto, 200)
        sub = _siguiente(pre, der, alto, 150) if pre else None
        precio = num(pre.t) if pre and re.fullmatch(DEC, pre.t) else None
        subtot = num(sub.t) if sub and re.fullmatch(DEC, sub.t) else None
        filas.append({"lote": lote.t if lote else None, "vencimiento": _vcto(v.t), "precio": precio,
                      "subtotal": subtot, "_conf": round(min(x.c for x in (v, lote, pre, sub) if x), 3)})
    return filas


def _vcto(s: str) -> str:
    mm, aa = re.split(r"\s*-\s*", s.strip())
    return f"{aa}-{mm}"


def _cuadra(i: dict, d: dict) -> bool:
    if i.get("cantidad") is None or d.get("precio") is None or d.get("subtotal") is None:
        return False
    return abs(i["cantidad"] * d["precio"] - d["subtotal"]) <= 0.015


def _emparejar(izq: list[dict], der: list[dict], notas: list[str]) -> list[dict]:
    """Prueba desplazamientos y se queda con el que más filas hace cuadrar (cantidad x precio = subtotal)."""
    if not izq:
        notas.append("Solo se ve la parte derecha de la tabla (lote, precio, subtotal): falta la descripción")
        return [{**d, "descripcion": None, "cantidad": None} for d in der]
    mejor, mejor_k = -1, 0
    for k in range(-2, 3):
        pts = sum(_cuadra(izq[i], der[i + k]) for i in range(len(izq)) if 0 <= i + k < len(der))
        if pts > mejor or (pts == mejor and abs(k) < abs(mejor_k)):
            mejor, mejor_k = pts, k
    if mejor_k:
        notas.append(f"El bloque de precios está corrido {mejor_k:+d} fila(s): se emparejó por orden y por la cuenta")
    if len(izq) != len(der):
        notas.append(f"{len(izq)} filas de productos y {len(der)} filas de precios: revisar las que no cuadran")
    items = []
    for i, it in enumerate(izq):
        it.pop("_y", None)
        d = der[i + mejor_k] if 0 <= i + mejor_k < len(der) else {}
        items.append({**it, **{k: v for k, v in d.items() if k != "_conf"},
                      "_conf": min(it.get("_conf", 1), d.get("_conf", 0) if d else 0)})
    return items


# ------------------------------------------------------------------ filas: formato dos líneas (tickets)
RX_NUM_LINEA = re.compile(
    rf"^(?P<pre>[A-Z]{{2,5}}\d{{0,2}})?\s*(?P<cant>\d+[.,]\d{{2}})\s*(?P<unid>[A-Za-z]{{2,5}}(?:x2?)?)\.?\s*(?P<medio>.*?)\s*"
    rf"(?P<precio>{DEC})(?:\s+(?P<dscto>{DEC}))?\s+(?P<total>{DEC})\s*\S?$")


RX_SOLO_TOTAL = re.compile(
    rf"^(?P<pre>[A-Z]{{2,5}}\d{{0,2}})?\s*(?P<cant>\d+[.,]\d{{2}})\s*(?P<unid>[A-Za-z]{{2,5}}(?:x2?)?)\.?\s+(?P<lote>\S+)\s+(?P<total>{DEC})\s*\S?$")


def _dos_lineas(cajas: list[Caja]) -> tuple[list[dict], list[str]] | None:
    filas = _filas(cajas)
    textos = [_texto(f) for f in filas]
    ini = next((i for i, t in enumerate(textos) if re.search(r"DESCRIPCI|rt[ií]culo|PRECIO", t, re.I)), None)
    if ini is None:
        return None
    items, desc, notas = [], [], []
    for f, t in zip(filas[ini + 1:], textos[ini + 1:]):
        if re.search(r"OP\.?\s*GRAVAD|\bOTAL\b|^\S?OTAL|Exonerad", t, re.I):
            break
        if re.search(r"UBIC|CANT|UNID|LOTE|Lab\s+Cant", t, re.I) and not re.search(DEC, t):
            continue
        m = RX_NUM_LINEA.match(t.replace(" .", "."))
        solo_total = None if m else RX_SOLO_TOTAL.match(t.replace(" .", "."))
        if solo_total:
            g = solo_total.groupdict()
            cant, tot_ = num(g["cant"]), num(g["total"])
            items.append({"ubicacion": g["pre"] if g["pre"] and re.fullmatch(r"[A-Z]{2}\d{2}", g["pre"]) else None,
                          "cantidad": cant, "unidad": unidad_canon(g["unid"]), "lote": g["lote"],
                          "precio": round(tot_ / cant, 4) if cant else None, "subtotal": tot_,
                          "descripcion": limpiar_desc(" ".join(desc)) or None, "_conf": 0.4,
                          "_nota": "precio no legible (tachado o borroso): calculado como total / cantidad"})
            desc = []
            continue
        if m:
            medio = m.group("medio").strip()
            pre = m.group("pre")
            it = {"cantidad": num(m.group("cant")), "unidad": unidad_canon(m.group("unid")),
                  "precio": num(m.group("precio")), "descuento": num(m.group("dscto")),
                  "subtotal": num(m.group("total")), "descripcion": limpiar_desc(" ".join(desc)) or None,
                  "_conf": _conf(f)}
            if pre and re.fullmatch(r"[A-Z]{2}\d{2}", pre):
                it["ubicacion"] = pre
            elif pre:
                it["laboratorio_codigo"] = pre
            if medio:
                it["lote"] = medio.split()[0]
            items.append(it)
            desc = []
        else:
            if re.search(r"[A-Za-z]{3}", t):
                desc.append(t)
    return (items, notas) if items else None


# ------------------------------------------------------------------ principal
def extraer(lineas, res: Resultado, rubro=None) -> Resultado:
    cajas = _cajas(lineas)
    cab = cabecera(cajas)
    tot = totales(cajas)
    leido = _columnas(cajas)
    formato = "columnas"
    if not leido or (leido and not any(i.get("descripcion") for i in leido[0])):
        alt = _dos_lineas(cajas)
        if alt:
            leido, formato = alt, "dos_lineas"
    items, notas = leido if leido else ([], [])
    for k, v in cab.items():
        if not k.startswith("_"):
            res.campos[k] = Campo(v, 0.9, "cabecera")
    if cab.get("_rucs_lejanos"):
        res.problema("INFO", "ruc_ajeno", f"Se ignoraron RUC lejos del comprobante (otro papel en la foto): {cab['_rucs_lejanos']}")
    for k, v in tot.items():
        res.campos[k] = Campo(v, 0.9, "totales")
    res.campos["formato"] = Campo(formato, 1.0, "regla")
    for n in notas:
        res.problema("AVISO", "tabla", n)
    for it in items:
        conf = it.pop("_conf", 0.9)
        nota = it.pop("_nota", None)
        if nota:
            res.problema("AVISO", "precio_ilegible", f"{it.get('descripcion')}: {nota}")
        fila = {}
        for k, v in it.items():
            fila[k] = Campo(v, conf, formato)
        if nota:
            fila["precio"].revisar = True
        cant, pre, sub = it.get("cantidad"), it.get("precio"), it.get("subtotal")
        if sub is None and cant is not None and pre is not None:
            fila["subtotal"] = Campo(round(cant * pre, 2), 0.5, "calculado: cantidad x precio (no se ve en la foto)", revisar=True)
        elif cant is not None and pre is not None and sub is not None:
            esperado = cant * pre - (it.get("descuento") or 0)
            if abs(esperado - sub) > 0.015:
                fila["subtotal"].revisar = True
                res.problema("AVISO", "linea_no_cuadra", f"{it.get('descripcion')}: {cant} x {pre} = {esperado:.2f} y dice {sub}")
        if not it.get("descripcion"):
            fila.setdefault("descripcion", Campo(None, 0, formato)).revisar = True
        if it.get("descripcion"):
            fila["presentacion"] = Campo(presentacion(it["descripcion"]), conf, "regla")
        res.filas.append(fila)
    _validar(res)
    return res


def _validar(res: Resultado) -> None:
    c = {k: v.valor for k, v in res.campos.items()}
    subs = [f["subtotal"].valor for f in res.filas if f.get("subtotal") and f["subtotal"].valor is not None]
    suma = round(sum(subs), 2) if subs else None
    if suma is not None:
        res.campos["suma_lineas"] = Campo(suma, 1.0, "calculado")
    total = c.get("total")
    letras = c.get("total_en_letras")
    if total is None and letras is not None:
        res.campos["total"] = Campo(letras, 0.8, "tomado del total en letras", revisar=True)
        total = letras
    gr, igv = c.get("gravado"), c.get("igv")
    fuentes = {"suma de líneas": suma, "gravado + IGV": (gr + igv) if gr is not None and igv is not None else None,
               "gravado x 1.18": round(gr * 1.18, 2) if gr is not None else None, "total en letras": letras}
    acuerdan = [k for k, v in fuentes.items() if v is not None and total is not None and abs(v - total) <= 0.02]
    if total is not None:
        res.campos["total_confirmado_por"] = Campo(acuerdan, 1.0, "calculado")
        if len(acuerdan) < 2:
            res.campos["total"].revisar = True
            res.problema("AVISO", "total_sin_confirmar", f"Total {total}: solo lo confirma {acuerdan or 'nada'}; fuentes {fuentes}")
    if total is not None and letras is not None and abs(total - letras) > 0.009:
        nivel = "INFO" if len(acuerdan) >= 2 else "AVISO"
        res.problema(nivel, "total_vs_letras", f"Total {total} y en letras {letras}" + (" (las letras se ven cortadas o mal leídas; el total lo confirman otras cuentas)" if nivel == "INFO" else ""))
    if gr is not None and igv is not None and total is not None and abs(gr + igv - total) > 0.015:
        res.problema("AVISO", "igv_no_cuadra", f"gravado {gr} + IGV {igv} != total {total}")
    if suma is not None and total is not None:
        if abs(suma - total) > 0.02:
            res.campos["suma_lineas"].revisar = True
            res.problema("AVISO", "suma_no_cuadra", f"Suma de líneas {suma} y total {total} (diferencia {round(total - suma, 2)})")
    if "ruc_emisor" not in res.campos:
        res.problema("ERROR", "sin_ruc", "No se encontró el RUC del proveedor")
    if "numero" not in res.campos:
        res.problema("ERROR", "sin_numero", "No se encontró la serie y número del comprobante")
    if not res.filas:
        res.problema("ERROR", "sin_filas", "No se encontraron líneas de productos")

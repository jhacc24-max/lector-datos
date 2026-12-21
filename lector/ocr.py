"""OCR de fotos y PDF escaneados.

Motor por defecto: RapidOCR (modelos PaddleOCR en ONNX, CPU, Apache-2.0).
Devuelve líneas con caja y confianza, y las posiciones donde hay huecos entre cajas
(eso es lo que separa "1  1/4" de "11/4").
"""
from __future__ import annotations

import math
from dataclasses import dataclass

_motor = None


@dataclass
class Linea:
    texto: str
    confianza: float
    caja: tuple[float, float, float, float]   # x0, y0, x1, y1
    angulo: float = 0.0                         # inclinación del borde superior (radianes)


def _rapidocr():
    global _motor
    if _motor is None:
        try:
            from rapidocr import RapidOCR            # rapidocr >= 2 (PP-OCRv5)
        except ImportError:
            from rapidocr_onnxruntime import RapidOCR  # paquete anterior, modelos incluidos
        _motor = RapidOCR()
    return _motor


def leer_imagen(imagen) -> list[Linea]:
    """imagen: ruta, bytes o PIL.Image."""
    import numpy as np
    from PIL import Image
    if isinstance(imagen, (str, bytes)) or hasattr(imagen, "__fspath__"):
        imagen = Image.open(imagen if not isinstance(imagen, bytes) else __import__("io").BytesIO(imagen))
    arr = np.array(imagen.convert("RGB"))
    out = _rapidocr()(arr)
    if isinstance(out, tuple):
        filas = out[0]
    elif getattr(out, "boxes", None) is not None:
        filas = list(zip(out.boxes, out.txts, out.scores))
    else:
        filas = []
    lineas = []
    for item in filas or []:
        caja, texto, conf = item
        xs, ys = [float(p[0]) for p in caja], [float(p[1]) for p in caja]
        ang = math.atan2(ys[1] - ys[0], xs[1] - xs[0]) if len(xs) >= 2 and xs[1] != xs[0] else 0.0
        lineas.append(Linea(str(texto), float(conf), (min(xs), min(ys), max(xs), max(ys)), ang))
    return ordenar(lineas)


def ordenar(lineas: list[Linea], tolerancia: float = 0.6) -> list[Linea]:
    """Orden de lectura: de arriba abajo, y en la misma altura de izquierda a derecha."""
    lineas = sorted(lineas, key=lambda l: l.caja[1])
    filas: list[list[Linea]] = []
    for l in lineas:
        alto = l.caja[3] - l.caja[1]
        if filas and abs(l.caja[1] - filas[-1][0].caja[1]) < alto * tolerancia:
            filas[-1].append(l)
        else:
            filas.append([l])
    return [l for f in filas for l in sorted(f, key=lambda l: l.caja[0])]


def a_texto(lineas: list[Linea]) -> tuple[str, set[int]]:
    """Une las cajas en texto. Devuelve también las posiciones de huecos entre cajas de una misma fila."""
    partes, huecos, pos, prev = [], set(), 0, None
    for l in lineas:
        if prev is not None:
            misma_fila = abs(l.caja[1] - prev.caja[1]) < (prev.caja[3] - prev.caja[1]) * 0.6
            sep = " " if misma_fila else "\n"
            if misma_fila:
                huecos.add(pos)
            partes.append(sep)
            pos += 1
        partes.append(l.texto)
        pos += len(l.texto)
        prev = l
    return "".join(partes), huecos


def confianza_media(lineas: list[Linea]) -> float:
    return round(sum(l.confianza for l in lineas) / len(lineas), 3) if lineas else 0.0

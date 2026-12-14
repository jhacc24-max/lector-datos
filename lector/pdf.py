"""PDF con capa de texto: sin OCR, sin tokens. pypdfium2 (rápido) + pdfplumber (palabras y tablas)."""
from __future__ import annotations

from pathlib import Path

MIN_CARACTERES_POR_PAGINA = 30


def tiene_texto(ruta: Path) -> tuple[bool, int]:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(ruta))
    n = len(pdf)
    total = sum(len(pdf[i].get_textpage().get_text_range().strip()) for i in range(min(n, 3)))
    pdf.close()
    return total >= MIN_CARACTERES_POR_PAGINA * min(n, 3), n


def leer_texto(ruta: Path) -> list[str]:
    """Texto por página, respetando el orden visual (pdfplumber agrupa por líneas)."""
    import pdfplumber
    with pdfplumber.open(ruta) as pdf:
        return [(p.extract_text(layout=False) or "") for p in pdf.pages]


def leer_tablas(ruta: Path) -> list[list[list[str]]]:
    import pdfplumber
    tablas = []
    with pdfplumber.open(ruta) as pdf:
        for p in pdf.pages:
            for t in p.extract_tables():
                tablas.append([[(c or "").strip() for c in fila] for fila in t])
    return tablas


def a_imagenes(ruta: Path, escala: float = 2.5, hasta: int | None = None, max_lado: int = 4000):
    """Páginas como imágenes PIL, una por una, para mandar un PDF escaneado al OCR.

    hasta: cuántas páginas como máximo. max_lado: si la página es enorme (planos, afiches),
    se baja la escala para que el lado más largo no pase de max_lado y no se llene la memoria.
    """
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(ruta))
    try:
        for i in range(min(len(pdf), hasta) if hasta else len(pdf)):
            pagina = pdf[i]
            ancho, alto = pagina.get_size()
            e = min(escala, max_lado / max(ancho, alto, 1))
            yield pagina.render(scale=e).to_pil()
            pagina.close()
    finally:
        pdf.close()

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


def a_imagenes(ruta: Path, escala: float = 2.5):
    """Páginas como imágenes PIL, para mandar un PDF escaneado al OCR."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(ruta))
    for i in range(len(pdf)):
        yield pdf[i].render(scale=escala).to_pil()
    pdf.close()

"""Preparar fotos antes del OCR, en vez de rechazarlas por grandes o chicas.

- Gira la foto según cómo se tomó (EXIF) y quita los metadatos (GPS, modelo del celular).
- Si es enorme (p. ej. 50 o 200 megapíxeles), la baja a un lado máximo: el OCR no lee mejor
  con más píxeles, solo tarda más y usa más memoria. Las JPEG se decodifican ya reducidas.
- Si es muy chica (p. ej. reenviada y comprimida), la agranda un poco para que las letras
  pequeñas tengan más píxeles. Es un agrandado simple (LANCZOS), no inventa detalles.
- a_webp(): para la app que quiera guardar la foto, la deja liviana en WebP y sin metadatos.

Ajustes por variables de entorno:
  LECTOR_MAX_LADO       lado más largo para el OCR (por defecto 4000 px)
  LECTOR_MIN_LADO       debajo de esto se agranda hasta este lado (por defecto 1000 px; 0 = no agrandar)
  LECTOR_MAX_MEGAPIXELES tope de seguridad contra imágenes trampa (por defecto 250)
"""
from __future__ import annotations

import os
from pathlib import Path

MAX_LADO = 4000
MIN_LADO = 1000
MAX_MEGAPIXELES = 250


class ImagenMuyGrande(Exception):
    pass


def _entero(nombre: str, defecto: int) -> int:
    try:
        v = int(float(os.environ.get(nombre, "") or defecto))
        return v if v >= 0 else defecto
    except ValueError:
        return defecto


def max_lado() -> int:
    return _entero("LECTOR_MAX_LADO", MAX_LADO) or MAX_LADO


def min_lado() -> int:
    return min(_entero("LECTOR_MIN_LADO", MIN_LADO), max_lado())


def abrir(origen):
    """Abre una imagen sin cargar todavía los píxeles y revisa el tope de megapíxeles.

    El chequeo de 'bomba' de Pillow (~178 MP) rechazaría fotos reales de celulares de 200 MP,
    así que se reemplaza por un tope propio y configurable, mirando solo la cabecera.
    """
    from PIL import Image
    previo = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = None
    try:
        img = Image.open(origen)
    finally:
        Image.MAX_IMAGE_PIXELS = previo
    tope = _entero("LECTOR_MAX_MEGAPIXELES", MAX_MEGAPIXELES) * 1_000_000
    if img.width * img.height > tope:
        ancho, alto = img.size
        img.close()
        raise ImagenMuyGrande(f"La imagen tiene {ancho}x{alto} píxeles, más que el tope de "
                              f"{tope // 1_000_000} megapíxeles")
    return img


def ajustar(img) -> tuple[object, list[str]]:
    """Devuelve (imagen RGB lista para OCR, notas de lo que se hizo)."""
    from PIL import Image, ImageOps
    notas = []
    tope = max_lado()
    if img.format == "JPEG" and max(img.size) > tope:
        img.draft("RGB", (tope, tope))           # decodifica la JPEG ya reducida: poca memoria
    if img.getexif().get(0x0112, 1) not in (1, None):   # 0x0112 = orientación de la cámara
        img = ImageOps.exif_transpose(img)
        notas.append("girada según la cámara")
    if img.mode in ("RGBA", "LA", "P"):
        fondo = Image.new("RGB", img.size, "white")
        rgba = img.convert("RGBA")
        fondo.paste(rgba, mask=rgba.split()[-1])
        img = fondo
    elif img.mode != "RGB":
        img = img.convert("RGB")
    ancho, alto = img.size
    lado = max(ancho, alto)
    if lado > tope:
        f = tope / lado
        img = img.resize((max(1, round(ancho * f)), max(1, round(alto * f))), Image.LANCZOS)
        notas.append(f"reducida de {ancho}x{alto} a {img.width}x{img.height}")
    elif 0 < lado < min_lado():
        f = min_lado() / lado
        img = img.resize((round(ancho * f), round(alto * f)), Image.LANCZOS)
        notas.append(f"agrandada de {ancho}x{alto} a {img.width}x{img.height}")
    # Imagen nueva sin metadatos (GPS, modelo del celular, fecha).
    limpia = Image.new("RGB", img.size)
    limpia.paste(img)
    return limpia, notas


def preparar(origen) -> tuple[object, list[str]]:
    """Ruta o PIL.Image -> (imagen lista para OCR, notas)."""
    if hasattr(origen, "size") and hasattr(origen, "mode"):
        return ajustar(origen)
    with abrir(origen) as img:
        return ajustar(img)


def a_webp(origen, destino: str | Path, calidad: int = 90, lado: int | None = None) -> Path:
    """Guarda una copia liviana en WebP, girada y sin metadatos, para que la app la guarde.

    lado: lado más largo de la copia (por defecto el mismo tope del OCR).
    """
    from PIL import Image
    img, _ = preparar(origen)
    lado = lado or max_lado()
    if max(img.size) > lado:
        f = lado / max(img.size)
        img = img.resize((round(img.width * f), round(img.height * f)), Image.LANCZOS)
    destino = Path(destino).with_suffix(".webp")
    img.save(destino, "WEBP", quality=calidad, method=4)
    return destino

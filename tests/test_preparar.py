"""Pruebas: fotos y PDF grandes se adaptan en vez de rechazarse. Imágenes inventadas (sin OCR real)."""
import sys
from pathlib import Path

import pytest
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from lector import motor, ocr  # noqa: E402
from lector.preparar import ImagenMuyGrande, a_webp, preparar  # noqa: E402


def _foto(ruta, tam, **kw):
    img = Image.new("RGB", tam, "white")
    img.paste((20, 20, 20), (tam[0] // 4, tam[1] // 4, tam[0] // 2, tam[1] // 2))
    img.save(ruta, **kw)
    return ruta


def _exif_con_gps_y_giro():
    exif = Image.Exif()
    exif[0x0112] = 6                    # orientación: girar 90°
    exif[0x0110] = "Celular de prueba"  # modelo
    exif[0x8825] = {1: "S", 2: (8.0, 6.0, 0.0)}   # GPS inventado
    return exif


def test_foto_enorme_se_reduce_no_se_rechaza(tmp_path):
    ruta = _foto(tmp_path / "grande.jpg", (8000, 6000), quality=85)
    img, notas = preparar(ruta)
    assert max(img.size) == 4000 and img.size == (4000, 3000)
    assert any("reducida" in n for n in notas)


def test_foto_chica_se_agranda(tmp_path):
    ruta = _foto(tmp_path / "chica.png", (500, 300))
    img, notas = preparar(ruta)
    assert img.size == (1000, 600)
    assert any("agrandada" in n for n in notas)


def test_foto_normal_queda_igual(tmp_path):
    img, notas = preparar(_foto(tmp_path / "normal.jpg", (3000, 2000)))
    assert img.size == (3000, 2000) and notas == []


def test_gira_segun_camara_y_quita_metadatos(tmp_path):
    ruta = _foto(tmp_path / "girada.jpg", (2000, 1500), exif=_exif_con_gps_y_giro())
    img, notas = preparar(ruta)
    assert img.size == (1500, 2000)          # quedó derecha
    assert "girada según la cámara" in notas
    assert len(img.getexif()) == 0           # sin GPS ni modelo


def test_lados_configurables(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTOR_MAX_LADO", "1000")
    monkeypatch.setenv("LECTOR_MIN_LADO", "0")
    img, _ = preparar(_foto(tmp_path / "a.png", (3000, 1500)))
    assert img.size == (1000, 500)
    img, notas = preparar(_foto(tmp_path / "b.png", (300, 200)))
    assert img.size == (300, 200) and notas == []


def test_foto_de_200_megapixeles_se_acepta(tmp_path):
    # Pillow por defecto rechaza más de ~178 MP; un celular de 200 MP debe pasar.
    ruta = tmp_path / "200mp.png"
    Image.new("1", (16320, 12240), 1).save(ruta)   # 1 bit por píxel: archivo chico
    img, notas = preparar(ruta)
    assert max(img.size) == 4000


def test_tope_de_megapixeles_frena_trampas(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTOR_MAX_MEGAPIXELES", "1")
    with pytest.raises(ImagenMuyGrande):
        preparar(_foto(tmp_path / "x.png", (2000, 2000)))


def test_png_transparente_va_sobre_blanco(tmp_path):
    ruta = tmp_path / "t.png"
    Image.new("RGBA", (1200, 800), (0, 0, 0, 0)).save(ruta)
    img, _ = preparar(ruta)
    assert img.mode == "RGB" and img.getpixel((10, 10)) == (255, 255, 255)


def test_a_webp_liviana_y_sin_metadatos(tmp_path):
    ruta = _foto(tmp_path / "foto.jpg", (6000, 4000), quality=95, exif=_exif_con_gps_y_giro())
    salida = a_webp(ruta, tmp_path / "foto")
    assert salida.suffix == ".webp"
    with Image.open(salida) as w:
        assert w.format == "WEBP" and max(w.size) == 4000 and w.size == (2667, 4000)
        assert len(w.getexif()) == 0
    assert salida.stat().st_size < ruta.stat().st_size


# ---------------- motor (OCR falso, para no depender de rapidocr) ----------------
@pytest.fixture
def ocr_falso(monkeypatch):
    vistos = []

    def leer_imagen(img):
        vistos.append(img.size)
        return [ocr.Linea("Total 10.00", 0.99, (0, 0, 100, 20))]

    monkeypatch.setattr(ocr, "leer_imagen", leer_imagen)
    return vistos


def test_motor_reduce_la_foto_antes_del_ocr(tmp_path, ocr_falso):
    res = motor.leer(_foto(tmp_path / "foto.jpg", (9000, 6000), quality=80))
    assert ocr_falso == [(4000, 2667)]
    assert any(p.tipo == "imagen_ajustada" and p.nivel == "INFO" for p in res.problemas)
    assert not res.necesita_revision          # ajustar la foto no manda a revisión


def test_motor_pdf_escaneado_largo_lee_por_partes(tmp_path, ocr_falso, monkeypatch):
    monkeypatch.setenv("LECTOR_MAX_PAGINAS", "2")
    paginas = [Image.new("RGB", (800, 1100), "white") for _ in range(4)]
    ruta = tmp_path / "escaneado.pdf"
    paginas[0].save(ruta, save_all=True, append_images=paginas[1:])
    res = motor.leer(ruta)
    assert res.tipo_archivo == "pdf_escaneado" and res.paginas == 4
    assert len(ocr_falso) == 2               # solo las 2 primeras, sin rechazar el archivo
    assert any(p.tipo == "paginas_parciales" for p in res.problemas)


def test_pdf_pagina_enorme_no_revienta_memoria(tmp_path, ocr_falso):
    ruta = tmp_path / "plano.pdf"
    Image.new("RGB", (9000, 6000), "white").save(ruta, resolution=72)   # página de 3 x 2 metros
    motor.leer(ruta)
    assert max(ocr_falso[0]) <= 4000

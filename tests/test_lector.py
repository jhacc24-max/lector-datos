"""Pruebas: python -m pytest tests  (o  python tests/test_lector.py)"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from lector import leer  # noqa: E402
from lector.__main__ import probar  # noqa: E402
from lector.plantillas import numero, ruc_valido  # noqa: E402
from lector.rubros import Rubro  # noqa: E402

EJ = RAIZ / "ejemplos"


def test_casos_construccion():
    assert probar("construccion") == 0


def test_casos_repuestos():
    assert probar("repuestos") == 0


def test_hueco_del_ocr_decide_mixta():
    r = Rubro.cargar("construccion")
    texto = 'Codo 11/4"'
    sin = r.leer_medidas(texto)[0]
    con = r.leer_medidas(texto, espacios={6})[0]       # el OCR vio un hueco entre "1" y "1/4"
    assert sin["valor"] == con["valor"] == '1 1/4"'
    assert sin["revisar"] and not con["revisar"]


def test_llanta_no_es_fraccion():
    r = Rubro.cargar("repuestos")
    assert [e["valor"] for e in r.entidades("185/65R15")] == ["185/65R15"]


def test_numeros_y_ruc():
    assert numero("S/ 1,234.50") == 1234.5 and numero("1.234,50") == 1234.5 and numero("12,5") == 12.5
    assert not ruc_valido("20606060601")


def _cotizacion(archivo):
    res = leer(EJ / archivo, "construccion", "cotizacion")
    assert res.campos["numero"].valor == 612
    assert res.campos["total"].valor == 455.01
    assert len(res.filas) == 3
    assert res.filas[1]["medidas"].valor == ['1 1/4"'] and res.filas[1]["medidas"].revisar
    return res


def test_pdf_con_texto():
    assert _cotizacion("cotizacion.pdf").metodo == "pdfplumber"


def test_foto_y_escaneado():
    assert _cotizacion("cotizacion_foto.png").tipo_archivo == "imagen"
    assert _cotizacion("cotizacion_escaneada.pdf").tipo_archivo == "pdf_escaneado"


def test_pedido_de_chat():
    res = leer(EJ / "pedido_chat.txt", "repuestos", "pedido")
    assert res.campos["direccion"].valor == "Av. Larco 345"
    assert [f["cantidad"].valor for f in res.filas] == [2, 1, 1]
    assert "Bajaj Pulsar 200" in res.filas[0]["descripcion"].valor


def test_factura_ruc_malo_va_a_revision():
    res = leer(EJ / "factura_proveedor.txt", None, "boleta")
    assert res.campos["comprobante"].valor == "F001-00012345"
    assert res.necesita_revision


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)

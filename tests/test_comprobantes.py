"""Pruebas del lector de facturas y boletas, con datos inventados (nada real)."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from lector import comprobantes as C  # noqa: E402
from lector.ocr import Linea  # noqa: E402
from lector.plantillas import ruc_valido  # noqa: E402
from lector.resultado import Resultado  # noqa: E402


def _ruc(base10: str) -> str:
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    r = 11 - sum(int(d) * p for d, p in zip(base10, pesos)) % 11
    return base10 + str(r if r < 10 else r - 10)


RUC = _ruc("2099999999")


def _foto(renglones, inclinacion=0.0):
    """Cada renglón es una lista de (x, texto). Devuelve líneas OCR como las de RapidOCR."""
    out = []
    for i, celdas in enumerate(renglones):
        y = 40 + i * 30
        for x, t in celdas:
            ancho = 9 * len(t)
            dy = inclinacion * x
            out.append(Linea(t, 0.99, (x, y + dy, x + ancho, y + 20 + dy + inclinacion * ancho)))
    return out


TICKET = [
    [(40, "DROGUERIA INVENTADA S.A.C.")],
    [(40, f"R.U.C. N° {RUC}")],
    [(40, "BOLETA DE VENTA ELECTRONICA")],
    [(40, "B099-000123")],
    [(40, "FECHA DE EMISION: 05/03/2026")],
    [(40, "DESCRIPCION"), (300, "PRECIO"), (420, "TOTAL")],
    [(40, "PARACETAMOL 500mg x 100 TAB")],
    [(40, "10.00 TAB L123"), (300, "0.20"), (420, "2.00")],
    [(40, "JARABE INVENTADO x 120ml")],
    [(40, "2.00 FCO L777"), (300, "5.50"), (420, "11.00")],
    [(40, "OP. GRAVADA"), (420, "11.02")],
    [(40, "I.G.V. 18%"), (420, "1.98")],
    [(40, "TOTAL"), (420, "13.00")],
    [(40, "SON: TRECE CON 00/100 SOLES")],
]


def _leer(renglones, inclinacion=0.0):
    res = Resultado(archivo="x.jpg", tipo_archivo="imagen", metodo="prueba")
    return C.extraer(_foto(renglones, inclinacion), res)


def test_ruc_inventado_valido():
    assert ruc_valido(RUC)


def test_ticket_lee_filas_y_cuadra():
    r = _leer(TICKET)
    c = {k: v.valor for k, v in r.campos.items()}
    assert c["ruc_emisor"] == RUC and c["serie"] == "B099" and c["numero"] == "000123"
    assert c["total"] == 13.00
    assert len(r.filas) == 2
    assert r.filas[1]["descripcion"].valor.startswith("JARABE")
    assert r.filas[1]["subtotal"].valor == 11.00
    assert len(c["total_confirmado_por"]) >= 3


def test_ticket_inclinado():
    r = _leer(TICKET, inclinacion=0.04)
    assert len(r.filas) == 2 and r.campos["total"].valor == 13.00


def test_monto_en_letras():
    assert C.palabras_a_monto("SON: DOSCIENTOS SESENTAY CINCO CON 75/100 SOLES") == 265.75
    assert C.palabras_a_monto("SON: MIL CUARENTA Y DOS CON 10/100") == 1042.10


def test_limpieza_y_unidades():
    assert C.unidad_canon("ECO") == "FCO" and C.unidad_canon("JAB") == "TAB"
    assert "DOLOR 500mg x 10" in C.limpiar_desc("√ DOLOR 5OOmg × 10")

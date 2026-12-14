"""Pruebas de la clave de la API y del límite por minuto. Claves inventadas."""
import asyncio
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from lector.__main__ import main  # noqa: E402
from lector.acceso import Acceso, Contador, clave_valida, nueva_clave, problema_config  # noqa: E402

CLAVE = "clave-inventada-A-0123456789abcdefghijklmn"
OTRA = "clave-inventada-B-0123456789abcdefghijklmn"


def _app_ok():
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})
    return app


def _pedir(app, headers=(), ip="10.0.0.1"):
    enviados = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        enviados.append(msg)

    scope = {"type": "http", "method": "POST", "path": "/leer", "client": (ip, 5000),
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers]}
    asyncio.run(app(scope, receive, send))
    inicio = next(m for m in enviados if m["type"] == "http.response.start")
    return inicio["status"], dict(inicio["headers"])


@pytest.fixture
def con_clave(monkeypatch):
    monkeypatch.setenv("LECTOR_API_KEY", f"{CLAVE}, {OTRA}")
    monkeypatch.delenv("LECTOR_MODO", raising=False)
    monkeypatch.setenv("LECTOR_PEDIDOS_POR_MINUTO", "3")


def test_sin_clave_o_clave_mala_401(con_clave):
    app = Acceso(_app_ok())
    assert _pedir(app)[0] == 401
    assert _pedir(app, [("X-API-Key", "adivinando")])[0] == 401


def test_clave_buena_en_cualquiera_de_las_dos_cabeceras(con_clave):
    app = Acceso(_app_ok())
    assert _pedir(app, [("X-API-Key", CLAVE)])[0] == 200
    assert _pedir(app, [("Authorization", f"Bearer {OTRA}")])[0] == 200   # varias claves: rotar sin cortar


def test_limite_por_minuto_429_con_retry_after(con_clave):
    reloj = [1000.0]
    app = Acceso(_app_ok(), Contador(reloj=lambda: reloj[0]))
    for _ in range(3):
        assert _pedir(app, [("X-API-Key", CLAVE)])[0] == 200
    estado, cab = _pedir(app, [("X-API-Key", CLAVE)])
    assert estado == 429 and int(cab[b"retry-after"]) > 0
    assert _pedir(app, [("X-API-Key", CLAVE)], ip="10.0.0.2")[0] == 200   # otra IP cuenta aparte
    reloj[0] += 61                                                         # pasa el minuto
    assert _pedir(app, [("X-API-Key", CLAVE)])[0] == 200


def test_intentos_sin_clave_tambien_se_limitan(con_clave):
    app = Acceso(_app_ok(), Contador(reloj=lambda: 5.0))
    estados = [_pedir(app, [("X-API-Key", "mala")])[0] for _ in range(5)]
    assert estados[:3] == [401] * 3 and estados[3:] == [429, 429]


def test_sin_clave_configurada_no_arranca(monkeypatch):
    monkeypatch.delenv("LECTOR_API_KEY", raising=False)
    monkeypatch.delenv("LECTOR_MODO", raising=False)
    assert problema_config()
    enviados = []

    async def receive():
        return {"type": "lifespan.startup"}

    async def send(msg):
        enviados.append(msg)

    asyncio.run(Acceso(_app_ok())({"type": "lifespan"}, receive, send))
    assert enviados[0]["type"] == "lifespan.startup.failed"
    assert _pedir(Acceso(_app_ok()))[0] == 503       # y si igual llega un pedido, no lo atiende


def test_clave_corta_no_se_acepta(monkeypatch):
    monkeypatch.setenv("LECTOR_API_KEY", "1234")
    assert "32" in problema_config()


def test_modo_desarrollo_sin_clave(monkeypatch):
    monkeypatch.delenv("LECTOR_API_KEY", raising=False)
    monkeypatch.setenv("LECTOR_MODO", "desarrollo")
    assert problema_config() is None
    assert _pedir(Acceso(_app_ok()))[0] == 200


def test_comparacion_y_generador():
    assert clave_valida(CLAVE, [OTRA, CLAVE]) == CLAVE
    assert clave_valida("", [CLAVE]) is None and clave_valida(None, [CLAVE]) is None
    a, b = nueva_clave(), nueva_clave()
    assert a != b and len(a) >= 43


def test_comando_clave(capsys):
    assert main(["clave"]) == 0
    assert len(capsys.readouterr().out.strip()) >= 43

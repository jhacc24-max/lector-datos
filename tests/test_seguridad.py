"""Pruebas de seguridad: límite de tamaño y rutas seguras. Solo datos inventados.

python -m pytest tests
(Las pruebas de la API completa se saltan si no están fastapi y httpx: pip install "lector[servidor]" httpx)
"""
import asyncio
import io
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from lector import plantillas as P  # noqa: E402
from lector.rubros import Rubro  # noqa: E402
from lector.seguridad import (MB, ArchivoMuyGrande, LimiteTamano, copiar_con_limite,  # noqa: E402
                              extension_permitida, max_bytes, nombre_para_mostrar, nombre_simple, ruta_dentro)

PERMITIDAS = {".pdf", ".png", ".jpg", ".mp3", ".txt"}


# ---------------- tamaño ----------------
def _app_que_lee_todo():
    """App ASGI de prueba: lee el cuerpo entero y responde 200 con los bytes leídos."""
    async def app(scope, receive, send):
        total = 0
        while True:
            msg = await receive()
            total += len(msg.get("body", b""))
            if not msg.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": str(total).encode()})
    return app


def _llamar(app, trozos, headers=()):
    enviados, pedidos = [], []

    async def receive():
        pedidos.append(1)
        i = len(pedidos) - 1
        if i < len(trozos):
            return {"type": "http.request", "body": trozos[i], "more_body": i < len(trozos) - 1}
        return {"type": "http.disconnect"}

    async def send(msg):
        enviados.append(msg)

    scope = {"type": "http", "method": "POST", "path": "/leer", "headers": list(headers)}
    asyncio.run(app(scope, receive, send))
    estado = next(m["status"] for m in enviados if m["type"] == "http.response.start")
    cuerpo = b"".join(m.get("body", b"") for m in enviados if m["type"] == "http.response.body")
    return estado, cuerpo, len(pedidos)


def test_limite_por_content_length_no_lee_nada():
    app = LimiteTamano(_app_que_lee_todo(), maximo=1000)
    estado, cuerpo, pedidos = _llamar(app, [b"x" * 5000], headers=[(b"content-length", b"5000")])
    assert estado == 413 and "tope" in cuerpo.decode()
    assert pedidos == 0          # se rechazó antes de leer el cuerpo


def test_limite_sin_content_length_corta_al_pasarse():
    app = LimiteTamano(_app_que_lee_todo(), maximo=1000)
    trozos = [b"x" * 400] * 10   # 4000 bytes en trozos, sin decir el largo
    estado, _, pedidos = _llamar(app, trozos)
    assert estado == 413
    assert pedidos == 3          # cortó en el tercer trozo, no leyó los 10


def test_bajo_el_limite_pasa_normal():
    app = LimiteTamano(_app_que_lee_todo(), maximo=1000)
    estado, cuerpo, _ = _llamar(app, [b"x" * 300, b"y" * 300], headers=[(b"content-length", b"600")])
    assert estado == 200 and cuerpo == b"600"


def test_content_length_raro_da_400():
    app = LimiteTamano(_app_que_lee_todo(), maximo=1000)
    estado, _, _ = _llamar(app, [b"x"], headers=[(b"content-length", b"mucho")])
    assert estado == 400


def test_copiar_con_limite():
    origen = io.BytesIO(b"a" * 2500)

    async def leer(n):
        return origen.read(n)

    destino = io.BytesIO()
    with pytest.raises(ArchivoMuyGrande):
        asyncio.run(copiar_con_limite(leer, destino, maximo=2000, trozo=1000))
    assert len(destino.getvalue()) <= 2000   # nunca escribe más del máximo

    origen, destino = io.BytesIO(b"b" * 1500), io.BytesIO()
    assert asyncio.run(copiar_con_limite(leer, destino, maximo=2000, trozo=1000)) == 1500


def test_limite_configurable(monkeypatch):
    monkeypatch.setenv("LECTOR_MAX_MB", "2")
    assert max_bytes() == 2 * MB
    monkeypatch.setenv("LECTOR_MAX_MB", "no-numero")
    assert max_bytes() == 200 * MB
    monkeypatch.delenv("LECTOR_MAX_MB")
    assert max_bytes() == 200 * MB


# ---------------- rutas ----------------
@pytest.mark.parametrize("nombre,esperada", [
    ("cotizacion.PDF", ".pdf"),
    ("../../etc/passwd.txt", ".txt"),        # solo cuenta la extensión, nunca la ruta
    ("C:\\Windows\\foto.png", ".png"),
    ("malo.exe", None),
    ("sin_extension", None),
    ("doble.pdf.sh", None),
    ("", None),
    (None, None),
])
def test_extension_permitida(nombre, esperada):
    assert extension_permitida(nombre, PERMITIDAS) == esperada


def test_nombre_para_mostrar_no_lleva_ruta():
    assert nombre_para_mostrar("../../secreto/boleta.pdf") == "boleta.pdf"
    assert nombre_para_mostrar("C:\\a\\b\\nota\x00.txt") == "nota.txt"
    assert len(nombre_para_mostrar("x" * 999 + ".pdf")) == 200


@pytest.mark.parametrize("nombre", ["../rubros", "../../etc", "construccion/../repuestos",
                                    "/etc", "a.b", "", "con espacio", "..", "x" * 80])
def test_nombres_no_simples(nombre):
    assert not nombre_simple(nombre)


def test_nombres_simples():
    assert all(nombre_simple(n) for n in ["construccion", "repuestos", "_plantilla", "pedido-2"])


def test_ruta_dentro(tmp_path):
    assert ruta_dentro(tmp_path, "a/b.toml") == (tmp_path / "a/b.toml").resolve()
    with pytest.raises(ValueError):
        ruta_dentro(tmp_path, "../fuera.toml")


def test_rubro_con_ruta_rara_se_rechaza(tmp_path):
    (tmp_path / "rubro.toml").write_text("[sinonimos]\n", encoding="utf-8")   # señuelo fuera de rubros/
    for malo in ["..", "../..", str(tmp_path), "construccion/../repuestos"]:
        with pytest.raises(ValueError):
            Rubro.cargar(malo)
    assert Rubro.cargar("repuestos").nombre == "repuestos"


def test_plantilla_con_ruta_rara_se_rechaza():
    for malo in ["../pyproject", "../../etc/x", "/tmp/x", "cotizacion.toml"]:
        with pytest.raises(ValueError):
            P.cargar(malo)
    assert "campo" in P.cargar("cotizacion")


# ---------------- API completa (si están fastapi y httpx) ----------------
@pytest.fixture
def cliente(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    pytest.importorskip("multipart")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("LECTOR_MAX_MB", "0.01")      # ~10 KB para la prueba
    monkeypatch.setenv("LECTOR_API_KEY", "clave-inventada-de-prueba-0123456789abcdef")
    from lector import servidor
    return TestClient(servidor.app, headers={"X-API-Key": "clave-inventada-de-prueba-0123456789abcdef"})


def test_api_archivo_grande_413(cliente):
    r = cliente.post("/leer", files={"archivo": ("grande.txt", b"x" * 200_000, "text/plain")})
    assert r.status_code == 413


def test_api_extension_no_permitida_415(cliente):
    r = cliente.post("/leer", files={"archivo": ("virus.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 415


def test_api_rubro_con_ruta_400(cliente):
    r = cliente.post("/leer", files={"archivo": ("p.txt", b"2 codos", "text/plain")},
                     data={"rubro": "../../etc"})
    assert r.status_code == 400


def test_api_nombre_con_ruta_no_escapa(cliente):
    r = cliente.post("/leer", files={"archivo": ("../../pedido.txt", b"Pedido: 2 codos de 1/2", "text/plain")},
                     data={"rubro": "construccion", "plantilla": "pedido"})
    assert r.status_code == 200
    assert r.json()["archivo"] == "pedido.txt"


def test_api_sin_clave_401(cliente):
    r = cliente.post("/leer", files={"archivo": ("p.txt", b"2 codos", "text/plain")},
                     headers={"X-API-Key": "otra-clave"})
    assert r.status_code == 401

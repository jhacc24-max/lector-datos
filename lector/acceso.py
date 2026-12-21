"""Llave de la API y límite de pedidos por minuto. Sin dependencias (middleware ASGI).

Variables de entorno:
  LECTOR_API_KEY             una o varias claves separadas por coma (varias = cambiar sin cortar)
  LECTOR_PEDIDOS_POR_MINUTO  pedidos por minuto por clave e IP (por defecto 30; 0 = sin límite)
  LECTOR_MODO                "desarrollo" deja correr sin clave en tu PC; cualquier otro valor
                             (o nada) exige clave y el servidor no arranca sin ella
  LECTOR_CONFIAR_PROXY       "1" si va detrás de Cloudflare o un proxy: usa la IP de X-Forwarded-For

La clave va en la cabecera  X-API-Key: <clave>  o  Authorization: Bearer <clave>.
Generar una clave larga al azar:  python -m lector clave
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
import time
from collections import deque

POR_MINUTO = 30
VENTANA = 60.0


def claves() -> list[str]:
    return [c.strip() for c in os.environ.get("LECTOR_API_KEY", "").split(",") if c.strip()]


def modo_desarrollo() -> bool:
    return os.environ.get("LECTOR_MODO", "").strip().lower() in ("desarrollo", "dev", "local")


def por_minuto() -> int:
    try:
        v = int(os.environ.get("LECTOR_PEDIDOS_POR_MINUTO", "") or POR_MINUTO)
        return max(v, 0)
    except ValueError:
        return POR_MINUTO


def problema_config() -> str | None:
    """Texto del problema si el servidor no debe arrancar; None si está bien."""
    if claves() or modo_desarrollo():
        cortas = [c for c in claves() if len(c) < 32]
        if cortas:
            return ("LECTOR_API_KEY tiene una clave de menos de 32 caracteres. "
                    "Genera una con: python -m lector clave")
        return None
    return ("Falta LECTOR_API_KEY. Genera una con 'python -m lector clave' y ponla como variable "
            "de entorno del servidor (o usa LECTOR_MODO=desarrollo solo en tu PC).")


def nueva_clave() -> str:
    return secrets.token_urlsafe(32)   # 43 caracteres al azar


def clave_valida(dada: str | None, permitidas: list[str]) -> str | None:
    """Devuelve la clave que coincide, comparando en tiempo constante; None si ninguna."""
    if not dada:
        return None
    dada_b = dada.encode()
    hallada = None
    for c in permitidas:                       # se comparan todas, sin cortar al acertar
        if hmac.compare_digest(dada_b, c.encode()):
            hallada = c
    return hallada


def _clave_en_cabeceras(cab: dict[bytes, bytes]) -> str | None:
    if b"x-api-key" in cab:
        return cab[b"x-api-key"].decode("latin-1").strip()
    auth = cab.get(b"authorization", b"").decode("latin-1").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


class Contador:
    """Ventana deslizante en memoria: N pedidos en los últimos 60 s por cada (clave, IP).

    Vale para un proceso; con varios workers cada uno cuenta aparte (el límite real se multiplica).
    """

    def __init__(self, reloj=time.monotonic, max_entradas: int = 10_000):
        self.reloj = reloj
        self.max_entradas = max_entradas
        self.registros: dict[tuple, deque] = {}

    def permitir(self, quien: tuple, limite: int) -> tuple[bool, int]:
        """(se permite, segundos para reintentar)."""
        if limite <= 0:
            return True, 0
        ahora = self.reloj()
        cola = self.registros.setdefault(quien, deque())
        while cola and ahora - cola[0] >= VENTANA:
            cola.popleft()
        if len(cola) >= limite:
            return False, max(1, math.ceil(VENTANA - (ahora - cola[0])))
        cola.append(ahora)
        if len(self.registros) > self.max_entradas:
            self._limpiar(ahora)
        return True, 0

    def _limpiar(self, ahora: float) -> None:
        for k in [k for k, c in self.registros.items() if not c or ahora - c[-1] >= VENTANA]:
            del self.registros[k]


class Acceso:
    """Middleware ASGI: 401 sin clave válida, 429 si se pasa del límite por minuto,
    y no deja arrancar el servidor (lifespan) si falta la clave fuera de modo desarrollo."""

    def __init__(self, app, contador: Contador | None = None):
        self.app = app
        self.contador = contador or Contador()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            error = problema_config()
            if error:
                await receive()                                  # lifespan.startup
                await send({"type": "lifespan.startup.failed", "message": error})
                return
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        error = problema_config()
        if error:
            return await _json(send, 503, {"detail": "El servidor no tiene clave configurada"})
        cab = dict(scope.get("headers") or [])
        ip = _ip(scope, cab)
        permitidas = claves()
        if permitidas:
            clave = clave_valida(_clave_en_cabeceras(cab), permitidas)
            if clave is None:
                ok, espera = self.contador.permitir(("sin-clave", ip), por_minuto())
                if not ok:
                    return await _json(send, 429, {"detail": "Demasiados intentos"}, espera)
                return await _json(send, 401, {"detail": "Falta la clave de la API o no es válida"},
                                   cabeceras=[(b"www-authenticate", b"Bearer")])
            quien = (hashlib.sha256(clave.encode()).hexdigest()[:12], ip)
        else:
            quien = ("desarrollo", ip)
        ok, espera = self.contador.permitir(quien, por_minuto())
        if not ok:
            return await _json(send, 429, {"detail": f"Pasaste el límite de {por_minuto()} pedidos por minuto. "
                                                     f"Vuelve a intentar en {espera} s."}, espera)
        return await self.app(scope, receive, send)


def _ip(scope, cab: dict[bytes, bytes]) -> str:
    if os.environ.get("LECTOR_CONFIAR_PROXY") == "1":
        reenviada = cab.get(b"cf-connecting-ip") or cab.get(b"x-forwarded-for", b"").split(b",")[0]
        if reenviada.strip():
            return reenviada.strip().decode("latin-1")
    cliente = scope.get("client")
    return cliente[0] if cliente else "?"


async def _json(send, codigo: int, cuerpo: dict, reintentar: int | None = None, cabeceras=None) -> None:
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    hs = [(b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(datos)).encode())]
    if reintentar:
        hs.append((b"retry-after", str(reintentar).encode()))
    hs += cabeceras or []
    await send({"type": "http.response.start", "status": codigo, "headers": hs})
    await send({"type": "http.response.body", "body": datos})

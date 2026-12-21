"""Defensas para recibir archivos de fuera (API, bots, formularios). Sin dependencias.

- Límite de tamaño: se corta antes de leer todo (por Content-Length y contando lo que llega).
- Nombres seguros: el nombre del archivo del cliente nunca arma una ruta; solo se mira su
  extensión y debe estar en la lista permitida. Rubro y plantilla deben ser nombres simples.

Tope de seguridad configurable con LECTOR_MAX_MB (por defecto 200). No es para rechazar fotos
buenas: las fotos grandes se reducen solas antes del OCR (preparar.py). El tope solo frena abusos.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path, PureWindowsPath

MB = 1024 * 1024
MAX_MB_POR_DEFECTO = 200
# Lo que el formulario agrega aparte del archivo (cabeceras multipart, rubro, plantilla).
HOLGURA_FORMULARIO = 64 * 1024

_NOMBRE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}")


def mensaje_tope(maximo: int) -> str:
    mb = max(1, round(maximo / MB))
    return (f"El archivo pasa el tope de seguridad de {mb} MB. Una foto se puede reducir en el teléfono "
            "o en la página antes de subirla (web/reducir-antes-de-subir.js); un PDF se puede dividir "
            "en partes; un audio largo se puede mandar en trozos.")


class ArchivoMuyGrande(Exception):
    def __init__(self, maximo: int):
        super().__init__(mensaje_tope(maximo))
        self.maximo = maximo


def max_bytes() -> int:
    """Límite en bytes leído de LECTOR_MAX_MB (acepta decimales, p. ej. 0.5)."""
    valor = os.environ.get("LECTOR_MAX_MB", "").strip()
    try:
        mb = float(valor) if valor else MAX_MB_POR_DEFECTO
    except ValueError:
        mb = MAX_MB_POR_DEFECTO
    if mb <= 0:
        mb = MAX_MB_POR_DEFECTO
    return int(mb * MB)


def nombre_simple(nombre: str) -> bool:
    """True si es un nombre de rubro o plantilla sin barras, puntos ni '..'."""
    return isinstance(nombre, str) and _NOMBRE.fullmatch(nombre) is not None


def ruta_dentro(carpeta: Path, relativa: str) -> Path:
    """Une carpeta + relativa y falla si el resultado sale de la carpeta."""
    base = Path(carpeta).resolve()
    ruta = (base / relativa).resolve()
    if ruta != base and base not in ruta.parents:
        raise ValueError("Ruta fuera de la carpeta permitida")
    return ruta


def extension_permitida(nombre_cliente: str | None, permitidas: set[str]) -> str | None:
    """Devuelve la extensión (en minúsculas) si está permitida; si no, None.

    Del nombre que manda el cliente solo se usa la extensión, y se toma del último tramo
    (con '/' o '\\'), así que '../../x.pdf' o 'C:\\x\\y.pdf' no pueden apuntar a ningún lado.
    """
    if not nombre_cliente:
        return None
    ultimo = PureWindowsPath(nombre_cliente.replace("\x00", "")).name
    ext = Path(ultimo).suffix.lower()
    return ext if ext in permitidas else None


def nombre_para_mostrar(nombre_cliente: str | None) -> str:
    """Nombre del archivo solo para devolverlo en la respuesta (nunca para rutas)."""
    if not nombre_cliente:
        return ""
    ultimo = PureWindowsPath(nombre_cliente).name
    limpio = "".join(c for c in ultimo if c.isprintable())
    return limpio[:200]


async def copiar_con_limite(leer_trozo, destino, maximo: int, trozo: int = MB) -> int:
    """Copia por trozos desde leer_trozo(n) (async) a destino; corta si pasa el máximo."""
    total = 0
    while True:
        datos = await leer_trozo(trozo)
        if not datos:
            return total
        total += len(datos)
        if total > maximo:
            raise ArchivoMuyGrande(maximo)
        destino.write(datos)


class LimiteTamano:
    """Middleware ASGI: responde 413 si el cuerpo pasa el límite, sin leerlo entero.

    1. Si Content-Length ya dice que es más grande, responde 413 sin leer nada.
    2. Si no lo dice (o miente), cuenta lo que llega y corta al pasarse.
    """

    def __init__(self, app, maximo: int | None = None):
        self.app = app
        self._maximo = maximo

    @property
    def maximo(self) -> int:
        return self._maximo if self._maximo is not None else max_bytes() + HOLGURA_FORMULARIO

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        maximo = self.maximo
        largo = dict(scope.get("headers") or []).get(b"content-length")
        if largo is not None:
            try:
                if int(largo) > maximo:
                    return await _responder_413(send, maximo)
            except ValueError:
                return await _responder(send, 400, {"detail": "Content-Length no válido"})

        estado = {"recibido": 0, "excedido": False, "respondio": False}

        async def recibir():
            msg = await receive()
            if msg["type"] == "http.request":
                estado["recibido"] += len(msg.get("body", b""))
                if estado["recibido"] > maximo:
                    estado["excedido"] = True
                    raise ArchivoMuyGrande(maximo)
            return msg

        async def enviar(msg):
            if estado["excedido"]:
                return  # lo que la app quiera responder se cambia por el 413
            if msg["type"] == "http.response.start":
                estado["respondio"] = True
            await send(msg)

        try:
            await self.app(scope, recibir, enviar)
        except ArchivoMuyGrande:
            if not estado["excedido"]:
                raise
        if estado["excedido"] and not estado["respondio"]:
            await _responder_413(send, maximo)


async def _responder(send, codigo: int, cuerpo: dict) -> None:
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": codigo,
                "headers": [(b"content-type", b"application/json; charset=utf-8"),
                            (b"content-length", str(len(datos)).encode()),
                            (b"connection", b"close")]})
    await send({"type": "http.response.body", "body": datos})


async def _responder_413(send, maximo: int) -> None:
    await _responder(send, 413, {"detail": mensaje_tope(maximo)})
